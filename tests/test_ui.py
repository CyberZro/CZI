from datetime import timedelta
import faulthandler
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
import unittest
from unittest.mock import patch

from czi.adapters import kev
from czi.collection import RunResult
from czi.config import Paths, Preferences
from czi.domain import Track
from czi.reports import import_report
from czi.sources import BY_ID
from czi.store import Database
from czi.timekeeping import local_day, now_utc, stamp

QT = importlib.util.find_spec("PySide6") is not None and os.environ.get("QT_QPA_PLATFORM") == "offscreen"

if QT:
    from PySide6.QtCore import qVersion
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton
    from czi.ui import MainWindow, NAV


@unittest.skipUnless(QT, "Run with PySide6 and QT_QPA_PLATFORM=offscreen for the native desktop smoke")
class DesktopSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.font = cls.app.font()

    def setUp(self):
        # Earlier windows style the shared application. Every test starts as a first launch does.
        self.app.setStyleSheet("")
        self.app.setFont(self.font)
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.paths = Paths(*(root / name for name in ("config", "data", "cache", "state")))
        self.paths.prepare()
        self.db = Database(self.paths.database)

    def window(self, prefs):
        start = perf_counter()
        window = MainWindow(self.paths, self.db, prefs)
        window.show()
        QTest.qWait(50)
        self.addCleanup(window.close)
        print(f"\nCZI offscreen Qt {qVersion()} | show/process {((perf_counter()-start)*1000):.0f} ms including 50 ms wait")
        return window

    def collect_one(self, *titles):
        from test_core import payload
        moment = now_utc()
        now, day = stamp(moment), local_day(moment)
        cisa = BY_ID["cisa-kev"]
        run = self.db.new_run("manual", None, str(day), now, (cisa,))
        self.db.start_source(run, cisa.id, now)
        records = tuple(kev(cisa, payload(title, number=1234 + index, day=str(day)), moment).observations[0]
                        for index, title in enumerate(titles or ("Fixture vulnerability",)))
        self.db.finish_source(run, cisa, now, records, "ok")
        self.db.finish_run(run, "complete", now)
        return self.db.list_findings()[0]["event_id"]

    def buttons(self, window, text):
        return [control for control in window.findChildren(QPushButton) if control.text() == text]

    def test_offline_launch_navigation_and_window_state(self):
        with patch("czi.ui.refresh", side_effect=AssertionError("Offline UI made a collection request")):
            main = self.window(Preferences(offline=True, schedule=True))
            main.tick()
            self.assertFalse(main.refresh_button.isEnabled())
            self.assertEqual(len(main.beat_buttons), 2 + len(Track) + 2)
            self.assertIn("OFFLINE EDITION", main.state_text.text())
            self.assertIs(main.stack.currentWidget(), main.front_scroll)
            self.assertTrue(main.ticker.isHidden())
            self.assertIsNone(main.edition.lead)
            for view in NAV:
                main.navigate(view)
                self.assertEqual(main.view, view)
                self.assertNotIn("This edition could not", main.statusBar().currentMessage())
            main.navigate("Saved Reading List")
            self.assertEqual(main.findings.rows, [])
            self.assertIn("NO MATCHING DISPATCHES", main.findings.results.text())
            main.show_compact()
            self.assertTrue(main.compact.isVisible())
            self.assertIn("0 recent KEV designations", main.compact_summary.text())
            main.toggle_theme()
            self.assertEqual(main.prefs.theme, "light")
            main.close()
            self.assertTrue(Preferences.load(self.paths.prefs).geometry)

    def test_real_persisted_data_flow_reader_notes_search_archive_and_plain_text(self):
        from test_core import payload
        event_id = self.collect_one()
        moment = now_utc()
        day = local_day(moment)
        text = self.paths.data / "import.md"
        text.write_text("# Original\n<img src=file:///secret>\n" + "A long fixture line\n" * 12000, encoding="utf-8")
        version = import_report(self.db, text, day, "GUI fixture", "markdown", stamp(moment))

        window = self.window(Preferences(offline=True))
        self.assertIsNotNone(window.edition.lead)
        self.assertEqual(window.edition.lead.id, event_id)
        self.assertFalse(window.ticker.isHidden())
        window.navigate(Track.OFFENSIVE)
        self.assertEqual(len(window.findings.rows), 1)
        self.assertNotIn("Dashboard", window.findings.title.text())
        window.open_item(event_id)
        self.assertIs(window.stack.currentWidget(), window.reader)
        self.assertIn("CVE-", window.reader.heading.text())
        self.assertIn("source synopsis", window.reader.body_note.text().lower())
        self.assertEqual(window.reader.progress.accessibleName(), "Reading progress")
        window.reader.note.setPlainText("Kept offline")
        window.reader.saved.setChecked(True)
        window.reader.review.setCurrentText("Reviewed")
        window.reader.save.click()
        self.assertEqual(self.db.detail(event_id)["note"], "Kept offline")
        window.back_to_edition()
        window.navigate("Saved Reading List")
        self.assertEqual(len(window.findings.rows), 1)
        window.open_item(event_id)
        self.assertEqual(window.reader.note.toPlainText(), "Kept offline")
        self.assertTrue(window.reader.saved.isChecked())

        window.focus_search()
        self.assertTrue(window.search_overlay.isVisible())
        window.search_overlay.search.setText("nonexistent identifier")
        QTest.qWait(180)
        self.assertEqual(window.search_overlay.rows, [])
        window.search_overlay.search.setText("CVE-2026")
        QTest.qWait(180)
        self.assertEqual(len(window.search_overlay.rows), 1)
        window.search_overlay.list.setCurrentRow(0)
        window.search_overlay.open_current()
        self.assertEqual(window.view, "reader")
        self.assertEqual(window.current_story_id, event_id)
        window.escape()
        self.assertNotEqual(window.view, "reader")

        window.navigate("Report Archive")
        self.assertEqual(window.archive.revision_id, version)
        self.assertIn("<img src=file:///secret>", window.archive.body.toPlainText())
        self.assertTrue(window.archive.body.isReadOnly())

    def test_continue_reading_wraps_real_headlines_and_rejects_missing_story(self):
        from test_core import payload
        moment = now_utc()
        now, day = stamp(moment), local_day(moment)
        cisa = BY_ID["cisa-kev"]
        run = self.db.new_run("manual", None, str(day), now, (cisa,))
        self.db.start_source(run, cisa.id, now)
        records = tuple(
            kev(cisa, payload(day=str(day), number=7300 + index,
                              title="A deliberately long source headline for the native continue-reading layout "
                                   + str(index)), moment).observations[0]
            for index in range(2)
        )
        self.db.finish_source(run, cisa, now, records, "ok")
        self.db.finish_run(run, "complete", now)
        window = self.window(Preferences(offline=True))
        selected = window.edition.stories[0]
        window.open_item(selected.id)
        self.assertTrue(window.reader.next_stories)
        self.assertGreater(window.reader.continue_layout.count(), 0)
        window.open_item(99999999)
        self.assertEqual(window.current_story_id, selected.id)
        self.assertEqual(window.reader.row["event_id"], selected.id)
        self.assertEqual(window.view, "reader")

    def test_button_text_is_literal_and_section_labels_are_not_clipped(self):
        from PySide6.QtGui import QKeySequence
        from czi.ui_findings import button
        self.assertEqual(button("AT&T & partners").text(), "AT&&T && partners")
        self.assertEqual(button("AT&T").shortcut(), QKeySequence())
        window = self.window(Preferences(offline=True))
        for name, control in window.beat_buttons.items():
            with self.subTest(section=str(name)):
                self.assertGreaterEqual(control.width(), control.sizeHint().width())

    def test_ticker_shows_ampersands(self):
        self.collect_one("AT&T Router Command Injection")
        window = self.window(Preferences(offline=True))
        self.assertIn("AT&&T", window.ticker_button.text())
        self.assertTrue(window.ticker_button.shortcut().isEmpty())

    def test_leaving_a_story_keeps_unsaved_notes_and_reading_state(self):
        first = self.collect_one("First fixture", "Second fixture", "Third fixture")
        window = self.window(Preferences(offline=True))

        def continue_reading():
            window.reader.continue_layout.itemAt(1).widget().click()

        def search_result():
            window.focus_search()
            window.search_overlay.open_current()

        routes = {"escape": lambda: QTest.keyClick(window.reader.note, Qt.Key.Key_Escape),
                  "back": window.reader.back.click, "continue": continue_reading, "next": lambda: window.step_story(1),
                  "search": search_result, "section": window.beat_buttons["Live Wire"].click,
                  "tray": window.restore_front, "close": window.close}
        for name, leave in routes.items():
            with self.subTest(route=name):
                window.open_item(first)
                window.reader.note.setPlainText(f"Typed before {name}")
                window.reader.tags.setText(f"tag-{name}")
                window.reader.saved.setChecked(not window.reader.saved.isChecked())
                expected = window.reader.saved.isChecked()
                leave()
                row = self.db.detail(first)
                self.assertEqual((row["note"], row["tags"], bool(row["saved"])),
                                 (f"Typed before {name}", [f"tag-{name}"], expected))

    def test_reading_without_edits_writes_nothing(self):
        event_id = self.collect_one()
        window = self.window(Preferences(offline=True))
        window.open_item(event_id)
        with patch.object(self.db, "set_state", side_effect=AssertionError("No edit was made")):
            window.back_to_edition()
        self.assertEqual(window.view, NAV[0])

    def test_notes_that_cannot_be_saved_hold_the_page_once(self):
        event_id = self.collect_one()
        window = self.window(Preferences(offline=True))
        window.open_item(event_id)
        window.reader.note.setPlainText("x" * 16001)
        window.beat_buttons["Live Wire"].click()
        self.assertEqual(window.view, "reader")
        self.assertFalse(window.beat_buttons["Live Wire"].isChecked())
        self.assertIn("16,000", window.statusBar().currentMessage())
        window.reader.note.appendPlainText("still too long")
        window.close()
        self.assertTrue(window.isVisible())
        window.back_to_edition()
        self.assertEqual(window.view, NAV[0])
        self.assertEqual(self.db.detail(event_id)["note"], "")

    def test_enter_in_search_opens_the_typed_match_not_the_previous_list(self):
        self.collect_one("Alpha appliance flaw", "Beta gateway flaw")
        window = self.window(Preferences(offline=True))
        window.focus_search()
        QTest.keyClicks(window.search_overlay.search, "alpha")
        QTest.keyClick(window.search_overlay.search, Qt.Key.Key_Return)
        self.assertIn("Alpha", window.reader.heading.text())
        window.focus_search()
        QTest.keyClicks(window.search_overlay.search, "no such filing")
        QTest.keyClick(window.search_overlay.search, Qt.Key.Key_Return)
        self.assertTrue(window.search_overlay.isVisible())

    def test_paging_starts_at_the_top_and_survives_opening_a_story(self):
        self.collect_one(*(f"Paged fixture {index}" for index in range(120)))
        window = self.window(Preferences(offline=True))
        window.navigate("Live Wire")
        QTest.qWait(20)
        bar = window.findings.area.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.assertGreater(bar.value(), 0)
        window.findings.next.click()
        QTest.qWait(20)
        self.assertEqual((window.findings.offset, bar.value()), (50, 0))
        window.open_item(window.findings.rows[0]["event_id"])
        window.back_to_edition()
        self.assertEqual((window.view, window.findings.offset), ("Live Wire", 50))
        window.navigate("Live Wire")
        self.assertEqual(window.findings.offset, 0)

    def test_source_health_is_reachable_without_a_tray(self):
        self.collect_one()
        window = self.window(Preferences(offline=True))
        self.buttons(window, "SOURCE HEALTH")[0].click()
        self.assertEqual(window.view, "Source Health")

    def test_opening_a_story_restores_a_minimized_window_and_keeps_it_maximized(self):
        event_id = self.collect_one()
        window = self.window(Preferences(offline=True))
        window.showMaximized()
        window.setWindowState(window.windowState() | Qt.WindowState.WindowMinimized)
        self.assertTrue(window.isMinimized())
        window.open_item(event_id)
        self.assertFalse(window.isMinimized())
        self.assertTrue(window.isMaximized())
        window.restore_front()
        self.assertTrue(window.isMaximized())

    def test_export_over_an_existing_file_says_so_and_keeps_it(self):
        moment = now_utc()
        source = self.paths.data / "import.md"
        source.write_text("# Original", encoding="utf-8")
        import_report(self.db, source, local_day(moment), "GUI fixture", "markdown", stamp(moment))
        window = self.window(Preferences(offline=True))
        window.navigate("Report Archive")
        target = self.paths.data / "taken.md"
        target.write_text("keep", encoding="utf-8")
        with patch("czi.ui.QFileDialog.getSaveFileName", return_value=(str(target), "Report text")) as dialog:
            window.archive.export()
        self.assertIn("already exists", window.statusBar().currentMessage())
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")
        self.assertTrue(dialog.call_args.kwargs["options"] & QFileDialog.Option.DontConfirmOverwrite)

    def test_app_schedule_retries_a_failed_slot_after_a_pause(self):
        with patch("czi.ui.due_day", return_value=local_day(now_utc())):
            window = self.window(Preferences(schedule=True))
            with patch.object(window, "start_collection") as start:
                window.tick()
                start.assert_called_once_with("app")
                cisa = BY_ID["cisa-kev"]
                day = str(local_day(now_utc()))
                for minutes, expected in ((1, 0), (20, 1)):
                    start.reset_mock()
                    at = stamp(now_utc() - timedelta(minutes=minutes))
                    run = self.db.new_run("app", day, day, at, (cisa,))
                    self.db.finish_run(run, "failed", at)
                    window.tick()
                    self.assertEqual(start.call_count, expected, f"{minutes} minutes after a failure")

    def test_worker_cancel_and_join_without_network(self):
        faulthandler.dump_traceback_later(12)
        self.addCleanup(faulthandler.cancel_dump_traceback_later)
        def fake(*_, cancel, progress, **__):
            progress("Fixture worker active")
            return RunResult("cancelled" if cancel.wait(1.0) else "failed")
        with patch("czi.ui.refresh", side_effect=fake):
            window = self.window(Preferences())
            window.manual_refresh()
            sleep(0.02)
            self.app.processEvents()
            self.assertIsNotNone(window.thread)
            window.close()
            for _ in range(25):
                sleep(0.05)
                self.app.processEvents()
                if window.thread is None and not window.isVisible():
                    break
            self.assertIsNone(window.thread)
            self.assertFalse(window.isVisible())

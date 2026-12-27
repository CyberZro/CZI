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
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from czi.ui import MainWindow, NAV


@unittest.skipUnless(QT, "Run with PySide6 and QT_QPA_PLATFORM=offscreen for the native desktop smoke")
class DesktopSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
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

    def collect_one(self):
        from test_core import payload
        moment = now_utc()
        now, day = stamp(moment), local_day(moment)
        cisa = BY_ID["cisa-kev"]
        run = self.db.new_run("manual", None, str(day), now, (cisa,))
        self.db.start_source(run, cisa.id, now)
        record = kev(cisa, payload(day=str(day)), moment).observations[0]
        self.db.finish_source(run, cisa, now, (record,), "ok")
        self.db.finish_run(run, "complete", now)
        return self.db.list_findings()[0]["event_id"]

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

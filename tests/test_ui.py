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
    from PySide6.QtCore import Qt, qVersion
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

    def test_offline_launch_navigation_and_window_state(self):
        with patch("czi.ui.refresh", side_effect=AssertionError("Offline UI made a collection request")):
            main = self.window(Preferences(offline=True, schedule=True))
            main.tick()
            self.assertFalse(main.refresh_button.isEnabled())
            self.assertEqual(main.nav.count(), 16)
            self.assertIn("Offline mode", main.state_text.text())
            self.assertTrue(main.dashboard.alert.isHidden())
            for view in NAV:
                main.navigate(view)
                self.assertEqual(main.view, view)
                self.assertNotIn("Local view could not", main.statusBar().currentMessage())
            main.show_compact()
            self.assertTrue(main.compact.isVisible())
            self.assertIn("0 recent KEV", main.compact_summary.text())
            main.close()
            self.assertTrue(Preferences.load(self.paths.prefs).geometry)

    def test_real_persisted_data_flow_notes_search_archive_and_plain_text(self):
        from test_core import payload
        moment = now_utc()
        now, day = stamp(moment), local_day(moment)
        cisa = BY_ID["cisa-kev"]
        run = self.db.new_run("manual", None, str(day), now, (cisa,))
        self.db.start_source(run, cisa.id, now)
        record = kev(cisa, payload(day=str(day)), moment).observations[0]
        self.db.finish_source(run, cisa, now, (record,), "ok")
        self.db.finish_run(run, "complete", now)
        text = self.paths.data / "import.md"
        text.write_text("# Original\n<img src=file:///secret>\n" + "A long fixture line\n" * 12000, encoding="utf-8")
        version = import_report(self.db, text, day, "GUI fixture", "markdown", now)

        window = self.window(Preferences(offline=True))
        self.assertFalse(window.dashboard.alert.isHidden())
        window.navigate(Track.OFFENSIVE)
        self.assertEqual(window.findings.model.rowCount(), 1)
        self.assertIn("CVE-", window.findings.detail.heading.text())
        window.findings.detail.note.setPlainText("Kept offline")
        window.findings.detail.saved.setChecked(True)
        window.findings.detail.review.setCurrentText("Reviewed")
        window.findings.detail.save.click()
        window.navigate("Saved Intelligence")
        self.assertEqual(window.findings.model.rowCount(), 1)
        self.assertEqual(window.findings.detail.note.toPlainText(), "Kept offline")
        window.findings.search.setText("nonexistent identifier")
        QTest.qWait(210)
        self.assertEqual(window.findings.model.rowCount(), 0)
        window.navigate("Report Archive")
        self.assertEqual(window.archive.revision_id, version)
        self.assertIn("<img src=file:///secret>", window.archive.body.toPlainText())
        self.assertTrue(window.archive.body.isReadOnly())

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

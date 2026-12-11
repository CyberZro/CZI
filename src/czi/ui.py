from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sqlite3
from threading import Event

from PySide6.QtCore import QByteArray, QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QInputDialog, QMainWindow, QMenu, QPlainTextEdit, QSizePolicy,
    QSpinBox, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import APP_ID, NAME
from .collection import RunResult, refresh
from .domain import Track
from .editorial import opportunities
from .news import Story
from .reports import archive, export_report, import_report, revision, shortlist, trend_snapshot
from .sources import SOURCES, enabled_sources
from .timekeeping import CENTRAL, civil_start, display, due_day, iso_day, local_day, now_utc, parse, stamp
from .ui_findings import FindingDetail, FindingsPage, button, scroll
from .ui_news import NewsFront
from .ui_theme import icon, label, style


NAV = ("Front page", "Read First", "Critical Alerts", *Track, "Research Opportunities",
       "Saved Intelligence", "Report Archive", "Intelligence Trends", "Source Health", "Settings")


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def plain(text="", *, report=False):
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setPlainText(text)
    if report:
        widget.setObjectName("report")
    return widget


def find_button(row, open_item):
    title = row["title"]
    title = (title[:100] + "…") if len(title) > 101 else title
    widget = button(title, lambda _=False, id_=row["event_id"]: open_item(id_))
    widget.setMinimumWidth(0)
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    widget.setToolTip(row["title"].replace("<", "‹").replace(">", "›"))
    return widget


def count_alerts(store, since):
    with store.read() as db:
        return db.execute("SELECT count(*) FROM findings WHERE urgent=1 AND relevance_at>=?", (since,)).fetchone()[0]


class ArchivePage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host, self.revision_id = host, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 17, 22, 15)
        layout.addWidget(label("Report Archive", "title"))
        layout.addWidget(label("Original imports and prior digest revisions remain unchanged.", "muted", wrap=True))
        bar = QHBoxLayout()
        self.month = QComboBox()
        self.month.setAccessibleName("Report archive month")
        bar.addWidget(self.month)
        self.versions = QComboBox()
        self.versions.setAccessibleName("Report revision")
        bar.addWidget(self.versions, 1)
        bar.addWidget(button("Import…", self.ingest))
        self.save = button("Export…", self.export)
        bar.addWidget(self.save)
        layout.addLayout(bar)
        self.info = label("", "eyebrow", wrap=True)
        layout.addWidget(self.info)
        self.body = plain(report=True)
        self.body.setAccessibleName("Report contents as plain text")
        layout.addWidget(self.body, 1)
        self.month.currentIndexChanged.connect(self.list_versions)
        self.versions.currentIndexChanged.connect(self.show_version)

    def reload(self, select=None):
        previous = self.month.currentData()
        rows = archive(self.host.store)
        months = sorted({r["report_day"][:7] for r in rows}, reverse=True)
        self.month.blockSignals(True)
        self.month.clear()
        self.month.addItem("All months", "")
        for m in months:
            self.month.addItem(m, m)
        self.month.setCurrentIndex(max(0, self.month.findData(previous)) if select is None else 0)
        self.month.blockSignals(False)
        self.list_versions(select=select)

    def list_versions(self, _=None, *, select=None):
        self.versions.blockSignals(True)
        self.versions.clear()
        for item in archive(self.host.store, month=self.month.currentData() or ""):
            self.versions.addItem(f"{item['report_day']} · #{item['id']} · {item['kind']} · {item['coverage']}", item["id"])
        if select is not None:
            self.versions.setCurrentIndex(max(0, self.versions.findData(select)))
        self.versions.blockSignals(False)
        self.show_version()

    def show_version(self):
        self.revision_id = self.versions.currentData()
        self.save.setEnabled(self.revision_id is not None)
        if self.revision_id is None:
            self.info.setText("Archive is empty")
            self.body.setPlainText("A completed or partial collection can generate a digest. You can also import historical reports.")
            return
        row = revision(self.host.store, self.revision_id)
        self.info.setText(f"REVISION #{row['id']}  /  {row['coverage']}  /  {row['provenance']}"
                          + (f"  /  supersedes #{row['parent_id']}" if row["parent_id"] else ""))
        self.body.setPlainText(row["body"].decode("utf-8"))

    def ingest(self):
        file, _ = QFileDialog.getOpenFileName(self, "Import historical report", "", "Reports (*.md *.txt *.json)")
        if not file:
            return
        date_text, ok = QInputDialog.getText(self, "Historical report date", "Date (YYYY-MM-DD)",
                                             text=str(local_day(now_utc())))
        if not ok:
            return
        source, ok = QInputDialog.getText(self, "Historical provenance", "Source label for this original")
        if not ok:
            return
        day = iso_day(date_text)
        if day is None:
            self.host.message("Import rejected · enter a valid YYYY-MM-DD date")
            return
        kind = {".md": "markdown", ".txt": "text", ".json": "json"}.get(Path(file).suffix.lower(), "text")
        try:
            id_ = import_report(self.host.store, Path(file), day, source, kind, stamp(now_utc()))
        except (OSError, ValueError, sqlite3.Error) as err:
            self.host.message(f"Report import failed · {err}")
        else:
            self.reload(select=id_)
            self.host.message("Historical report preserved · imported claims are unverified")

    def export(self):
        if self.revision_id is None:
            return
        file, selection = QFileDialog.getSaveFileName(self, "Export one report revision", "",
                                                     "Report text (*.md *.txt);;CZI report JSON (*.json);;Exact original (*)")
        if not file:
            return
        mode = "json" if selection.startswith("CZI") else "original" if selection.startswith("Exact") else "body"
        try:
            export_report(self.host.store, self.revision_id, Path(file), mode)
        except (OSError, ValueError, sqlite3.Error) as err:
            self.host.message(f"Report export failed · {err}")
        else:
            self.host.message("Report revision exported")


class SettingsPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 17, 22, 15)
        layout.addWidget(label("Settings", "title"))
        layout.addWidget(label("Collection and background scheduling are opt-in. No service is installed from Settings.",
                               "muted", wrap=True))
        form = QFormLayout()
        self.boxes = {}
        for name, caption in (("offline", "Work offline (blocks collection)"),
                              ("schedule", "Run while the app is open at 09:30 America/Chicago"),
                              ("notifications", "Request tray notifications for newly captured KEV designations"),
                              ("compact_on_top", "Keep compact mode above other windows when supported")):
            box = QCheckBox(caption)
            self.boxes[name] = box
            form.addRow(box)
        self.accent = QComboBox()
        self.accent.addItems(["violet", "blue", "green"])
        self.density = QComboBox()
        self.density.addItems(["comfortable", "compact"])
        form.addRow("Accent", self.accent)
        form.addRow("Density", self.density)
        self.weights = []
        for name in ("Operational urgency", "Research significance", "Practical opportunity"):
            box = QSpinBox()
            box.setRange(1, 10)
            self.weights.append(box)
            form.addRow(name + " weight", box)
        layout.addLayout(form)
        layout.addWidget(label("Allowlisted sources", "section"))
        self.sources = {}
        for source in SOURCES:
            cb = QCheckBox(source.name + (" (endpoint pending validation)" if not source.default_enabled else ""))
            cb.setToolTip(source.confidence)
            self.sources[source.id] = cb
            layout.addWidget(cb)
        layout.addWidget(button("Apply settings", self.apply, primary=True))
        layout.addStretch()

    def load(self):
        prefs = self.host.prefs
        for name, box in self.boxes.items():
            box.setChecked(getattr(prefs, name))
        for s in SOURCES:
            self.sources[s.id].setChecked(s.id in self.host.active_ids())
        self.accent.setCurrentText(prefs.accent)
        self.density.setCurrentText(prefs.density)
        for box, value in zip(self.weights, prefs.weights):
            box.setValue(value)

    def apply(self):
        prefs = replace(self.host.prefs, **{name: box.isChecked() for name, box in self.boxes.items()},
                        accent=self.accent.currentText(), density=self.density.currentText(),
                        weights=tuple(b.value() for b in self.weights),
                        disabled_sources=tuple(s.id for s in SOURCES if not self.sources[s.id].isChecked()),
                        optional_sources=tuple(s.id for s in SOURCES if not s.default_enabled
                                               and self.sources[s.id].isChecked()))
        try:
            prefs.save(self.host.paths.prefs)
        except OSError:
            self.host.message("Preferences could not be saved")
            return
        self.host.prefs = prefs
        self.host.apply_style()
        if prefs.offline and self.host.cancel:
            self.host.cancel.set()
        self.host.update_header()
        self.host.message("Preferences saved locally")
        QTimer.singleShot(0, self.host.tick)


class CollectionWorker(QObject):
    progress = Signal(str)
    done = Signal(object)

    def __init__(self, host, trigger, cancel):
        super().__init__()
        self.paths, self.store, self.prefs = host.paths, host.store, host.prefs
        self.trigger, self.cancel = trigger, cancel

    @Slot()
    def execute(self):
        try:
            outcome = refresh(self.paths, self.store, self.prefs, trigger=self.trigger, cancel=self.cancel,
                              progress=self.progress.emit)
        except Exception as err:
            outcome = RunResult("local operation failed", sources=(("local", type(err).__name__, 0, ""),))
        self.done.emit(outcome)


class MainWindow(QMainWindow):
    def __init__(self, paths, store, prefs):
        super().__init__()
        self.paths, self.store, self.prefs = paths, store, prefs
        self.thread = self.worker = self.cancel = None
        self.closing = False
        self.view = NAV[0]
        self.setWindowTitle(f"{NAME} (CZI)")
        self.setMinimumSize(780, 520)
        self.resize(1320, 875)
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(page)
        header = QFrame()
        header.setObjectName("header")
        top = QHBoxLayout(header)
        top.setContentsMargins(17, 12, 17, 12)
        top.addWidget(label("CZI", "brand"))
        brand = QVBoxLayout()
        brand.setSpacing(1)
        brand.addWidget(label(NAME, "section"))
        self.state_text = label("", "caption")
        brand.addWidget(self.state_text)
        top.addLayout(brand, 1)
        self.clock = label("", "mono")
        top.addWidget(self.clock)
        top.addWidget(button("Compact", self.show_compact))
        self.refresh_button = button("Refresh sources", self.manual_refresh, primary=True)
        top.addWidget(self.refresh_button)
        root.addWidget(header)
        navbox = QHBoxLayout()
        navbox.setContentsMargins(16, 4, 16, 4)
        root.addLayout(navbox)
        navbox.addWidget(button("Front page", self.restore_dashboard))
        for title, choices in (("Sections", tuple(Track)), ("More", (
                "Read First", "Critical Alerts", "Research Opportunities", "Intelligence Trends",
                "Source Health", "Settings"))):
            entry = button(title)
            menu = QMenu(entry)
            for name in choices:
                action = menu.addAction(str(name))
                action.triggered.connect(lambda checked=False, n=name: self.navigate(n))
            entry.setMenu(menu)
            navbox.addWidget(entry)
        navbox.addWidget(button("Search", self.focus_search))
        navbox.addWidget(button("Saved", lambda: self.navigate("Saved Intelligence")))
        navbox.addWidget(button("Archive", lambda: self.navigate("Report Archive")))
        navbox.addStretch()
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.news = NewsFront(self)
        self.reader = FindingDetail(store, self.message)
        self.reader.heading.setObjectName("storyTitle")
        self.reader.summary.setObjectName("storyBody")
        reader_page = QWidget()
        reader_layout = QVBoxLayout(reader_page)
        reader_layout.setContentsMargins(32, 16, 32, 20)
        reader_layout.addWidget(button("Back to headlines", self.back_to_news))
        reader_layout.addWidget(self.reader)
        notes = button("Saved status and notes")
        notes.setCheckable(True)
        notes.toggled.connect(self.reader.reviewbox.setVisible)
        reader_layout.addWidget(notes)
        self.reader_notes = notes
        self.reader_scroll = scroll(reader_page)
        self.return_view = NAV[0]
        self.findings = FindingsPage(store, lambda: self.prefs, self.message)
        self.research = plain()
        self.trends = plain()
        self.health_text = plain()
        self.archive = ArchivePage(self)
        self.settings = SettingsPage(self)
        self.settings_scroll = scroll(self.settings)
        for widget in (self.news, self.reader_scroll, self.findings, self.research, self.trends, self.health_text,
                       self.archive, self.settings_scroll):
            self.stack.addWidget(widget)
        self.compact = QDialog(self)
        self.compact.setWindowTitle(f"{NAME} · Compact")
        self.compact.resize(480, 300)
        comp = QVBoxLayout(self.compact)
        comp.addWidget(label("CZI / Compact briefing", "section"))
        self.compact_summary = label("", "muted", wrap=True)
        comp.addWidget(self.compact_summary)
        self.compact_list = QVBoxLayout()
        comp.addLayout(self.compact_list, 1)
        comp.addWidget(button("Open front page", self.restore_dashboard, primary=True))
        self.tray = self.make_tray()
        self.apply_style()
        if prefs.geometry:
            self.restoreGeometry(QByteArray.fromBase64(prefs.geometry.encode()))
        if prefs.compact_geometry:
            self.compact.restoreGeometry(QByteArray.fromBase64(prefs.compact_geometry.encode()))
        self.show_view(NAV[0])
        self.health_key = self.header_key()
        self.operational = QTimer(self)
        self.operational.setInterval(20000)
        self.operational.timeout.connect(self.tick)
        self.operational.start()
        self.wallclock = QTimer(self)
        self.wallclock.setInterval(1000)
        self.wallclock.timeout.connect(self.set_clock)
        self.wallclock.start()
        self.set_clock()
        self.update_header()
        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.search_shortcut.activated.connect(self.focus_search)

    def active_ids(self):
        return {s.id for s in enabled_sources(self.prefs.disabled_sources, self.prefs.optional_sources)}

    def apply_style(self):
        style(self.prefs.accent, self.prefs.density)
        self.setWindowIcon(icon(self.prefs.accent))
        if self.tray:
            self.tray.setIcon(self.windowIcon())
        shown = self.compact.isVisible()
        self.compact.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.prefs.compact_on_top)
        if shown:
            self.compact.show()

    def make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self)
        tray.setToolTip(f"{NAME} (CZI)")
        menu = QMenu(self)
        for title, fn in (("Open front page", self.restore_dashboard), ("Compact Mode", self.show_compact),
                          ("Refresh Sources", self.manual_refresh), ("Today's Briefing", self.today_report),
                          ("Source Health", lambda: self.restore_view("Source Health")),
                          ("Settings", lambda: self.restore_view("Settings")), ("Quit", self.close)):
            action = QAction(title, menu)
            action.triggered.connect(fn)
            menu.addAction(action)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.restore_dashboard()
                               if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        return tray

    def message(self, text):
        self.statusBar().showMessage(text, 11000)

    def set_clock(self):
        self.clock.setText(now_utc().astimezone(CENTRAL).strftime("%a %d %b · %H:%M:%S %Z"))

    def header_key(self):
        latest = self.store.health()["latest"] or {}
        return latest.get("id"), latest.get("status"), local_day(now_utc())

    def update_header(self):
        health = self.store.health()
        latest, previous = health["latest"] or {}, health["last_success"] or {}
        enabled = self.active_ids()
        network = ("Offline mode" if self.prefs.offline else "Collecting" if self.thread else
                   "Last run unavailable" if latest.get("status") == "failed" else
                   "Partial coverage" if latest.get("status") == "partial" else "Local edition")
        self.state_text.setText(f"{network}  ·  Last complete refresh {display(previous['completed_at'])}"
                                if previous.get("completed_at") else network)
        self.refresh_button.setEnabled(not self.prefs.offline and not self.thread and bool(enabled))

    def top_rows(self, now):
        with self.store.read() as db:
            return shortlist(self.store, db, local_day(now), stamp(now), self.prefs.weights)

    def show_view(self, name):
        self.view = name
        now = now_utc()
        try:
            if name == NAV[0] or isinstance(name, Track):
                self.news.load(now, name if isinstance(name, Track) else None)
                self.stack.setCurrentWidget(self.news)
            elif name == "Report Archive":
                self.archive.reload()
                self.stack.setCurrentWidget(self.archive)
            elif name == "Settings":
                self.settings.load()
                self.stack.setCurrentWidget(self.settings_scroll)
            elif name == "Source Health":
                self.health_text.setPlainText(self.describe_health(now))
                self.stack.setCurrentWidget(self.health_text)
            elif name == "Intelligence Trends":
                self.trends.setPlainText(self.describe_trends(now))
                self.stack.setCurrentWidget(self.trends)
            elif name == "Research Opportunities":
                rows = opportunities(self.top_rows(now))
                self.research.setPlainText("RESEARCH OPPORTUNITIES\n\n" + ("\n\n".join(
                    f"{r.headline}\n{r.action}\nAcceptance: {r.acceptance}\nEvidence: {r.citation}" for r in rows)
                    or "No defensible follow-up is available in this window."))
                self.stack.setCurrentWidget(self.research)
            else:
                mode = name if isinstance(name, Track) else {"Read First": "first", "Critical Alerts": "urgent",
                                                             "Saved Intelligence": "saved"}.get(name, "all")
                self.findings.configure(name, mode)
                self.stack.setCurrentWidget(self.findings)
        except (ValueError, sqlite3.Error, OSError):
            self.message("Local view could not be loaded. Check data storage and the source-health log.")

    def describe_health(self, now):
        data = self.store.health()
        latest = data["latest"] or {}
        successful = data["last_success"] or {}
        out = ["SOURCE HEALTH", "",
               f"Last run: {latest.get('status', 'none')} · {display(latest.get('started_at'))} → {display(latest.get('completed_at'))}",
               f"Last fully successful enabled-source run: {display(successful.get('completed_at'))}",
               "Scheduling target: 09:30 America/Chicago. Failure never clears prior findings or reports.", ""]
        for row in data["sources"]:
            status = row["status"] or "not attempted"
            seen = parse(row["last_success"])
            if row["id"] not in self.active_ids():
                status = "disabled"
            elif seen and now - seen > timedelta(hours=36):
                status += " · stale"
            out += [f"{row['name']} · {status.upper()}",
                    f"{row['track']} · {row['confidence']}", row["endpoint"],
                    f"Last attempt: {display(row['started_at'])} · Last success: {display(row['last_success'])}",
                    f"Last change: {display(row['last_change'])} · HTTP: {row['http_status'] or '—'} · "
                    f"Cache hits: {row['cache_hits'] or 0} · Retry after: {display(row['retry_at'])}",
                    row["error"] or "", ""]
        return "\n".join(out)

    def describe_trends(self, now):
        result = ["INTELLIGENCE TRENDS", "", "Distinct collected events by track. Counts do not imply underlying prevalence.", ""]
        for days in (7, 30):
            for row in trend_snapshot(self.store, local_day(now), days):
                result.extend([f"{days}-DAY  /  {row['track']}", f"{row['start']} to {row['end']} · "
                               f"{row['distinct']} qualifying events · {row['covered']}/{days} covered days · {row['confidence']}",
                               row["limitation"], row["counterevidence"], row["relevance"], row["test"]])
                for event in row["examples"]:
                    result.append(f"  {event['title']} · {event['observation']['original_url']}")
                result.append("")
        return "\n".join(result)

    def navigate(self, name):
        self.show_view(NAV[NAV.index(name)])

    def restore_view(self, name):
        self.compact.hide()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.navigate(name)

    def restore_dashboard(self):
        self.restore_view(NAV[0])

    def today_report(self):
        self.restore_view("Report Archive")
        today = str(local_day(now_utc()))
        rows = [r for r in archive(self.store, month=today[:7])
                if r["report_day"] == today and r["kind"] == "collection digest"]
        if rows:
            chosen = next((r for r in rows if r["coverage"] == "complete"), rows[0])
            self.archive.reload(select=chosen["id"])
        else:
            self.message("No collection digest has been archived for today")

    def open_item(self, id_):
        self.compact.hide()
        self.show()
        self.return_view = self.view if isinstance(self.view, Track) else NAV[0]
        self.reader.load(id_)
        if self.reader.row:
            story = Story.from_row(self.reader.row)
            self.reader.identity.setText(f"{story.section}   /   {story.publisher}   /   {story.dateline}   /   {story.evidence}")
        self.reader_notes.setChecked(False)
        self.reader.reviewbox.setVisible(False)
        self.view = "Story"
        self.stack.setCurrentWidget(self.reader_scroll)
        self.reader_scroll.verticalScrollBar().setValue(0)

    def back_to_news(self):
        if self.news.now and self.news.section == (self.return_view if isinstance(self.return_view, Track) else None):
            self.view = self.return_view
            self.stack.setCurrentWidget(self.news)
        else:
            self.navigate(self.return_view)

    def focus_search(self):
        if self.stack.currentWidget() is not self.findings:
            self.view = "finding"
            self.findings.configure("Search intelligence")
            self.stack.setCurrentWidget(self.findings)
        self.findings.search.setFocus()

    def update_compact(self):
        now = now_utc()
        rows = self.top_rows(now)
        active = count_alerts(self.store, stamp(civil_start(local_day(now) - timedelta(days=29))))
        latest = self.store.health()["latest"] or {}
        self.compact_summary.setText(f"{active} recent KEV alerts · {latest.get('status', 'not collected')} · "
                                     f"{display(latest.get('completed_at'))}\n"
                                     "Priority research: Offensive Security / AGI / Emerging Technology")
        clear(self.compact_list)
        for row in rows[:3]:
            self.compact_list.addWidget(find_button(row, self.open_item))
        if not rows:
            self.compact_list.addWidget(label("No qualifying cached items.", "muted"))

    def show_compact(self):
        self.update_compact()
        self.compact.show()
        self.compact.raise_()

    def tick(self):
        try:
            key = self.header_key()
            if key != self.health_key:
                self.health_key = key
                self.update_header()
                if self.view in {NAV[0], "Source Health"} or isinstance(self.view, Track):
                    self.show_view(self.view)
                if self.compact.isVisible():
                    self.update_compact()
            if self.prefs.schedule and not self.prefs.offline and not self.thread and self.active_ids():
                today = due_day(now_utc())
                if today and not self.store.attempted(str(today)):
                    self.start_collection("app")
        except (sqlite3.Error, OSError):
            self.message("Scheduler could not read the local database")

    def manual_refresh(self):
        self.start_collection("manual")

    def start_collection(self, trigger):
        if self.thread or self.prefs.offline or not self.active_ids():
            return
        self.cancel = Event()
        self.thread = QThread(self)
        self.worker = CollectionWorker(self, trigger, self.cancel)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.execute)
        self.worker.progress.connect(self.message)
        self.worker.done.connect(self.collection_done)
        self.worker.done.connect(self.thread.quit)
        self.thread.finished.connect(self.worker.deleteLater)
        self.thread.finished.connect(self.collection_settled)
        self.thread.start()
        self.update_header()

    @Slot(object)
    def collection_done(self, result):
        self.message(f"Collection {result.status}" + (f" · report revision #{result.report_id}" if result.report_id else ""))
        if self.tray and self.prefs.notifications and result.run_id and self.tray.supportsMessages():
            with self.store.read() as db:
                count = db.execute("""SELECT count(*) FROM collection_runs r JOIN events e
                    ON e.first_seen_at BETWEEN r.started_at AND r.completed_at JOIN findings f ON f.event_id=e.id
                    WHERE r.id=? AND f.urgent=1 AND f.relevance_at>=?""",
                                   (result.run_id, stamp(civil_start(local_day(now_utc()) - timedelta(days=1))))).fetchone()[0]
            if count:
                self.tray.showMessage(NAME, f"{count} recent CISA KEV designations collected",
                                      QSystemTrayIcon.MessageIcon.Warning, 8000)

    @Slot()
    def collection_settled(self):
        thread = self.thread
        self.thread = self.worker = self.cancel = None
        thread.deleteLater()
        if self.closing:
            QTimer.singleShot(0, self.close)
            return
        self.update_header()
        self.health_key = self.header_key()
        if self.view in {NAV[0], "Source Health"} or isinstance(self.view, Track):
            self.show_view(self.view)
        if self.compact.isVisible():
            self.update_compact()

    def closeEvent(self, event: QCloseEvent):
        if self.thread:
            self.closing = True
            self.cancel.set()
            self.message("Cancelling collection before closing")
            event.ignore()
            return
        self.operational.stop()
        self.compact.hide()
        if self.tray:
            self.tray.hide()
        try:
            replace(self.prefs, geometry=bytes(self.saveGeometry().toBase64()).decode(),
                    compact_geometry=bytes(self.compact.saveGeometry().toBase64()).decode()).save(self.paths.prefs)
        except OSError:
            pass
        event.accept()


def run(paths, store, prefs):
    app = QApplication([])
    app.setApplicationName(NAME)
    app.setOrganizationName("CyberZro")
    app.setDesktopFileName(APP_ID)
    window = MainWindow(paths, store, prefs)
    window.show()
    return app.exec()

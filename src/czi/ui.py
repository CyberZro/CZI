from dataclasses import replace
from datetime import timedelta
from pathlib import Path
import sqlite3
from threading import Event

from PySide6.QtCore import QByteArray, QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QInputDialog, QLineEdit, QMainWindow, QMenu, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import APP_ID, NAME
from .collection import RunResult, refresh
from .domain import Track
from .editorial import opportunities
from .newsroom import BEAT_LABELS, CziEdition, CziStory, build_edition, edition_label, edition_number, relative_time, story_from_row
from .reports import archive, export_report, import_report, revision, shortlist, trend_snapshot
from .sources import SOURCES, enabled_sources
from .timekeeping import CENTRAL, civil_start, display, due_day, iso_day, local_day, now_utc, parse, stamp
from .ui_covers import EditorialCover
from .ui_findings import FindingsPage, SearchOverlay, StoryIndexItem, button, literal, scroll, wrapped
from .ui_reader import StoryReader
from .ui_theme import icon, label, style


NAV = ("Front Page", "Breaking", "Daily Brief", *Track, "Live Wire", "Deep Analysis",
       "Saved Reading List", "Report Archive", "Source Health", "Settings")

RETRY_AFTER = timedelta(minutes=15)


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


def plain(text=""):
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    widget.setPlainText(text)
    widget.setObjectName("analysisText")
    return widget


def headline_button(story: CziStory, open_story, role="headline") -> QPushButton:
    widget = button(wrapped(story.title), lambda _=False: open_story(story.id))
    widget.setObjectName(role)
    widget.setAccessibleName(story.title)
    widget.setToolTip(story.title.replace("<", "‹").replace(">", "›"))
    widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return widget


def story_meta(story: CziStory) -> str:
    return (f"{story.source}  /  {relative_time(story.relevance_at)}  /  {story.read_minutes} MIN READ"
            f"  /  {story.evidence}")


class FrontPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.theme = host.prefs.theme
        self.covers = []
        self.edition = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 30)
        root.setSpacing(22)

        self.hero_grid = QGridLayout()
        self.hero_grid.setContentsMargins(0, 0, 0, 0)
        self.hero_grid.setHorizontalSpacing(22)
        self.hero_grid.setVerticalSpacing(24)
        for column in range(12):
            self.hero_grid.setColumnStretch(column, 1)
        root.addLayout(self.hero_grid)

        self.lead_widget = QWidget()
        self.lead_layout = QVBoxLayout(self.lead_widget)
        self.lead_layout.setContentsMargins(0, 0, 0, 0)
        self.lead_layout.setSpacing(10)
        self.secondary_widget = QFrame()
        self.secondary_widget.setObjectName("columnRule")
        self.secondary_layout = QVBoxLayout(self.secondary_widget)
        self.secondary_layout.setContentsMargins(20, 0, 0, 0)
        self.secondary_layout.setSpacing(7)
        self.wire_widget = QFrame()
        self.wire_widget.setObjectName("columnRule")
        self.wire_layout = QVBoxLayout(self.wire_widget)
        self.wire_layout.setContentsMargins(20, 0, 0, 0)
        self.wire_layout.setSpacing(5)

        self.brief_band = QFrame()
        self.brief_band.setObjectName("briefBand")
        self.brief_layout = QVBoxLayout(self.brief_band)
        self.brief_layout.setContentsMargins(20, 18, 20, 20)
        self.brief_layout.setSpacing(9)
        root.addWidget(self.brief_band)

        self.beats = QVBoxLayout()
        self.beats.setSpacing(28)
        root.addLayout(self.beats)
        root.addStretch(1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        width = self.width()
        for widget in (self.lead_widget, self.secondary_widget, self.wire_widget):
            self.hero_grid.removeWidget(widget)
        if not self.edition or not self.edition.lead:
            self.hero_grid.addWidget(self.lead_widget, 0, 0, 1, 12)
            return
        has_secondary = not self.secondary_widget.isHidden()
        if width >= 1180:
            if has_secondary:
                self.hero_grid.addWidget(self.lead_widget, 0, 0, 1, 7)
                self.hero_grid.addWidget(self.secondary_widget, 0, 7, 1, 3)
                self.hero_grid.addWidget(self.wire_widget, 0, 10, 1, 2)
            else:
                self.hero_grid.addWidget(self.lead_widget, 0, 0, 1, 9)
                self.hero_grid.addWidget(self.wire_widget, 0, 9, 1, 3)
        elif width >= 820:
            self.hero_grid.addWidget(self.lead_widget, 0, 0, 1, 12)
            if has_secondary:
                self.hero_grid.addWidget(self.secondary_widget, 1, 0, 1, 6)
                self.hero_grid.addWidget(self.wire_widget, 1, 6, 1, 6)
            else:
                self.hero_grid.addWidget(self.wire_widget, 1, 0, 1, 12)
        else:
            self.hero_grid.addWidget(self.lead_widget, 0, 0, 1, 12)
            self.hero_grid.addWidget(self.secondary_widget, 1, 0, 1, 12)
            self.hero_grid.addWidget(self.wire_widget, 2, 0, 1, 12)

    def set_theme(self, theme):
        self.theme = theme
        for cover in self.covers:
            cover.set_theme(theme)

    def cover(self, story, height=220):
        result = EditorialCover(story, self.theme)
        result.setMinimumHeight(height)
        result.setMaximumHeight(height * 2)
        self.covers.append(result)
        return result

    def load(self, edition: CziEdition, health):
        del health
        self.edition = edition
        self.covers = []
        for layout in (self.lead_layout, self.secondary_layout, self.wire_layout,
                       self.brief_layout, self.beats):
            clear(layout)
        self.load_lead(edition)
        self.load_secondary(edition.secondary)
        self.load_wire(edition)
        self.load_brief(edition.brief)
        self.load_beats(edition)
        self.reflow()

    def load_lead(self, edition):
        if not edition.lead:
            self.lead_layout.addWidget(label("THE DAILY CYBERSECURITY EDITION", "eyebrow"))
            self.lead_layout.addWidget(label("The front page is ready for source filings.", "heroTitle", wrap=True))
            self.lead_layout.addWidget(label(
                "No qualifying cached stories are available. CZI has not contacted publishers on launch. "
                "Refresh approved sources when online, or inspect Source Health before troubleshooting.",
                "deck", wrap=True))
            actions = QHBoxLayout()
            refresh = button("REFRESH APPROVED SOURCES", self.host.manual_refresh, primary=True)
            refresh.setEnabled(not self.host.prefs.offline and bool(self.host.active_ids()))
            actions.addWidget(refresh)
            actions.addWidget(button("SOURCE HEALTH", lambda: self.host.navigate("Source Health")))
            actions.addStretch(1)
            self.lead_layout.addLayout(actions)
            self.secondary_widget.hide()
            self.wire_widget.hide()
            return
        self.secondary_widget.setVisible(bool(edition.secondary))
        self.wire_widget.show()
        story = edition.lead
        kicker = ("BREAKING // " if story.urgent else "LEAD DISPATCH // ") + story.beat.upper()
        self.lead_layout.addWidget(label(kicker, "critical" if story.urgent else "gold", wrap=True))
        self.lead_layout.addWidget(self.cover(story, 300))
        self.lead_layout.addWidget(headline_button(story, self.host.open_item, "heroLink"))
        self.lead_layout.addWidget(label(story.summary, "deck", wrap=True))
        self.lead_layout.addWidget(label(story_meta(story), "mono", wrap=True))
        related = [item for item in edition.secondary if item.id != story.id][:3]
        if related:
            self.lead_layout.addWidget(label("RELATED COVERAGE", "eyebrow"))
            for item in related:
                self.lead_layout.addWidget(headline_button(item, self.host.open_item, "wireLink"))
        self.lead_layout.addStretch(1)

    def load_secondary(self, stories):
        self.secondary_layout.addWidget(label("Top Stories", "section"))
        self.secondary_layout.addWidget(label("EDITORS' SECONDARY PACKAGE", "eyebrow"))
        for story in stories:
            self.secondary_layout.addWidget(self.cover(story, 125))
            self.secondary_layout.addWidget(headline_button(story, self.host.open_item))
            self.secondary_layout.addWidget(label(story.summary, "muted", wrap=True))
            self.secondary_layout.addWidget(label(story_meta(story), "caption", wrap=True))
        if not stories:
            self.secondary_layout.addWidget(label("Additional ranked stories will appear here as source filings arrive.",
                                                  "muted", wrap=True))
        self.secondary_layout.addStretch(1)

    def load_wire(self, edition):
        self.wire_layout.addWidget(label("Live Wire", "section"))
        self.wire_layout.addWidget(label("CHRONOLOGICAL  /  AUTO-UPDATING", "critical"))
        stories = {story.id: story for story in edition.stories}
        for item in edition.wire:
            story = stories[item.story_id]
            row = QHBoxLayout()
            row.addWidget(label(item.at, "mono"))
            row.addWidget(label(item.source.upper(), "caption"))
            row.addStretch(1)
            self.wire_layout.addLayout(row)
            self.wire_layout.addWidget(headline_button(story, self.host.open_item, "wireLink"))
        if not edition.wire:
            self.wire_layout.addWidget(label("No dated dispatches are cached.", "muted", wrap=True))
        self.wire_layout.addStretch(1)
        self.wire_layout.addWidget(button("OPEN FULL LIVE WIRE", lambda: self.host.navigate("Live Wire")))

    def load_brief(self, stories):
        self.brief_band.setVisible(bool(stories))
        if not stories:
            return
        self.brief_layout.addWidget(label("THE CYBERZRO DAILY BRIEF  /  EDITORS' SPOTLIGHT", "gold"))
        self.brief_layout.addWidget(label("Five source-filed stories selected for significance, not click volume.",
                                          "muted", wrap=True))
        for index, story in enumerate(stories, 1):
            row = QHBoxLayout()
            number = label(f"{index:02d}", "briefNumber")
            number.setMinimumWidth(48)
            row.addWidget(number)
            body = QVBoxLayout()
            body.addWidget(headline_button(story, self.host.open_item))
            body.addWidget(label(f"{story.beat.upper()}  /  {story.source}  /  {relative_time(story.relevance_at)}",
                                 "mono", wrap=True))
            row.addLayout(body, 1)
            self.brief_layout.addLayout(row)

    def load_beats(self, edition):
        for beat in edition.beats:
            if beat.stories[0].id in ({edition.lead.id} if edition.lead else set()):
                stories = beat.stories[1:]
            else:
                stories = beat.stories
            if not stories:
                continue
            header = QHBoxLayout()
            header.addWidget(label(beat.label, "section"))
            header.addStretch(1)
            header.addWidget(button("OPEN BEAT", lambda _=False, t=Track(beat.track): self.host.navigate(t)))
            self.beats.addLayout(header)
            if beat.pattern == "feature-rail":
                self.beat_feature(stories)
            elif beat.pattern == "photo-strip":
                self.beat_strip(stories)
            else:
                self.beat_ledger(stories)

    def beat_feature(self, stories):
        layout = QHBoxLayout()
        lead = stories[0]
        layout.addWidget(self.cover(lead, 230), 5)
        body = QVBoxLayout()
        body.addWidget(label(lead.subtrack.upper() or "FEATURE DISPATCH", "eyebrow", wrap=True))
        body.addWidget(headline_button(lead, self.host.open_item))
        body.addWidget(label(lead.summary, "muted", wrap=True))
        body.addWidget(label(story_meta(lead), "caption", wrap=True))
        for story in stories[1:4]:
            body.addWidget(headline_button(story, self.host.open_item, "wireLink"))
        body.addStretch(1)
        layout.addLayout(body, 7)
        self.beats.addLayout(layout)

    def beat_strip(self, stories):
        layout = QHBoxLayout()
        layout.setSpacing(18)
        for story in stories[:3]:
            column = QVBoxLayout()
            column.addWidget(self.cover(story, 160))
            column.addWidget(headline_button(story, self.host.open_item))
            column.addWidget(label(story_meta(story), "caption", wrap=True))
            column.addStretch(1)
            layout.addLayout(column, 1)
        self.beats.addLayout(layout)

    def beat_ledger(self, stories):
        for story in stories[:5]:
            self.beats.addWidget(StoryIndexItem(story, self.host.open_item, compact=True))


class ArchivePage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host, self.revision_id = host, None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.addWidget(label("THE PUBLICATION RECORD", "eyebrow"))
        layout.addWidget(label("Report Archive", "title"))
        layout.addWidget(label("Original imports and prior digest revisions remain unchanged and source-attributed.",
                               "muted", wrap=True))
        bar = QHBoxLayout()
        self.month = QComboBox()
        self.month.setAccessibleName("Report archive month")
        bar.addWidget(self.month)
        self.versions = QComboBox()
        self.versions.setAccessibleName("Report revision")
        bar.addWidget(self.versions, 1)
        bar.addWidget(button("IMPORT FILING…", self.ingest))
        self.save = button("EXPORT REVISION…", self.export)
        bar.addWidget(self.save)
        layout.addLayout(bar)
        self.info = label("", "eyebrow", wrap=True)
        layout.addWidget(self.info)
        self.body = plain()
        self.body.setAccessibleName("Report contents as plain text")
        layout.addWidget(self.body, 1)
        self.month.currentIndexChanged.connect(self.list_versions)
        self.versions.currentIndexChanged.connect(self.show_version)

    def reload(self, select=None):
        previous = self.month.currentData()
        rows = archive(self.host.store)
        months = sorted({row["report_day"][:7] for row in rows}, reverse=True)
        self.month.blockSignals(True)
        self.month.clear()
        self.month.addItem("All months", "")
        for month in months:
            self.month.addItem(month, month)
        self.month.setCurrentIndex(max(0, self.month.findData(previous)) if select is None else 0)
        self.month.blockSignals(False)
        self.list_versions(select=select)

    def list_versions(self, _=None, *, select=None):
        self.versions.blockSignals(True)
        self.versions.clear()
        for item in archive(self.host.store, month=self.month.currentData() or ""):
            self.versions.addItem(f"{item['report_day']} · #{item['id']} · {item['kind']} · {item['coverage']}",
                                  item["id"])
        if select is not None:
            self.versions.setCurrentIndex(max(0, self.versions.findData(select)))
        self.versions.blockSignals(False)
        self.show_version()

    def show_version(self):
        self.revision_id = self.versions.currentData()
        self.save.setEnabled(self.revision_id is not None)
        if self.revision_id is None:
            self.info.setText("THE ARCHIVE IS EMPTY")
            self.body.setPlainText("A completed or partial collection can generate a digest. "
                                   "Historical reports can also be imported without changing their original bytes.")
            return
        row = revision(self.host.store, self.revision_id)
        self.info.setText(f"REVISION #{row['id']}  /  {row['coverage']}  /  {row['provenance']}"
                          + (f"  /  SUPERSEDES #{row['parent_id']}" if row["parent_id"] else ""))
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
        file, selection = QFileDialog.getSaveFileName(
            self, "Export one report revision", "",
            "Report text (*.md *.txt);;CZI report JSON (*.json);;Exact original (*)",
            options=QFileDialog.Option.DontConfirmOverwrite)
        if not file:
            return
        mode = "json" if selection.startswith("CZI") else "original" if selection.startswith("Exact") else "body"
        try:
            export_report(self.host.store, self.revision_id, Path(file), mode)
        except FileExistsError:
            self.host.message("That file already exists and was left unchanged · choose another name")
        except (OSError, ValueError, sqlite3.Error) as err:
            self.host.message(f"Report export failed · {err}")
        else:
            self.host.message("Report revision exported")


class SettingsPage(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.addWidget(label("LOCAL PUBLICATION CONTROLS", "eyebrow"))
        layout.addWidget(label("Edition Settings", "title"))
        layout.addWidget(label("Collection and background scheduling remain opt-in. No service is installed here.",
                               "muted", wrap=True))
        form = QFormLayout()
        self.boxes = {}
        for name, caption in (("offline", "Work offline (blocks collection)"),
                              ("schedule", "Run while CZI is open at 09:30 America/Chicago"),
                              ("notifications", "Request tray notices for newly captured KEV designations"),
                              ("compact_on_top", "Keep the compact brief above other windows when supported")):
            box = QCheckBox(caption)
            self.boxes[name] = box
            form.addRow(box)
        self.theme = QComboBox()
        self.theme.addItem("Dark Broadsheet", "dark")
        self.theme.addItem("Newsprint Light", "light")
        self.density = QComboBox()
        self.density.addItems(["comfortable", "compact"])
        form.addRow("Edition appearance", self.theme)
        form.addRow("Reading density", self.density)
        self.weights = []
        for name in ("Operational urgency", "Research significance", "Practical opportunity"):
            box = QSpinBox()
            box.setRange(1, 10)
            self.weights.append(box)
            form.addRow(name + " weight", box)
        layout.addLayout(form)
        layout.addWidget(label("Allowlisted source filings", "section"))
        self.sources = {}
        for source in SOURCES:
            box = QCheckBox(source.name + (" (endpoint pending validation)" if not source.default_enabled else ""))
            box.setToolTip(source.confidence)
            self.sources[source.id] = box
            layout.addWidget(box)
        layout.addWidget(button("APPLY EDITION SETTINGS", self.apply, primary=True))
        layout.addStretch(1)

    def load(self):
        prefs = self.host.prefs
        for name, box in self.boxes.items():
            box.setChecked(getattr(prefs, name))
        for source in SOURCES:
            self.sources[source.id].setChecked(source.id in self.host.active_ids())
        self.theme.setCurrentIndex(max(0, self.theme.findData(prefs.theme)))
        self.density.setCurrentText(prefs.density)
        for box, value in zip(self.weights, prefs.weights):
            box.setValue(value)

    def apply(self):
        prefs = replace(
            self.host.prefs,
            **{name: box.isChecked() for name, box in self.boxes.items()},
            theme=self.theme.currentData(), density=self.density.currentText(),
            weights=tuple(box.value() for box in self.weights),
            disabled_sources=tuple(source.id for source in SOURCES if not self.sources[source.id].isChecked()),
            optional_sources=tuple(source.id for source in SOURCES if not source.default_enabled
                                   and self.sources[source.id].isChecked()),
        )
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
        self.host.message("Edition preferences saved locally")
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
        self.previous_view = NAV[0]
        self.current_story_id = None
        self.edition = None
        self.setWindowTitle(f"{NAME} (CZI)")
        self.setMinimumSize(780, 560)
        self.resize(1440, 960)

        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.setCentralWidget(page)
        self.build_masthead(root)

        self.ticker = QFrame()
        self.ticker.setObjectName("ticker")
        ticker_layout = QHBoxLayout(self.ticker)
        ticker_layout.setContentsMargins(20, 7, 20, 7)
        ticker_layout.addWidget(label("BREAKING WIRE", "critical"))
        self.ticker_button = button("", lambda: self.open_item(self.ticker_button.property("storyId")))
        self.ticker_button.setObjectName("wireLink")
        ticker_layout.addWidget(self.ticker_button, 1)
        self.ticker_time = label("", "mono")
        ticker_layout.addWidget(self.ticker_time)
        root.addWidget(self.ticker)
        self.ticker.hide()

        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self.front = FrontPage(self)
        self.front_scroll = scroll(self.front)
        self.findings = FindingsPage(store, lambda: self.prefs, self.message, self.open_item)
        self.reader = StoryReader(store, self.message, self.back_to_edition, self.open_item)
        self.analysis = plain()
        self.health_text = plain()
        self.archive = ArchivePage(self)
        self.settings = SettingsPage(self)
        self.settings_scroll = scroll(self.settings)
        for widget in (self.front_scroll, self.findings, self.reader, self.analysis,
                       self.health_text, self.archive, self.settings_scroll):
            self.stack.addWidget(widget)

        self.compact = QDialog(self)
        self.compact.setWindowTitle(f"{NAME} · Compact Brief")
        self.compact.resize(520, 340)
        compact_layout = QVBoxLayout(self.compact)
        compact_layout.addWidget(label("CZI / THE COMPACT DAILY BRIEF", "eyebrow"))
        self.compact_summary = label("", "muted", wrap=True)
        compact_layout.addWidget(self.compact_summary)
        self.compact_list = QVBoxLayout()
        compact_layout.addLayout(self.compact_list, 1)
        compact_layout.addWidget(button("OPEN FRONT PAGE", self.restore_front, primary=True))
        self.search_overlay = SearchOverlay(store, self.open_item, self)
        self.tray = self.make_tray()
        self.apply_style()
        if prefs.geometry:
            self.restoreGeometry(QByteArray.fromBase64(prefs.geometry.encode()))
        if prefs.compact_geometry:
            self.compact.restoreGeometry(QByteArray.fromBase64(prefs.compact_geometry.encode()))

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
        self.show_view(NAV[0])

        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.search_shortcut.activated.connect(self.focus_search)
        self.search_slash = QShortcut(QKeySequence("/"), self)
        self.search_slash.activated.connect(self.slash_search)
        self.next_shortcut = QShortcut(QKeySequence("J"), self)
        self.next_shortcut.activated.connect(lambda: self.step_story(1))
        self.previous_shortcut = QShortcut(QKeySequence("K"), self)
        self.previous_shortcut.activated.connect(lambda: self.step_story(-1))
        self.escape_shortcut = QShortcut(QKeySequence("Escape"), self)
        self.escape_shortcut.activated.connect(self.escape)

    def build_masthead(self, root):
        edition = QFrame()
        edition.setObjectName("editionBar")
        top = QHBoxLayout(edition)
        top.setContentsMargins(20, 7, 20, 7)
        self.dateline = label("", "mono")
        top.addWidget(self.dateline)
        self.state_text = label("", "caption")
        top.addWidget(self.state_text, 1)
        top.addWidget(button("SEARCH  CTRL+K", self.focus_search))
        top.addWidget(button("SAVED READING", lambda: self.navigate("Saved Reading List")))
        self.theme_button = button("", self.toggle_theme)
        top.addWidget(self.theme_button)
        top.addWidget(button("COMPACT BRIEF", self.show_compact))
        self.refresh_button = button("REFRESH SOURCES", self.manual_refresh, primary=True)
        self.refresh_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        top.addWidget(self.refresh_button)
        root.addWidget(edition)

        masthead = QFrame()
        masthead.setObjectName("masthead")
        brand = QVBoxLayout(masthead)
        brand.setContentsMargins(20, 15, 20, 13)
        brand.setSpacing(2)
        brand.addWidget(label("CYBERZRO INTELLIGENCE", "wordmark"))
        brand.addWidget(label("THE DAILY CYBERSECURITY, THREAT INTELLIGENCE & AI-SECURITY PUBLICATION",
                              "mastheadSub", wrap=True))
        root.addWidget(masthead)

        beat_frame = QFrame()
        beat_frame.setObjectName("beatBar")
        self.beat_layout = QHBoxLayout(beat_frame)
        self.beat_layout.setContentsMargins(20, 4, 20, 4)
        self.beat_layout.setSpacing(18)
        self.beat_buttons = {}
        names = [NAV[0], NAV[1], *Track, "Live Wire", "Deep Analysis"]
        for name in names:
            text = BEAT_LABELS[name] if isinstance(name, Track) else str(name)
            control = button(text.upper(), lambda _=False, n=name: self.navigate(n))
            control.setCheckable(True)
            control.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
            self.beat_layout.addWidget(control)
            self.beat_buttons[name] = control
        self.beat_layout.addStretch(1)
        self.beat_layout.addWidget(button("DEEP ARCHIVE", lambda: self.navigate("Report Archive")))
        self.beat_layout.addWidget(button("SOURCE HEALTH", lambda: self.navigate("Source Health")))
        self.beat_layout.addWidget(button("SETTINGS", lambda: self.navigate("Settings")))
        self.beat_scroll = QScrollArea()
        self.beat_scroll.setObjectName("beatScroll")
        self.beat_scroll.setWidgetResizable(True)
        self.beat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.beat_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.beat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.beat_scroll.setFixedHeight(58)
        self.beat_scroll.setWidget(beat_frame)
        root.addWidget(self.beat_scroll)

    def active_ids(self):
        return {source.id for source in enabled_sources(self.prefs.disabled_sources, self.prefs.optional_sources)}

    def apply_style(self):
        style(self.prefs.theme, self.prefs.density)
        self.setWindowIcon(icon(self.prefs.theme))
        self.theme_button.setText("NEWSPRINT LIGHT" if self.prefs.theme == "dark" else "DARK BROADSHEET")
        self.front.set_theme(self.prefs.theme)
        self.reader.set_theme(self.prefs.theme)
        if self.tray:
            self.tray.setIcon(self.windowIcon())
        shown = self.compact.isVisible()
        self.compact.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.prefs.compact_on_top)
        if shown:
            self.compact.show()

    def toggle_theme(self):
        theme = "light" if self.prefs.theme == "dark" else "dark"
        self.prefs = replace(self.prefs, theme=theme)
        try:
            self.prefs.save(self.paths.prefs)
        except OSError:
            self.message("Theme changed for this session but could not be persisted")
        self.apply_style()
        self.settings.load()

    def make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return None
        tray = QSystemTrayIcon(self)
        tray.setToolTip(f"{NAME} (CZI)")
        menu = QMenu(self)
        for title, callback in (("Open Front Page", self.restore_front), ("Compact Brief", self.show_compact),
                                ("Refresh Sources", self.manual_refresh), ("Today's Briefing", self.today_report),
                                ("Source Health", lambda: self.restore_view("Source Health")),
                                ("Edition Settings", lambda: self.restore_view("Settings")), ("Quit", self.close)):
            action = QAction(title, menu)
            action.triggered.connect(callback)
            menu.addAction(action)
        tray.setContextMenu(menu)
        tray.activated.connect(lambda reason: self.restore_front()
                               if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        return tray

    def message(self, text):
        self.statusBar().showMessage(text, 11000)

    def set_clock(self):
        moment = now_utc()
        local = moment.astimezone(CENTRAL)
        self.clock_text = local.strftime("%b %d, %Y  ·  %H:%M:%S %Z").upper()
        self.dateline.setText(f"{self.clock_text}  ·  EDITION NO. {edition_number(local_day(moment))}"
                              f"  ·  {edition_label(moment)}")

    def header_key(self):
        latest = self.store.health()["latest"] or {}
        return latest.get("id"), latest.get("status")

    def update_header(self):
        health = self.store.health()
        latest, previous = health["latest"] or {}, health["last_success"] or {}
        enabled = self.active_ids()
        network = ("OFFLINE EDITION" if self.prefs.offline else "COLLECTING FILINGS" if self.thread else
                   "SOURCE RUN FAILED" if latest.get("status") == "failed" else "CACHED · NO CONNECTIVITY PROBE")
        self.state_text.setText(f"{network}  ·  LAST COMPLETE {display(previous.get('completed_at'))}")
        self.refresh_button.setEnabled(not self.prefs.offline and not self.thread and bool(enabled))

    def load_edition(self):
        self.edition = build_edition(self.store, self.prefs.weights)
        self.update_ticker()
        return self.edition

    def update_ticker(self):
        if not self.edition or not self.edition.breaking:
            self.ticker.hide()
            return
        story = self.edition.breaking[0]
        self.ticker_button.setText(literal(wrapped(story.title, 100)))
        self.ticker_button.setProperty("storyId", story.id)
        self.ticker_button.setAccessibleName(story.title)
        self.ticker_time.setText(relative_time(story.relevance_at))
        self.ticker.show()

    def top_rows(self, now):
        with self.store.read() as db:
            return shortlist(self.store, db, local_day(now), stamp(now), self.prefs.weights)

    def mark_section(self, name):
        for key, control in self.beat_buttons.items():
            control.setChecked(key == name)

    def show_view(self, name, *, resume=False):
        if self.view == "reader" and not self.reader.leave():
            self.mark_section(self.previous_view)
            return
        if self.view != "reader":
            self.previous_view = self.view
        self.view = name
        now = now_utc()
        try:
            if name == NAV[0]:
                self.front.load(self.load_edition(), self.store.health())
                self.stack.setCurrentWidget(self.front_scroll)
            elif name == "Report Archive":
                self.archive.reload()
                self.stack.setCurrentWidget(self.archive)
            elif name == "Settings":
                self.settings.load()
                self.stack.setCurrentWidget(self.settings_scroll)
            elif name == "Source Health":
                self.health_text.setPlainText(self.describe_health(now))
                self.stack.setCurrentWidget(self.health_text)
            elif name == "Deep Analysis":
                self.analysis.setPlainText(self.describe_analysis(now))
                self.stack.setCurrentWidget(self.analysis)
            else:
                mode = name if isinstance(name, Track) else {
                    "Daily Brief": "first", "Breaking": "urgent", "Saved Reading List": "saved",
                    "Live Wire": "wire",
                }.get(name, "all")
                title = BEAT_LABELS[name] if isinstance(name, Track) else {
                    "Daily Brief": "The Daily Brief", "Breaking": "Breaking Wire",
                    "Saved Reading List": "Saved Reading List", "Live Wire": "Live Intelligence Wire",
                }.get(name, str(name))
                if resume:
                    self.findings.reload()
                else:
                    self.findings.configure(title, mode)
                self.stack.setCurrentWidget(self.findings)
        except (ValueError, sqlite3.Error, OSError):
            self.message("This edition could not be loaded. Check local storage and Source Health.")
        self.mark_section(name)

    def describe_health(self, now):
        data = self.store.health()
        latest = data["latest"] or {}
        successful = data["last_success"] or {}
        out = ["SOURCE HEALTH / COLLECTION DESK", "",
               f"Last run: {latest.get('status', 'none')} · {display(latest.get('started_at'))} → "
               f"{display(latest.get('completed_at'))}",
               f"Last fully successful enabled-source run: {display(successful.get('completed_at'))}",
               "Scheduling target: 09:30 America/Chicago. Failure never clears prior stories or reports.", ""]
        for row in data["sources"]:
            status = row["status"] or "not attempted"
            seen = parse(row["last_success"])
            if row["id"] not in self.active_ids():
                status = "disabled"
            elif seen and now - seen > timedelta(hours=36):
                status += " · stale"
            out += [f"{row['name']} · {status.upper()}", f"{row['track']} · {row['confidence']}", row["endpoint"],
                    f"Last attempt: {display(row['started_at'])} · Last success: {display(row['last_success'])}",
                    f"Last change: {display(row['last_change'])} · HTTP: {row['http_status'] or '—'} · "
                    f"Cache hits: {row['cache_hits'] or 0} · Retry after: {display(row['retry_at'])}",
                    row["error"] or "", ""]
        return "\n".join(out)

    def describe_analysis(self, now):
        rows = opportunities(self.top_rows(now))
        result = ["DEEP ANALYSIS / RESEARCH & COVERAGE", "",
                  "Source-linked follow-up is deliberately separated from observed evidence.", "",
                  "RESEARCH DIRECTIONS", ""]
        result.extend(f"{item.headline}\n{item.action}\nAcceptance: {item.acceptance}\nEvidence: {item.citation}\n"
                      for item in rows)
        if not rows:
            result.append("No defensible source-linked follow-up is available in this window.\n")
        result.extend(["", "COLLECTION COVERAGE / NOT PREVALENCE", "",
                       "Distinct collected events by track. Counts do not imply underlying prevalence.", ""])
        for days in (7, 30):
            for row in trend_snapshot(self.store, local_day(now), days):
                result.extend([f"{days}-DAY / {row['track']}", f"{row['start']} to {row['end']} · "
                               f"{row['distinct']} qualifying events · {row['covered']}/{days} covered days · "
                               f"{row['confidence']}", row["limitation"], row["counterevidence"],
                               row["relevance"], row["test"]])
                for event in row["examples"]:
                    result.append(f"  {event['title']} · {event['observation']['original_url']}")
                result.append("")
        return "\n".join(result)

    def navigate(self, name):
        self.show_view(name)

    def reveal(self):
        """Bring the window back from the tray or taskbar without undoing maximized or full screen."""
        self.compact.hide()
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def restore_view(self, name):
        self.reveal()
        self.navigate(name)

    def restore_front(self):
        self.restore_view(NAV[0])

    def today_report(self):
        self.restore_view("Report Archive")
        today = str(local_day(now_utc()))
        rows = [row for row in archive(self.store, month=today[:7])
                if row["report_day"] == today and row["kind"] == "collection digest"]
        if rows:
            chosen = next((row for row in rows if row["coverage"] == "complete"), rows[0])
            self.archive.reload(select=chosen["id"])
        else:
            self.message("No collection digest has been archived for today")

    def open_item(self, id_):
        if id_ is None:
            return
        self.reveal()
        if self.view == "reader" and not self.reader.leave():
            return
        if self.view != "reader":
            self.previous_view = self.view
        edition = self.load_edition()
        try:
            self.reader.load(int(id_))
        except (sqlite3.Error, ValueError, OverflowError):
            self.message("The source filing could not be opened")
            return
        stories = list(edition.stories)
        index = next((pos for pos, story in enumerate(stories) if story.id == int(id_)), -1)
        following = stories[index + 1:index + 5] if index >= 0 else stories[:4]
        self.reader.set_next(following)
        self.current_story_id = int(id_)
        self.view = "reader"
        self.stack.setCurrentWidget(self.reader)

    def back_to_edition(self):
        target = self.previous_view if self.previous_view != "reader" else NAV[0]
        self.show_view(target, resume=True)

    def focus_search(self):
        self.search_overlay.open()

    def slash_search(self):
        if not isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit)):
            self.focus_search()

    def step_story(self, delta):
        if self.search_overlay.isVisible() or isinstance(QApplication.focusWidget(), (QLineEdit, QPlainTextEdit)):
            return
        edition = self.edition or self.load_edition()
        if not edition.stories:
            return
        ids = [story.id for story in edition.stories]
        if self.current_story_id in ids:
            index = (ids.index(self.current_story_id) + delta) % len(ids)
        else:
            index = 0 if delta > 0 else len(ids) - 1
        self.open_item(ids[index])

    def escape(self):
        if self.search_overlay.isVisible():
            self.search_overlay.reject()
        elif self.view == "reader":
            self.back_to_edition()

    def update_compact(self):
        now = now_utc()
        rows = self.top_rows(now)
        active = count_alerts(self.store, stamp(civil_start(local_day(now) - timedelta(days=29))))
        latest = self.store.health()["latest"] or {}
        self.compact_summary.setText(f"{active} recent KEV designations · {latest.get('status', 'not collected')} · "
                                     f"{display(latest.get('completed_at'))}\n"
                                     "The compact brief presents cached source filings, not an independent investigation.")
        clear(self.compact_list)
        for row in rows[:3]:
            story = story_from_row(row)
            self.compact_list.addWidget(headline_button(story, self.open_item))
        if not rows:
            self.compact_list.addWidget(label("No qualifying cached stories.", "muted"))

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
                if self.view in {NAV[0], "Source Health"}:
                    self.show_view(self.view)
                if self.compact.isVisible():
                    self.update_compact()
            if self.prefs.schedule and not self.prefs.offline and not self.thread and self.active_ids():
                today = due_day(now_utc())
                if today and not self.store.attempted(str(today), retry_before=stamp(now_utc() - RETRY_AFTER)):
                    self.start_collection("app")
        except (sqlite3.Error, OSError):
            self.message("The collection desk could not read the local database")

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
        if self.view in {NAV[0], "Source Health"}:
            self.show_view(self.view)
        if self.compact.isVisible():
            self.update_compact()

    def closeEvent(self, event: QCloseEvent):
        if self.view == "reader" and not self.reader.leave():
            event.ignore()
            return
        if self.thread:
            self.closing = True
            self.cancel.set()
            self.message("Cancelling collection before closing")
            event.ignore()
            return
        self.operational.stop()
        self.compact.hide()
        self.search_overlay.hide()
        if self.tray:
            self.tray.hide()
        try:
            replace(self.prefs, geometry=bytes(self.saveGeometry().toBase64()).decode(),
                    compact_geometry=bytes(self.compact.saveGeometry().toBase64()).decode()).save(self.paths.prefs)
        except OSError:
            pass
        event.accept()


def count_alerts(store, since):
    with store.read() as db:
        return db.execute("SELECT count(*) FROM findings WHERE urgent=1 AND relevance_at>=?", (since,)).fetchone()[0]


def run(paths, store, prefs):
    app = QApplication([])
    app.setApplicationName(NAME)
    app.setOrganizationName("CyberZro")
    app.setDesktopFileName(APP_ID)
    window = MainWindow(paths, store, prefs)
    window.show()
    return app.exec()

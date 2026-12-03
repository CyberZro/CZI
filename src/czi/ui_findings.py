from datetime import timedelta
import json
import sqlite3

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QSplitter,
    QTableView, QToolButton, QVBoxLayout, QWidget,
)

from .domain import Emerging, Evidence, Track
from .reports import shortlist
from .security import browser_link, citation
from .timekeeping import civil_start, display, local_day, now_utc, stamp
from .ui_theme import PALETTE, label


def scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(widget)
    return area


def button(text, callback=None, *, primary=False) -> QPushButton:
    b = QPushButton(text)
    if callback:
        b.clicked.connect(callback)
    if primary:
        b.setObjectName("primary")
    return b


class FindingsModel(QAbstractTableModel):
    columns = ("Finding", "Track", "Evidence", "When (Central)")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return (("KEV · " if row["urgent"] else "") + row["title"], row["dominant_track"],
                    row["evidence"], display(row["relevance_at"]))[index.column()]
        if role == Qt.ItemDataRole.ToolTipRole:
            # Qt tooltips interpret angle brackets, so return a signal-free plain projection.
            return row["title"].replace("<", "‹").replace(">", "›")
        if role == Qt.ItemDataRole.ForegroundRole and row["urgent"] and index.column() == 0:
            return QColor(PALETTE["critical"])
        if role == Qt.ItemDataRole.FontRole and row["observation"]["cve_ids"] and index.column() == 0:
            return QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        return None


class FindingDetail(QWidget):
    def __init__(self, store, status):
        super().__init__()
        self.store, self.status, self.row, self.loading = store, status, None, False
        root = QVBoxLayout(self)
        self.heading = label("Select a finding", "section", wrap=True)
        root.addWidget(self.heading)
        self.identity = label("", "eyebrow", wrap=True)
        root.addWidget(self.identity)
        self.summary = label("", wrap=True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        root.addWidget(self.summary)
        links = QHBoxLayout()
        self.open = button("Open publisher", self.open_url)
        self.copy = button("Copy citation", self.copy_url)
        links.addWidget(self.open)
        links.addWidget(self.copy)
        root.addLayout(links)
        self.sections = {}
        for title in ("Evidence, dates and ranking", "Technical context and defensive actions", "Sources and revision history"):
            toggle = QToolButton()
            toggle.setText(title)
            toggle.setCheckable(True)
            toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            toggle.setArrowType(Qt.ArrowType.RightArrow)
            content = label("", "muted", wrap=True)
            content.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            content.hide()
            toggle.toggled.connect(content.setVisible)
            toggle.toggled.connect(lambda state, b=toggle: b.setArrowType(
                Qt.ArrowType.DownArrow if state else Qt.ArrowType.RightArrow))
            self.sections[title] = content
            root.addWidget(toggle)
            root.addWidget(content)
        self.reviewbox = QGroupBox("Local review")
        inner = QVBoxLayout(self.reviewbox)
        reviewbar = QHBoxLayout()
        self.saved = QCheckBox("Saved")
        self.review = QComboBox()
        self.review.setAccessibleName("Review state")
        self.review.addItems(("Unread", "Read", "Reviewed"))
        reviewbar.addWidget(self.saved)
        reviewbar.addWidget(self.review, 1)
        inner.addLayout(reviewbar)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("Tags, comma separated")
        self.tags.setAccessibleName("Finding tags")
        self.tags.setMaxLength(1500)
        inner.addWidget(self.tags)
        self.note = QPlainTextEdit()
        self.note.setAccessibleName("Local research note")
        self.note.setPlaceholderText("Research notes · local only")
        self.note.setMaximumHeight(120)
        inner.addWidget(self.note)
        self.save = button("Save review and notes", self.flush)
        inner.addWidget(self.save)
        root.addWidget(self.reviewbox)
        root.addStretch()
        self.load(None)

    def load(self, id_):
        self.row = self.store.detail(id_) if id_ is not None else None
        row = self.row
        for item in (self.copy, self.open, self.reviewbox):
            item.setEnabled(bool(row))
        if not row:
            self.heading.setText("Select a finding")
            self.identity.clear()
            self.summary.clear()
            for field in self.sections.values():
                field.clear()
            self.note.clear()
            self.tags.clear()
            self.saved.setChecked(False)
            self.review.setCurrentIndex(0)
            return
        obs = row["observation"]
        self.heading.setText(obs["title"])
        self.identity.setText("  /  ".join(filter(None, (obs["track"], obs["subtrack"], obs["evidence"]))))
        self.summary.setText(obs["summary"] or "No technical summary supplied by the collected source.")
        self.open.setEnabled(bool(browser_link(obs["original_url"])))
        self.open.setToolTip("Only recognized publisher origins can be opened directly. Other citations can be copied.")
        self.sections["Evidence, dates and ranking"].setText("\n".join((
            obs["confidence"], f"Publisher: {obs['publisher']}", f"Source URL: {obs['original_url']}",
            f"Event time: {display(obs['event_at'])}", f"Published: {display(obs['published_at'])}",
            f"Source updated: {display(obs['updated_at'])}",
            f"First seen: {display(row['first_seen_at'])}", f"Last seen: {display(row['last_seen_at'])}",
            f"Last material revision: {display(row['material_at'])}",
            f"Date used in list: {row['relevance_basis']}", f"Exploitation: {obs['exploitation_status']}",
            f"Severity: {obs['severity']}", f"Track associations: {', '.join(row['tracks'])}",
            f"Editorial scoring (not confidence): urgency {row['urgency']}, significance {row['significance']}, "
            f"opportunity {row['opportunity']}", row["rationale"],
        )))
        technical = [f"{name}: {value or 'Unknown'}" for name, value in obs["metadata"].items()]
        technical += [f"Defensive action: {s}" for s in obs["defensive_actions"]]
        technical += ["Mechanism, prerequisites and trust boundaries are unspecified unless the source supplies them."]
        self.sections["Technical context and defensive actions"].setText("\n".join(technical))
        evidence_lines = []
        for rel in row["citations"]:
            evidence_lines += [f"{rel['publisher']} · {rel['original_url']}"]
            evidence_lines += [f"{cl['evidence']} · {cl['qualifier']} · {cl['statement']} · {cl['url']}"
                               for cl in rel["claims"]]
        for rev in row["revisions"]:
            previous = json.loads(rev["previous_payload"]) if rev["previous_payload"] else {}
            current = json.loads(rev["payload"])
            keys = ("title", "summary", "metadata", "defensive_actions", "source_version", "confidence")
            changed = ", ".join(name.replace("_", " ") for name in keys if previous.get(name) != current.get(name))
            evidence_lines.append(f"{display(rev['created_at'])} · {rev['reason']} · {changed or 'source fields'}")
        self.sections["Sources and revision history"].setText("\n".join(evidence_lines))
        self.saved.setChecked(bool(row["saved"]))
        self.review.setCurrentText(row["review"])
        self.tags.setText(", ".join(row["tags"]))
        self.note.setPlainText(row["note"])

    def flush(self):
        if self.row is None:
            return
        try:
            self.store.set_state(self.row["event_id"], stamp(now_utc()), saved=self.saved.isChecked(),
                                 review=self.review.currentText(), note=self.note.toPlainText(),
                                 tags=self.tags.text().split(","))
        except (ValueError, sqlite3.Error) as err:
            self.status(f"Review not saved · {err}")
        else:
            self.status("Review saved locally")

    def copy_url(self):
        url = citation(self.row["observation"]["original_url"]) if self.row else ""
        if url:
            QApplication.clipboard().setText(url)
            self.status("Citation copied")

    def open_url(self):
        url = browser_link(self.row["observation"]["original_url"]) if self.row else ""
        if not url:
            return
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setWindowTitle("Open publisher")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText("Hand this URL to the system browser?\n\n" + url)
        dialog.setStandardButtons(QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel)
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if dialog.exec() == QMessageBox.StandardButton.Open and not QDesktopServices.openUrl(QUrl(url)):
            self.status("The system browser did not accept this URL")


class FindingsPage(QWidget):
    def __init__(self, store, preferences, status):
        super().__init__()
        self.store, self.preferences, self.status = store, preferences, status
        self.mode = "all"
        self.offset = 0
        self.page_size = 100
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 14, 22, 15)
        self.title = label("Findings", "title")
        root.addWidget(self.title)
        filter_ = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setAccessibleName("Search intelligence")
        self.search.setPlaceholderText("Search title, summary, CVE, paper or repository ID")
        self.search.setMaxLength(160)
        filter_.addWidget(self.search, 1)
        self.filter_evidence = QComboBox()
        self.filter_evidence.setAccessibleName("Evidence filter")
        self.filter_evidence.addItems(["All evidence", *Evidence])
        filter_.addWidget(self.filter_evidence)
        self.filter_subtrack = QComboBox()
        self.filter_subtrack.setAccessibleName("Emerging technology subtrack")
        self.filter_subtrack.addItems(["All subtracks", *Emerging])
        filter_.addWidget(self.filter_subtrack)
        root.addLayout(filter_)
        split = QSplitter(Qt.Orientation.Horizontal)
        self.model = FindingsModel(self)
        self.table = QTableView()
        self.table.setAccessibleName("Intelligence results")
        self.table.setModel(self.model)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in (1, 2, 3):
            self.table.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        split.addWidget(self.table)
        self.detail = FindingDetail(store, status)
        split.addWidget(scroll(self.detail))
        split.setSizes([550, 390])
        split.setChildrenCollapsible(False)
        root.addWidget(split, 1)
        pagination = QHBoxLayout()
        self.results = label("", "muted")
        self.prev = button("Previous", lambda: self.turn(-1))
        self.next = button("Next", lambda: self.turn(1))
        pagination.addWidget(self.results, 1)
        pagination.addWidget(self.prev)
        pagination.addWidget(self.next)
        root.addLayout(pagination)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(160)
        self.debounce.timeout.connect(self.reload)
        self.search.textChanged.connect(self.invalidate)
        self.filter_subtrack.currentIndexChanged.connect(self.invalidate)
        self.filter_evidence.currentIndexChanged.connect(self.invalidate)
        self.table.selectionModel().currentChanged.connect(self.pick)

    def invalidate(self):
        self.offset = 0
        self.debounce.start()

    def configure(self, title, mode="all", *, select=None):
        self.title.setText(title)
        self.mode = mode
        self.offset = 0
        self.filter_subtrack.setVisible(mode == Track.EMERGING)
        self.search.clear()
        self.filter_evidence.setCurrentIndex(0)
        self.filter_subtrack.setCurrentIndex(0)
        self.debounce.stop()
        self.reload(select=select)

    def reload(self, *, select=None):
        match = {"text": self.search.text(), "weights": self.preferences().weights,
                 "evidence": self.filter_evidence.currentText() if self.filter_evidence.currentIndex() else ""}
        try:
            if self.mode == "first":
                now = now_utc()
                with self.store.read() as db:
                    ranked = shortlist(self.store, db, local_day(now), stamp(now), match["weights"])[:3]
                    rows = [item for item in ranked if (not match["evidence"] or item["evidence"] == match["evidence"])
                            and match["text"].casefold() in (item["title"] + " " + item["summary"]).casefold()]
            else:
                if isinstance(self.mode, Track):
                    match["track"] = self.mode
                if self.mode == Track.EMERGING and self.filter_subtrack.currentIndex():
                    match["subtrack"] = self.filter_subtrack.currentText()
                if self.mode == "saved":
                    match["saved"] = True
                if self.mode == "urgent":
                    match["urgent"] = True
                    match["since"] = stamp(civil_start(local_day(now_utc()) - timedelta(days=29)))
                if select is not None:
                    match["event_id"] = select
                rows = self.store.list_findings(**match, limit=self.page_size + 1, offset=self.offset)
        except sqlite3.Error:
            self.status("Search could not read the database. Retry or check local storage.")
            return
        self.next.setEnabled(len(rows) > self.page_size)
        self.prev.setEnabled(self.offset > 0)
        self.model.set_rows(rows[:self.page_size])
        self.detail.load(None)
        self.results.setText(f"{self.offset + 1}–{self.offset + min(self.page_size, len(rows))} results"
                             if rows else "No matching cached findings")
        if rows:
            self.table.selectRow(0)
            self.detail.load(rows[0]["event_id"])

    def turn(self, delta):
        self.offset = max(0, self.offset + delta * self.page_size)
        self.reload()

    def pick(self, current, _previous):
        if current.isValid() and current.row() < len(self.model.rows):
            self.detail.load(self.model.rows[current.row()]["event_id"])

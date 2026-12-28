"""Ruled editorial story indexes and keyboard-first native search."""
from datetime import timedelta
import sqlite3
import textwrap

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from .domain import Track
from .newsroom import CziStory, build_edition, relative_time, story_from_row
from .timekeeping import civil_start, local_day, now_utc, stamp
from .ui_theme import label


def scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area


def literal(text: str) -> str:
    """Qt buttons treat a single & as a shortcut marker, which would drop it from headlines and section names."""
    return text.replace("&", "&&")


def button(text, callback=None, *, primary=False) -> QPushButton:
    result = QPushButton(literal(text))
    result.setCursor(Qt.CursorShape.PointingHandCursor)
    result.setAutoDefault(False)
    result.setSizePolicy(QSizePolicy.Policy.Expanding if text else QSizePolicy.Policy.Minimum,
                         QSizePolicy.Policy.Preferred)
    if callback:
        result.clicked.connect(callback)
    if primary:
        result.setObjectName("primary")
    return result


def wrapped(value: str, width: int = 74) -> str:
    return "\n".join(textwrap.wrap(value, width=width, break_long_words=True,
                                   break_on_hyphens=True, replace_whitespace=False)) or value


class StoryIndexItem(QFrame):
    def __init__(self, story, open_story, compact=False):
        super().__init__()
        self.setObjectName("storyRule")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 14)
        layout.setSpacing(5)
        kicker = ("BREAKING // " if story.urgent else "") + story.beat.upper()
        if story.subtrack:
            kicker += " // " + story.subtrack.upper()
        layout.addWidget(label(kicker, "critical" if story.urgent else "eyebrow", wrap=True))
        headline = button(wrapped(story.title), lambda _=False: open_story(story.id))
        headline.setObjectName("wireLink" if compact else "headline")
        headline.setAccessibleName(story.title)
        headline.setToolTip(story.title.replace("<", "‹").replace(">", "›"))
        layout.addWidget(headline)
        if story.summary and not compact:
            layout.addWidget(label(story.summary, "muted", wrap=True))
        layout.addWidget(label(f"{story.source}  /  {relative_time(story.relevance_at)}  /  "
                               f"{story.read_minutes} MIN READ", "mono", wrap=True))


class FindingsPage(QWidget):
    """A beat or reading-list index, deliberately not a database table."""

    def __init__(self, store, preferences, status, open_story):
        super().__init__()
        self.store = store
        self.preferences = preferences
        self.status = status
        self.open_story = open_story
        self.mode = "all"
        self.offset = 0
        self.page_size = 50
        self.rows = []
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 17, 22, 15)
        self.title = label("Latest Dispatches", "title", wrap=True)
        root.addWidget(self.title)
        self.description = label("Collected publisher filings, ordered for reading rather than workflow processing.",
                                 "muted", wrap=True)
        root.addWidget(self.description)
        self.search = QLineEdit()
        self.search.setAccessibleName("Search this editorial index")
        self.search.setPlaceholderText("Search headline, synopsis, CVE, paper or repository ID")
        self.search.setMaxLength(160)
        root.addWidget(self.search)
        self.results = label("", "mono")
        root.addWidget(self.results)
        self.body = QWidget()
        self.items = QVBoxLayout(self.body)
        self.items.setContentsMargins(0, 0, 0, 0)
        self.items.setSpacing(0)
        self.area = scroll(self.body)
        root.addWidget(self.area, 1)
        pagination = QHBoxLayout()
        pagination.addStretch(1)
        self.prev = button("PREVIOUS PAGE", lambda: self.turn(-1))
        self.prev.setObjectName("utility")
        self.next = button("NEXT PAGE", lambda: self.turn(1))
        self.next.setObjectName("utility")
        pagination.addWidget(self.prev)
        pagination.addWidget(self.next)
        root.addLayout(pagination)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(160)
        self.debounce.timeout.connect(self.reload)
        self.search.textChanged.connect(self.invalidate)

    def invalidate(self):
        self.offset = 0
        self.debounce.start()

    def configure(self, title, mode="all", *, select=None):
        self.title.setText(str(title))
        self.mode = mode
        self.offset = 0
        self.debounce.stop()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reload(select=select)

    def reload(self, *, select=None):
        if select is not None:
            self.open_story(select)
            return
        match = {"text": self.search.text(), "weights": self.preferences().weights}
        try:
            if self.mode == "first":
                rows = list(build_edition(self.store, match["weights"]).brief)
                self.description.setText("Editors' spotlight: significant source filings outside the lead and secondary packages.")
                needle = match["text"].casefold()
                rows = [story for story in rows if needle in (story.title + " " + story.summary).casefold()]
            else:
                if isinstance(self.mode, Track):
                    match["track"] = self.mode
                if self.mode == "saved":
                    match["saved"] = True
                    self.description.setText("Your source-filed reading list. Notes and reading state remain local.")
                elif self.mode == "urgent":
                    match["urgent"] = True
                    match["since"] = stamp(civil_start(local_day(now_utc()) - timedelta(days=29)))
                    self.description.setText("Government-designated exploited vulnerabilities and material updates from the last 30 days.")
                elif self.mode == "wire":
                    match["newest"] = True
                    self.description.setText("Every collected publisher filing, newest first.")
                else:
                    self.description.setText("Collected publisher filings, ordered for reading rather than workflow processing.")
                rows = self.store.list_findings(**match, limit=self.page_size + 1, offset=self.offset)
        except sqlite3.Error:
            self.status("This editorial index could not read local storage. Retry or inspect Source Health.")
            return
        self.rows = rows[:self.page_size]
        self.next.setEnabled(len(rows) > self.page_size)
        self.prev.setEnabled(self.offset > 0)
        self.clear()
        for row in self.rows:
            story = row if isinstance(row, CziStory) else story_from_row(row)
            self.items.addWidget(StoryIndexItem(story, self.open_story, compact=self.mode == "urgent"))
        if not self.rows:
            empty = label("No matching source filings in this edition.", "section", wrap=True)
            self.items.addWidget(empty)
            self.items.addWidget(label("Try another search, refresh approved sources when online, or return to the Front Page.",
                                       "muted", wrap=True))
        self.results.setText(f"{self.offset + 1}–{self.offset + len(self.rows)} DISPATCHES"
                             if self.rows else "NO MATCHING DISPATCHES")
        self.items.addStretch(1)

    def clear(self):
        while self.items.count():
            item = self.items.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()
            elif item.layout():
                self.clear_layout(item.layout())

    def clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
            elif item.layout():
                self.clear_layout(item.layout())

    def turn(self, delta):
        self.offset = max(0, self.offset + delta * self.page_size)
        self.reload()
        self.area.verticalScrollBar().setValue(0)


class SearchOverlay(QDialog):
    def __init__(self, store, open_story, parent=None):
        super().__init__(parent)
        self.store = store
        self.open_story = open_story
        self.rows = []
        self.setModal(True)
        self.setWindowTitle("Search CZI")
        self.resize(720, 570)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.addWidget(label("SEARCH THE INTELLIGENCE EDITION", "eyebrow"))
        layout.addWidget(label("Find a source filing", "title"))
        self.search = QLineEdit()
        self.search.setAccessibleName("Instant headline search")
        self.search.setPlaceholderText("Headline, CVE, arXiv ID, publisher or repository")
        self.search.setMaxLength(160)
        layout.addWidget(self.search)
        self.hint = label("ENTER OPENS THE SELECTED FILING  /  ESC CLOSES", "mono")
        layout.addWidget(self.hint)
        self.list = QListWidget()
        self.list.setAccessibleName("Headline search results")
        self.list.setWordWrap(True)
        self.list.setUniformItemSizes(False)
        layout.addWidget(self.list, 1)
        close = button("CLOSE SEARCH", self.reject)
        close.setObjectName("utility")
        layout.addWidget(close)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(120)
        self.debounce.timeout.connect(self.reload)
        self.search.textChanged.connect(lambda: self.debounce.start())
        self.search.returnPressed.connect(self.open_current)
        self.list.itemActivated.connect(self.open_item)
        self.list.itemDoubleClicked.connect(self.open_item)

    def showEvent(self, event):
        super().showEvent(event)
        self.search.setFocus()
        self.search.selectAll()
        self.reload()

    def reload(self):
        try:
            self.rows = self.store.list_findings(text=self.search.text(), limit=40, qualifying=False)
        except sqlite3.Error:
            self.rows = []
            self.hint.setText("LOCAL SEARCH IS UNAVAILABLE · CHECK SOURCE HEALTH")
            return
        self.list.clear()
        for row in self.rows:
            obs = row["observation"]
            item = QListWidgetItem(f"{obs['title']}\n{obs['publisher']} · {relative_time(row['relevance_at'])}")
            item.setData(Qt.ItemDataRole.UserRole, row["event_id"])
            item.setToolTip(obs["title"].replace("<", "‹").replace(">", "›"))
            self.list.addItem(item)
        self.hint.setText(f"{len(self.rows)} SOURCE FILINGS  /  ENTER OPENS  /  ESC CLOSES")
        if self.rows:
            self.list.setCurrentRow(0)

    def open_current(self):
        if self.debounce.isActive():
            self.debounce.stop()
            self.reload()
        self.open_item(self.list.currentItem())

    def open_item(self, item):
        if item is None:
            return
        event_id = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        self.open_story(event_id)

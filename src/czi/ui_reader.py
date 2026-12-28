"""Full-page, source-attributed native story reader."""
import json
import sqlite3

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QProgressBar, QScrollArea, QVBoxLayout, QWidget,
)

from .newsroom import CziStory, story_from_row
from .security import browser_link, citation
from .timekeeping import display, now_utc, stamp
from .ui_covers import EditorialCover
from .ui_findings import wrapped
from .ui_theme import label


def reader_button(text, callback, role="utility"):
    from .ui_findings import button
    widget = button(text, callback)
    widget.setObjectName(role)
    return widget


def visible_url(value: str) -> str:
    return value.replace("/", "/\u200b").replace("?", "?\u200b").replace("&", "&\u200b")


class StoryReader(QWidget):
    def __init__(self, store, status, back, open_story, on_change=None):
        super().__init__()
        self.store = store
        self.status = status
        self.back_callback = back
        self.open_story = open_story
        self.on_change = on_change
        self.row = None
        self.story = None
        self.theme = "dark"
        self.next_stories = []
        self.loaded = self.refused = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Reading progress")
        root.addWidget(self.progress)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.area, 1)
        outer = QWidget()
        self.area.setWidget(outer)
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(22, 18, 22, 36)
        article = QWidget()
        self.article = article
        article.setMaximumWidth(900)
        article.setMinimumWidth(0)
        self.article_layout = QVBoxLayout(article)
        self.article_layout.setContentsMargins(0, 0, 0, 0)
        self.article_layout.setSpacing(13)
        outer_layout.addWidget(article, 0, Qt.AlignmentFlag.AlignHCenter)

        self.back = reader_button("BACK TO EDITION", back)
        self.article_layout.addWidget(self.back)
        self.kicker = label("", "eyebrow", wrap=True)
        self.article_layout.addWidget(self.kicker)
        self.heading = label("No story selected", "readerTitle", wrap=True)
        self.heading.setAccessibleName("Story headline")
        self.article_layout.addWidget(self.heading)
        self.summary = label("", "deck", wrap=True)
        self.article_layout.addWidget(self.summary)
        self.byline = label("", "mono", wrap=True)
        self.article_layout.addWidget(self.byline)
        self.cover = None
        self.cover_slot = QVBoxLayout()
        self.article_layout.addLayout(self.cover_slot)

        self.takeaway_band = QFrame()
        self.takeaway_band.setObjectName("briefBand")
        takeaways = QVBoxLayout(self.takeaway_band)
        takeaways.setContentsMargins(18, 14, 18, 16)
        takeaways.addWidget(label("THE BRIEF / SOURCE-BOUND TAKEAWAYS", "gold"))
        self.takeaways = label("", "muted", wrap=True)
        takeaways.addWidget(self.takeaways)
        self.article_layout.addWidget(self.takeaway_band)

        self.article_layout.addWidget(label("Source synopsis", "section"))
        self.body = label("", "deck", wrap=True)
        self.body.setAccessibleName("Publisher source synopsis")
        self.article_layout.addWidget(self.body)
        self.body_note = label("CZI preserves the collected source synopsis; it has not fetched or republished the full article.",
                               "caption", wrap=True)
        self.article_layout.addWidget(self.body_note)

        self.article_layout.addWidget(label("Technical context & defensive actions", "section"))
        self.technical = label("", "muted", wrap=True)
        self.article_layout.addWidget(self.technical)

        self.article_layout.addWidget(label("Source filing", "section"))
        self.attribution = label("", "muted", wrap=True)
        self.article_layout.addWidget(self.attribution)
        self.source_url = label("", "mono", wrap=True)
        self.article_layout.addWidget(self.source_url)
        actions = QHBoxLayout()
        self.open = reader_button("OPEN ORIGINAL SOURCE", self.open_url)
        self.copy = reader_button("COPY CITATION", self.copy_url)
        actions.addWidget(self.open)
        actions.addWidget(self.copy)
        actions.addStretch(1)
        self.article_layout.addLayout(actions)

        self.article_layout.addWidget(label("Evidence & revision history", "section"))
        self.history = label("", "muted", wrap=True)
        self.article_layout.addWidget(self.history)

        self.article_layout.addWidget(label("Reading list & private notes", "section"))
        self.saved = QCheckBox("Save to my reading list")
        self.saved.setAccessibleName("Saved reading list")
        self.article_layout.addWidget(self.saved)
        review_row = QHBoxLayout()
        review_row.addWidget(label("Reading state", "caption"))
        self.review = QComboBox()
        self.review.setAccessibleName("Reading state")
        self.review.addItems(("Unread", "Read", "Reviewed"))
        review_row.addWidget(self.review, 1)
        self.article_layout.addLayout(review_row)
        self.tags = reader_line("Tags, comma separated", "Story tags")
        self.article_layout.addWidget(self.tags)
        self.note = QPlainTextEdit()
        self.note.setAccessibleName("Private reading notes")
        self.note.setPlaceholderText("Private reading notes · stored locally")
        self.note.setMaximumHeight(150)
        self.article_layout.addWidget(self.note)
        self.save = reader_button("SAVE READING NOTES", self.flush, "primary")
        self.article_layout.addWidget(self.save)

        self.continue_heading = label("Continue reading this edition", "section")
        self.article_layout.addWidget(self.continue_heading)
        self.continue_layout = QVBoxLayout()
        self.article_layout.addLayout(self.continue_layout)
        self.article_layout.addStretch(1)
        self.area.verticalScrollBar().valueChanged.connect(self.reading_progress)
        self.load(None)

    def reading_progress(self, value=0):
        del value
        bar = self.area.verticalScrollBar()
        maximum = bar.maximum()
        self.progress.setValue(int(bar.value() / maximum * 1000) if maximum else 1000)

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self.body.ensurePolished()
        zero_width = self.body.fontMetrics().horizontalAdvance("0")
        self.article.setMaximumWidth(max(320, zero_width * 65))
        if self.cover:
            self.cover.set_theme(theme)

    def clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()
            elif item.layout():
                self.clear_layout(item.layout())

    def set_next(self, stories: list[CziStory]) -> None:
        self.next_stories = stories
        self.clear_layout(self.continue_layout)
        for story in stories[:4]:
            kicker = label(story.beat.upper(), "critical" if story.urgent else "eyebrow")
            self.continue_layout.addWidget(kicker)
            link = reader_button(wrapped(story.title, 54), lambda _=False, id_=story.id: self.open_story(id_), "headline")
            self.continue_layout.addWidget(link)
            self.continue_layout.addWidget(label(f"{story.source} · {display(story.relevance_at)}", "caption", wrap=True))
        self.continue_heading.setVisible(bool(stories))

    def load(self, id_):
        row = self.store.detail(id_) if id_ is not None else None
        if id_ is not None and row is None:
            raise ValueError("Source filing not found")
        self.row = row
        self.story = story_from_row(self.row) if self.row else None
        self.clear_layout(self.cover_slot)
        self.cover = None
        enabled = bool(self.row)
        for widget in (self.copy, self.open, self.saved, self.review, self.tags, self.note, self.save):
            widget.setEnabled(enabled)
        if not self.row:
            self.kicker.clear()
            self.heading.setText("No story selected")
            self.summary.setText("Return to the front page to choose a source-filed story.")
            self.byline.clear()
            self.takeaways.clear()
            self.body.clear()
            self.technical.clear()
            self.attribution.clear()
            self.source_url.clear()
            self.history.clear()
            self.note.clear()
            self.tags.clear()
            self.saved.setChecked(False)
            self.review.setCurrentIndex(0)
            self.set_next([])
            return
        story = self.story
        self.kicker.setText(("BREAKING // " if story.urgent else "") + story.beat.upper()
                            + (f" // {story.subtrack}" if story.subtrack else ""))
        self.kicker.setObjectName("critical" if story.urgent else "eyebrow")
        self.kicker.style().unpolish(self.kicker)
        self.kicker.style().polish(self.kicker)
        self.heading.setText(story.title)
        self.summary.setText(story.summary)
        self.byline.setText(f"FILED BY {story.source.upper()}  /  {display(story.relevance_at)}  /  "
                            f"{story.read_minutes} MIN READ  /  {story.evidence}")
        self.cover = EditorialCover(story, self.theme)
        self.cover.setMinimumHeight(280)
        self.cover_slot.addWidget(self.cover)
        defensive = story.defensive_actions[0] if story.defensive_actions else story.rationale
        self.takeaways.setText(f"01  EVIDENCE — {story.confidence}\n\n"
                               f"02  DATELINE — {story.relevance_basis}; {display(story.relevance_at)}.\n\n"
                               f"03  RESPONSE — {defensive}")
        self.body.setText(story.body)
        metadata = [f"{name}: {value or 'Unknown'}" for name, value in story.metadata.items()]
        metadata.extend(f"Defensive action: {action}" for action in story.defensive_actions)
        metadata.extend((f"Exploitation status: {story.exploitation_status}",
                         f"Severity supplied by source: {story.severity}",
                         "Mechanism, prerequisites and trust boundaries remain unspecified unless the source supplies them."))
        self.technical.setText("\n\n".join(metadata))
        self.attribution.setText(f"{story.source}  /  {story.finding_type}  /  First collected {display(story.first_seen_at)}"
                                 f"  /  Last observed {display(story.last_seen_at)}")
        self.source_url.setText(visible_url(story.url))
        self.open.setEnabled(bool(browser_link(story.url)))
        self.open.setToolTip("Only recognized publisher origins can be handed to the system browser.")
        evidence_lines = []
        for rel in self.row.get("citations", []):
            evidence_lines.append(f"{rel.get('publisher', 'Source')} · {visible_url(rel.get('original_url', ''))}")
            for claim in rel.get("claims", []):
                evidence_lines.append(f"{claim.get('evidence')} · {claim.get('qualifier')} · "
                                      f"{claim.get('statement')}\n{visible_url(claim.get('url', ''))}")
        for revision in self.row.get("revisions", []):
            previous = json.loads(revision["previous_payload"]) if revision["previous_payload"] else {}
            current = json.loads(revision["payload"])
            keys = ("title", "summary", "metadata", "defensive_actions", "source_version", "confidence")
            changed = ", ".join(name.replace("_", " ") for name in keys if previous.get(name) != current.get(name))
            evidence_lines.append(f"{display(revision['created_at'])} · {revision['reason']} · "
                                  f"{changed or 'source fields'}")
        self.history.setText("\n\n".join(evidence_lines) or "No additional citations or revisions were collected.")
        self.saved.setChecked(bool(self.row["saved"]))
        self.review.setCurrentText(self.row["review"])
        self.tags.setText(", ".join(self.row.get("tags", [])))
        self.note.setPlainText(self.row.get("note", ""))
        self.loaded, self.refused = self.edits(), None
        self.area.verticalScrollBar().setValue(0)
        self.reading_progress()

    def edits(self):
        return self.saved.isChecked(), self.review.currentText(), self.tags.text(), self.note.toPlainText()

    def leave(self) -> bool:
        """Save edits before the page changes. A failed save holds the page once, so nothing is dropped silently."""
        edits = self.edits()
        if self.row is None or edits == self.loaded or edits == self.refused:
            return True
        error = self.flush()
        if error is None:
            return True
        self.refused = edits
        self.status(f"This story stays open because its notes were not saved · {error} · Leave again to discard them")
        return False

    def flush(self):
        """Store the reading state. Returns the error if it could not be stored."""
        if self.row is None:
            return None
        try:
            self.store.set_state(self.row["event_id"], stamp(now_utc()), saved=self.saved.isChecked(),
                                 review=self.review.currentText(), note=self.note.toPlainText(),
                                 tags=self.tags.text().split(","))
        except (ValueError, sqlite3.Error) as err:
            self.status(f"Reading state not saved · {err}")
            return err
        self.loaded = self.edits()
        self.row["saved"] = int(self.saved.isChecked())
        self.row["review"] = self.review.currentText()
        self.status("Reading list and notes saved locally")
        if self.on_change:
            self.on_change()
        return None

    def copy_url(self):
        url = citation(self.story.url) if self.story else ""
        if url:
            QApplication.clipboard().setText(url)
            self.status("Source citation copied")

    def open_url(self):
        url = browser_link(self.story.url) if self.story else ""
        if not url:
            return
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setWindowTitle("Open original source")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText("Hand this URL to the system browser?\n\n" + url)
        dialog.setStandardButtons(QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel)
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if dialog.exec() == QMessageBox.StandardButton.Open and not QDesktopServices.openUrl(QUrl(url)):
            self.status("The system browser did not accept this URL")


def reader_line(placeholder: str, accessible: str):
    from PySide6.QtWidgets import QLineEdit
    field = QLineEdit()
    field.setPlaceholderText(placeholder)
    field.setAccessibleName(accessible)
    field.setMaxLength(1500)
    return field

"""Native offline publication layout. Only application-generated story IDs are links."""
from html import escape

from PySide6.QtWidgets import QFrame, QHBoxLayout, QTextBrowser, QVBoxLayout, QWidget

from .news import news_page
from .timekeeping import local_day
from .ui_findings import button
from .ui_theme import ACCENT, PALETTE, label


def teaser(story, *, lead=False, summary=True):
    size = 30 if lead else 18
    text = story.summary.strip()
    if len(text) > 240:
        text = text[:240].rsplit(" ", 1)[0] + "…"
    dek = f"<p>{escape(text)}</p>" if summary and text else ""
    return (f'<p class="desk">{escape(story.section).upper()}</p>'
            f'<p><a style="font-size:{size}pt" href="story:{story.event_id}">{escape(story.headline)}</a></p>'
            f'{dek}<p class="byline">{escape(story.publisher)} · {escape(story.dateline)}</p>')


class NewsFront(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.section = None
        self.cursors = [None]
        self.next_cursor = None
        self.now = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 12, 32, 16)
        self.title = label("The Daily Edition", "masthead", wrap=True)
        self.date = label("", "caption", wrap=True)
        layout.addWidget(self.title)
        layout.addWidget(self.date)
        self.paper = QTextBrowser()
        self.paper.setAccessibleName("News headlines")
        self.paper.setFrameShape(QFrame.Shape.NoFrame)
        self.paper.setOpenLinks(False)
        self.paper.setOpenExternalLinks(False)
        self.paper.anchorClicked.connect(self.open_story)
        layout.addWidget(self.paper, 1)
        pager = QHBoxLayout()
        self.previous = button("Newer headlines", lambda: self.turn(False))
        self.more = button("Earlier headlines", lambda: self.turn(True))
        pager.addWidget(self.previous)
        pager.addStretch()
        pager.addWidget(self.more)
        layout.addLayout(pager)

    def open_story(self, url):
        value = url.path()
        if url.scheme() == "story" and value.isascii() and value.isdecimal():
            self.host.open_item(int(value))

    def turn(self, forward):
        if forward and self.next_cursor:
            self.cursors.append(self.next_cursor)
        elif not forward and len(self.cursors) > 1:
            self.cursors.pop()
        else:
            return
        self.load(self.now, self.section, reset=False)

    def load(self, now, section=None, *, reset=True):
        if reset:
            self.cursors = [None]
        self.now, self.section = now, section
        page = news_page(self.host.store, now, section=section, before=self.cursors[-1])
        self.next_cursor = page.next_cursor
        self.title.setText(str(section) if section else "The Daily Edition")
        self.previous.setVisible(len(self.cursors) > 1)
        self.more.setVisible(self.next_cursor is not None)
        if not page.day:
            self.date.setText("")
            self.paper.setPlainText("No qualifying headlines in this section." if section else
                                   "Your front page is empty. Refresh sources to collect your first headlines.")
            return
        date_label = page.day.strftime("%A, %B %d, %Y")
        caption = "Latest cached coverage" if page.day < local_day(now) else "Today's coverage"
        self.date.setText(f"{caption}   /   {date_label}   /   Central time")
        accent = ACCENT.get(self.host.prefs.accent, ACCENT["violet"])
        self.paper.document().setDefaultStyleSheet(f"""
            p {{ margin: 4px 0 9px; }}
            a {{ color: {PALETTE['text']}; text-decoration: none; font-family: serif; }}
            .desk {{ color: {accent}; font-weight: bold; font-size: 9pt; }}
            .byline {{ color: {PALETTE['muted']}; font-size: 9pt; margin-bottom: 16px; }}
            h2 {{ font-family: serif; font-size: 17pt; }}
        """)
        wire = list(page.wire)
        parts = []
        if page.lead and wire:
            side = "".join(teaser(s, summary=False) for s in wire[:2])
            parts.append('<table width="100%" cellspacing="10"><tr><td width="60%" valign="top">'
                         + teaser(page.lead, lead=True) + '</td><td width="40%" valign="top">'
                         + '<h2>Latest headlines</h2>' + side + '</td></tr></table>')
            wire = wire[2:]
        elif page.lead:
            parts.append(teaser(page.lead, lead=True))
        if wire:
            parts.append("<hr><h2>More headlines</h2>")
            parts.extend(teaser(s) for s in wire)
        self.paper.setHtml("".join(parts))
        self.paper.verticalScrollBar().setValue(0)

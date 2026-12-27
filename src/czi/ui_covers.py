"""Deterministic, network-free editorial artwork for native story packages."""
from PySide6.QtCore import QRectF, Qt, QSize
from PySide6.QtGui import QColor, QFont, QPaintEvent, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from .newsroom import CziStory
from .ui_theme import tokens


class EditorialCover(QWidget):
    def __init__(self, story: CziStory, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.story = story
        self.theme = theme
        self.setObjectName("editorialCover")
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAccessibleName(f"Editorial cover for {story.title}")

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(640, 360)

    def paintEvent(self, event: QPaintEvent) -> None:
        del event
        p = tokens(self.theme)
        cover = self.story.cover
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        painter.fillRect(rect, QColor(p["--czi-bg-surface"]))
        accent = QColor(p[f"--czi-{ 'signal-blue' if cover.accent == 'blue' else cover.accent }"])
        painter.fillRect(QRectF(rect.left(), rect.top(), rect.width(), 3), accent)

        faint = QColor(p["--czi-ink-primary"])
        faint.setAlpha(18)
        painter.setPen(QPen(faint, 1))
        step = max(24, int(rect.width() / 14))
        if cover.pattern == 0:
            for x in range(-int(rect.height()), int(rect.width()), step):
                painter.drawLine(int(x), int(rect.height()), int(x + rect.height()), 0)
        elif cover.pattern == 1:
            for x in range(0, int(rect.width()), step):
                painter.drawLine(x, 0, x, int(rect.height()))
            for y in range(0, int(rect.height()), step):
                painter.drawLine(0, y, int(rect.width()), y)
        elif cover.pattern == 2:
            radius = step * 2
            for index in range(5):
                painter.drawEllipse(QRectF(rect.width() - radius * (index + 1) / 2,
                                           rect.height() / 2 - radius * (index + 1) / 2,
                                           radius * (index + 1), radius * (index + 1)))
        else:
            for y in range(step, int(rect.height()), step):
                painter.drawLine(0, y, int(rect.width()), y)
            painter.setPen(QPen(accent, 1))
            painter.drawLine(int(rect.width() * 0.62), 0, int(rect.width() * 0.62), int(rect.height()))

        margin = max(18, rect.width() * 0.045)
        painter.setPen(QColor(p["--czi-ink-secondary"]))
        meta = QFont("JetBrains Mono", max(7, int(rect.width() / 90)))
        meta.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.1)
        painter.setFont(meta)
        painter.drawText(QRectF(margin, margin * 0.65, rect.width() - margin * 2, 24),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         "CZI  /  CYBERZRO INTELLIGENCE")
        painter.setPen(accent)
        painter.drawText(QRectF(margin, margin * 0.65, rect.width() - margin * 2, 24),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         self.story.beat.upper())

        display = QFont("Georgia", max(34, int(min(rect.width(), rect.height()) * 0.30)), QFont.Weight.Bold)
        painter.setFont(display)
        giant = QColor(p["--czi-ink-primary"])
        giant.setAlpha(220 if self.theme == "dark" else 205)
        painter.setPen(giant)
        painter.drawText(QRectF(margin, rect.height() * 0.19, rect.width() - margin * 2,
                                rect.height() * 0.56),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, cover.monogram)

        painter.setPen(QColor(p["--czi-ink-secondary"]))
        painter.setFont(meta)
        painter.drawText(QRectF(margin, rect.height() - margin * 1.3, rect.width() - margin * 2, 22),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         f"SOURCE FILING  /  {cover.watermark}")
        painter.setPen(accent)
        painter.drawText(QRectF(margin, rect.height() - margin * 1.3, rect.width() - margin * 2, 22),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         cover.serial)
        painter.end()

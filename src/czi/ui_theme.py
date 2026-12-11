from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel

PALETTE = {
    "bg": "#171824", "nav": "#13141f", "panel": "#222433", "raised": "#292b40", "line": "#393c53",
    "text": "#e3e6fa", "muted": "#aeb5cf", "critical": "#ff9eb1", "warning": "#ffd097",
    "success": "#b1ecc1",
}
ACCENT = {"violet": "#c9adf8", "blue": "#a4caff", "green": "#a1e1ce"}


def label(text="", role="", *, wrap=False) -> QLabel:
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setText(text)
    widget.setWordWrap(wrap)
    widget.setObjectName(role)
    return widget


def icon(accent: str = "violet") -> QIcon:
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(PALETTE["raised"]))
    painter.drawRoundedRect(3, 3, 90, 90, 20, 20)
    painter.setPen(QColor(ACCENT.get(accent, ACCENT["violet"])))
    font = QFont("sans-serif", 29, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "CZI")
    painter.end()
    return QIcon(pixmap)


def style(accent: str, density: str) -> None:
    p = PALETTE
    a = ACCENT.get(accent, ACCENT["violet"])
    gap = 5 if density == "compact" else 8
    QApplication.instance().setStyleSheet(f"""
        QWidget {{ background: {p['bg']}; color: {p['text']}; font-size: 13px; }}
        QLabel {{ background: transparent; }}
        QFrame#rail {{ background: {p['nav']}; border-right: 1px solid {p['line']}; }}
        QFrame#header {{ background: {p['nav']}; border-bottom: 1px solid {p['line']}; }}
        QFrame#panel, QGroupBox {{ background: {p['panel']}; border: 1px solid {p['line']};
            border-radius: 10px; }}
        QGroupBox {{ margin-top: 12px; padding: 10px; }}
        QGroupBox::title {{ left: 10px; color: {a}; padding: 1px 4px; font-weight: 650; }}
        QLabel#brand {{ font-weight: 750; font-size: 23px; color: {a}; }}
        QLabel#eyebrow {{ color: {a}; font-weight: 700; font-size: 11px; }}
        QLabel#masthead {{ font-family: serif; font-size: 38px; font-weight: 600; }}
        QLabel#storyTitle {{ font-family: serif; font-size: 30px; }}
        QLabel#storyBody {{ font-size: 16px; }}
        QLabel#title {{ font-weight: 750; font-size: 25px; }}
        QLabel#section {{ font-weight: 700; font-size: 16px; }}
        QLabel#metric {{ font-weight: 750; font-size: 23px; color: {a}; }}
        QLabel#muted, QLabel#caption {{ color: {p['muted']}; }}
        QLabel#caption {{ font-size: 11px; }}
        QLabel#critical {{ color: {p['critical']}; font-weight: 750; }}
        QLabel#mono, QPlainTextEdit#report {{ font-family: monospace; }}
        QPushButton {{ text-align: left; padding: {gap}px 10px; background: {p['raised']};
            border: 1px solid {p['line']}; border-radius: 7px; }}
        QPushButton#primary {{ color: #201c2a; background: {a}; font-weight: bold; }}
        QPushButton::disabled {{ color: {p['muted']}; background: {p['panel']}; }}
        QPushButton:hover:!disabled {{ border-color: {a}; }}
        QPushButton:focus, QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus, QTableView:focus,
        QListWidget:focus {{ border: 1px solid {a}; }}
        QListWidget, QTableView, QLineEdit, QComboBox, QPlainTextEdit, QSpinBox {{
            background: {p['panel']}; border: 1px solid {p['line']}; border-radius: 6px; }}
        QLineEdit, QComboBox, QSpinBox {{ min-height: 25px; padding: {gap}px; }}
        QListWidget#nav {{ border: none; background: {p['nav']}; }}
        QListWidget::item {{ padding: {gap}px 8px; }}
        QListWidget::item:selected, QTableView::item:selected {{
            background: {p['raised']}; color: {a}; }}
        QHeaderView::section {{ color: {p['muted']}; background: {p['panel']}; padding: 5px;
            border: 0px; border-bottom: 1px solid {p['line']}; }}
        QScrollArea {{ border: none; }}
        QSplitter::handle {{ background: {p['line']}; }}
        QToolButton {{ color: {a}; padding: 4px; }}
        QStatusBar {{ color: {p['muted']}; }}
    """)

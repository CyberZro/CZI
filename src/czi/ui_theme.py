"""CyberZro Sovereign Edition tokens and native Qt typography."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QLabel


DARK_TOKENS = {
    "--czi-bg-canvas": "#08090C",
    "--czi-bg-surface": "#0F1218",
    "--czi-bg-hover": "#161B24",
    "--czi-rule": "rgba(255, 255, 255, 0.10)",
    "--czi-rule-strong": "rgba(255, 255, 255, 0.22)",
    "--czi-ink-primary": "#F2F0EA",
    "--czi-ink-secondary": "#A1A7B3",
    "--czi-ink-muted": "#646C7A",
    "--czi-crimson": "#E62E4D",
    "--czi-signal-blue": "#2F81F7",
    "--czi-gold": "#D9A94B",
    "--czi-font-display": "Newsreader, Fraunces, Georgia, serif",
    "--czi-font-body": "Source Sans 3, Noto Sans, sans-serif",
    "--czi-font-mono": "JetBrains Mono, IBM Plex Mono, monospace",
}

LIGHT_TOKENS = {
    "--czi-bg-canvas": "#F7F5F0",
    "--czi-bg-surface": "#FFFFFF",
    "--czi-bg-hover": "#ECE9E2",
    "--czi-rule": "rgba(17, 19, 24, 0.14)",
    "--czi-rule-strong": "rgba(17, 19, 24, 0.28)",
    "--czi-ink-primary": "#111318",
    "--czi-ink-secondary": "#444B56",
    "--czi-ink-muted": "#646C7A",
    "--czi-crimson": "#B31232",
    "--czi-signal-blue": "#0759C7",
    "--czi-gold": "#76500B",
    "--czi-font-display": "Newsreader, Fraunces, Georgia, serif",
    "--czi-font-body": "Source Sans 3, Noto Sans, sans-serif",
    "--czi-font-mono": "JetBrains Mono, IBM Plex Mono, monospace",
}

CZI_TOKENS = {"dark": DARK_TOKENS, "light": LIGHT_TOKENS}


def tokens(theme: str = "dark") -> dict[str, str]:
    return CZI_TOKENS.get(theme, DARK_TOKENS)


def label(text="", role="", *, wrap=False) -> QLabel:
    widget = QLabel()
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setText(text)
    widget.setWordWrap(wrap)
    widget.setObjectName(role)
    widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return widget


def icon(theme: str = "dark") -> QIcon:
    palette = tokens(theme)
    pixmap = QPixmap(96, 96)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.fillRect(4, 4, 88, 88, QColor(palette["--czi-bg-surface"]))
    painter.fillRect(4, 4, 88, 4, QColor(palette["--czi-crimson"]))
    painter.setPen(QColor(palette["--czi-ink-primary"]))
    font = QFont("Georgia", 27, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "CZ")
    painter.setPen(QColor(palette["--czi-gold"]))
    painter.fillRect(14, 78, 68, 2, QColor(palette["--czi-gold"]))
    painter.end()
    return QIcon(pixmap)


def style(theme: str = "dark", density: str = "comfortable") -> None:
    p = tokens(theme)
    gap = 5 if density == "compact" else 8
    app = QApplication.instance()
    app.setFont(QFont("Source Sans 3", 10))
    app.setStyleSheet(f"""
        QWidget {{ background: {p['--czi-bg-canvas']}; color: {p['--czi-ink-primary']};
            font-family: 'Source Sans 3', 'Noto Sans', sans-serif; font-size: 14px; }}
        QLabel {{ background: transparent; }}
        QFrame#masthead {{ background: {p['--czi-bg-canvas']};
            border-bottom: 3px double {p['--czi-rule-strong']}; }}
        QFrame#editionBar, QFrame#ticker {{ background: {p['--czi-bg-surface']};
            border-bottom: 1px solid {p['--czi-rule']}; }}
        QFrame#beatBar {{ background: {p['--czi-bg-canvas']};
            border-bottom: 1px solid {p['--czi-rule-strong']}; }}
        QFrame#briefBand {{ background: {p['--czi-bg-surface']};
            border-top: 1px solid {p['--czi-rule-strong']};
            border-bottom: 1px solid {p['--czi-rule-strong']}; }}
        QFrame#storyRule, QFrame#columnRule {{ background: transparent; border: none;
            border-top: 1px solid {p['--czi-rule']}; }}
        QFrame#columnRule {{ border-top: none; border-left: 1px solid {p['--czi-rule']}; }}
        QLabel#wordmark {{ font-family: Georgia, serif; font-weight: 700; font-size: 32px; }}
        QLabel#mastheadSub {{ font-family: 'JetBrains Mono', monospace; font-size: 10px;
            color: {p['--czi-ink-secondary']}; }}
        QLabel#eyebrow {{ color: {p['--czi-signal-blue']}; font-family: 'JetBrains Mono', monospace;
            font-weight: 700; font-size: 11px; }}
        QLabel#critical {{ color: {p['--czi-crimson']}; font-family: 'JetBrains Mono', monospace;
            font-weight: 700; font-size: 11px; }}
        QLabel#gold {{ color: {p['--czi-gold']}; font-family: 'JetBrains Mono', monospace;
            font-weight: 700; font-size: 11px; }}
        QLabel#title, QLabel#heroTitle, QLabel#readerTitle {{ font-family: Georgia, serif;
            font-weight: 700; }}
        QLabel#title {{ font-size: 28px; }}
        QLabel#heroTitle {{ font-size: 35px; }}
        QLabel#readerTitle {{ font-size: 38px; }}
        QLabel#deck {{ color: {p['--czi-ink-secondary']}; font-size: 17px; }}
        QLabel#section {{ font-family: Georgia, serif; font-weight: 700; font-size: 23px; }}
        QLabel#briefNumber {{ font-family: Georgia, serif; font-weight: 700; font-size: 28px;
            color: {p['--czi-gold']}; }}
        QLabel#muted, QLabel#caption {{ color: {p['--czi-ink-secondary']}; }}
        QLabel#caption {{ font-size: 12px; }}
        QLabel#mono {{ font-family: 'JetBrains Mono', 'IBM Plex Mono', monospace;
            font-size: 11px; color: {p['--czi-ink-secondary']}; }}
        QPushButton {{ text-align: left; padding: {gap}px 2px; background: transparent;
            border: none; border-bottom: 1px solid transparent; color: {p['--czi-ink-primary']}; }}
        QPushButton:hover:!disabled {{ color: {p['--czi-signal-blue']};
            border-bottom: 1px solid {p['--czi-signal-blue']}; }}
        QPushButton:pressed:!disabled {{ color: {p['--czi-gold']}; }}
        QPushButton:focus {{ border: 1px solid {p['--czi-signal-blue']}; }}
        QPushButton:disabled {{ color: {p['--czi-ink-muted']}; }}
        QPushButton#utility {{ padding: 7px 9px; border: 1px solid {p['--czi-rule-strong']};
            font-family: 'JetBrains Mono', monospace; font-size: 10px; }}
        QPushButton#primary {{ padding: 8px 11px; color: {p['--czi-bg-canvas']};
            background: {p['--czi-ink-primary']}; font-weight: 700; }}
        QPushButton#primary:hover:!disabled {{ color: {p['--czi-bg-canvas']};
            background: {p['--czi-gold']}; border-bottom: none; }}
        QPushButton#headline {{ font-family: Georgia, serif; font-weight: 700; font-size: 19px; }}
        QPushButton#heroLink {{ font-family: Georgia, serif; font-weight: 700; font-size: 35px; }}
        QPushButton#wireLink {{ font-size: 13px; padding-top: 3px; padding-bottom: 3px; }}
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{ background: {p['--czi-bg-surface']};
            border: 1px solid {p['--czi-rule']}; border-radius: 0px; padding: {gap}px;
            selection-background-color: {p['--czi-signal-blue']}; }}
        QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QPlainTextEdit:focus,
        QListWidget:focus {{ border: 1px solid {p['--czi-signal-blue']}; }}
        QComboBox::drop-down {{ border: none; width: 24px; }}
        QCheckBox {{ spacing: 8px; padding: 5px 0px; }}
        QCheckBox:focus {{ border: 1px solid {p['--czi-signal-blue']}; }}
        QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {p['--czi-rule-strong']};
            background: {p['--czi-bg-surface']}; }}
        QCheckBox::indicator:checked {{ background: {p['--czi-signal-blue']};
            border-color: {p['--czi-signal-blue']}; }}
        QListWidget {{ background: {p['--czi-bg-surface']}; border: none; }}
        QListWidget::item {{ padding: 10px 6px; border-bottom: 1px solid {p['--czi-rule']}; }}
        QListWidget::item:selected {{ background: {p['--czi-bg-hover']};
            color: {p['--czi-ink-primary']}; }}
        QScrollArea {{ border: none; background: transparent; }}
        QScrollBar:vertical {{ background: transparent; width: 8px; }}
        QScrollBar::handle:vertical {{ background: {p['--czi-rule-strong']}; min-height: 30px; }}
        QScrollBar:horizontal {{ background: transparent; height: 8px; }}
        QScrollBar::handle:horizontal {{ background: {p['--czi-rule-strong']}; min-width: 30px; }}
        QProgressBar {{ border: none; background: {p['--czi-rule']}; max-height: 3px; }}
        QProgressBar::chunk {{ background: {p['--czi-crimson']}; }}
        QStatusBar {{ color: {p['--czi-ink-secondary']}; background: {p['--czi-bg-surface']};
            border-top: 1px solid {p['--czi-rule']}; }}
        QDialog {{ background: {p['--czi-bg-canvas']}; }}
        QMenu {{ background: {p['--czi-bg-surface']}; border: 1px solid {p['--czi-rule-strong']}; }}
        QMenu::item {{ padding: 8px 18px; }}
        QMenu::item:selected {{ background: {p['--czi-bg-hover']}; }}
        QToolTip {{ background: {p['--czi-bg-surface']}; color: {p['--czi-ink-primary']};
            border: 1px solid {p['--czi-rule-strong']}; padding: 5px; }}
    """)

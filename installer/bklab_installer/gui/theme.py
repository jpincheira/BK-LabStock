"""Apariencia coherente con BK-LabStock (color institucional azul #3368c6, tema 1.5.0), modo claro y oscuro."""
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

PRIMARY = "#3368c6"
LOGO = Path(__file__).with_name("logo.svg")

STATUS_COLORS = {
    "disponible": "#15803d", "requiere_instalacion": "#b45309", "requiere_actualizacion": "#b45309",
    "requiere_configuracion": "#a16207", "requiere_reinicio": "#7c3aed", "no_compatible": "#b91c1c",
    "opcional": "#475569", "ok": "#15803d", "falla": "#b91c1c", "aviso": "#a16207",
}

LIGHT = {"bg": "#f8fafc", "panel": "#ffffff", "text": "#0f172a", "muted": "#475569", "border": "#e2e8f0",
         "side": "#f1f5f9", "accent": PRIMARY}
DARK = {"bg": "#0b1220", "panel": "#111827", "text": "#e5e7eb", "muted": "#9ca3af", "border": "#1f2937",
        "side": "#0f172a", "accent": "#5b8ee6"}

_current = {"mode": "light"}


def logo_pixmap(size=48):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    r = QSvgRenderer(QByteArray(LOGO.read_bytes()))
    p = QPainter(pm)
    r.render(p)
    p.end()
    return pm


def app_icon():
    icon = QIcon()
    for s in (16, 32, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(s))
    return icon


def colors():
    return DARK if _current["mode"] == "dark" else LIGHT


def apply(app: QApplication, mode="light"):
    _current["mode"] = mode
    c = colors()
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(c["bg"]))
    pal.setColor(QPalette.Base, QColor(c["panel"]))
    pal.setColor(QPalette.AlternateBase, QColor(c["side"]))
    pal.setColor(QPalette.Text, QColor(c["text"]))
    pal.setColor(QPalette.WindowText, QColor(c["text"]))
    pal.setColor(QPalette.Button, QColor(c["panel"]))
    pal.setColor(QPalette.ButtonText, QColor(c["text"]))
    pal.setColor(QPalette.Highlight, QColor(c["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.ToolTipBase, QColor(c["panel"]))
    pal.setColor(QPalette.ToolTipText, QColor(c["text"]))
    pal.setColor(QPalette.Link, QColor(c["accent"]))
    pal.setColor(QPalette.LinkVisited, QColor(c["accent"]))
    app.setPalette(pal)
    app.setStyleSheet(f"""
        QWidget {{ font-size: 10.5pt; }}
        QMainWindow, QDialog {{ background: {c['bg']}; }}
        #Header {{ background: {c['accent']}; }}
        #Header QLabel {{ color: white; }}
        #Side {{ background: {c['side']}; border-right: 1px solid {c['border']}; }}
        #Side QPushButton {{ text-align: left; padding: 9px 14px; border: none; border-radius: 6px; background: transparent; color: {c['text']}; }}
        #Side QPushButton:checked {{ background: {c['accent']}; color: white; font-weight: 600; }}
        #Side QPushButton:hover:!checked {{ background: {c['border']}; }}
        #Card {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; }}
        QLabel#Title {{ font-size: 16pt; font-weight: 700; }}
        QLabel#Subtitle {{ color: {c['muted']}; }}
        QLabel#Muted {{ color: {c['muted']}; }}
        QPushButton {{ padding: 7px 14px; border-radius: 6px; border: 1px solid {c['border']}; background: {c['panel']}; color: {c['text']}; }}
        QPushButton:hover {{ border-color: {c['accent']}; }}
        QPushButton:disabled {{ color: {c['muted']}; }}
        QPushButton#Primary {{ background: {c['accent']}; color: white; border: none; font-weight: 600; }}
        QPushButton#Danger {{ background: #b91c1c; color: white; border: none; font-weight: 600; }}
        QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextBrowser, QTableWidget, QTreeWidget, QListWidget {{
            background: {c['panel']}; color: {c['text']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 4px; }}
        QProgressBar {{ border: 1px solid {c['border']}; border-radius: 6px; text-align: center; background: {c['panel']}; color: {c['text']}; height: 20px; }}
        QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}
        QHeaderView::section {{ background: {c['side']}; color: {c['text']}; border: none; padding: 6px; font-weight: 600; }}
        QGroupBox {{ border: 1px solid {c['border']}; border-radius: 8px; margin-top: 14px; padding: 10px; }}
        QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['muted']}; }}
    """)

"""Componentes comunes: panel de progreso real, diálogo de error (sección 24), tarjetas e indicadores."""
import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from . import theme


def card(*widgets, layout=None):
    frame = QFrame()
    frame.setObjectName("Card")
    lay = layout or QVBoxLayout()
    lay.setContentsMargins(16, 14, 16, 14)
    frame.setLayout(lay)
    for w in widgets:
        if isinstance(w, QWidget):
            lay.addWidget(w)
        else:
            lay.addLayout(w)
    return frame


def title(text, sub=None):
    box = QVBoxLayout()
    t = QLabel(text)
    t.setObjectName("Title")
    box.addWidget(t)
    if sub:
        s = QLabel(sub)
        s.setObjectName("Subtitle")
        s.setWordWrap(True)
        box.addWidget(s)
    return box


def badge(text, status):
    lbl = QLabel(text)
    color = theme.STATUS_COLORS.get(status, "#475569")
    lbl.setStyleSheet(f"background:{color}; color:white; border-radius:9px; padding:2px 9px; font-weight:600;")
    return lbl


def muted(text):
    lbl = QLabel(text)
    lbl.setObjectName("Muted")
    lbl.setWordWrap(True)
    return lbl


def info(parent, title_text, text):
    QMessageBox.information(parent, title_text, text)


def confirm(parent, title_text, text, danger=False):
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
    box.setWindowTitle(title_text)
    box.setText(text)
    yes = box.addButton("Continuar", QMessageBox.AcceptRole)
    box.addButton("Cancelar", QMessageBox.RejectRole)
    box.exec()
    return box.clickedButton() is yes


class ProgressPanel(QWidget):
    """Muestra los pasos reales del motor: la barra avanza solo cuando un paso termina."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        self.title = QLabel("")
        self.title.setObjectName("Title")
        self.current = QLabel("Preparando…")
        self.current.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.steps = QListWidget()
        self.steps.setMaximumHeight(260)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(QFont("Monospace", 9))
        self.log.setMaximumBlockCount(4000)
        lay.addWidget(self.title)
        lay.addWidget(self.current)
        lay.addWidget(self.bar)
        lay.addWidget(self.steps)
        lay.addWidget(QLabel("Registro técnico (en vivo):"))
        lay.addWidget(self.log, 1)
        self._items = {}

    def handle(self, ev):
        kind = ev.get("event")
        if kind == "start":
            self.title.setText(ev["title"])
            self.steps.clear()
            self._items = {}
            self.bar.setValue(0)
            for s in ev["steps"]:
                item = QListWidgetItem("○  " + s["label"])
                self.steps.addItem(item)
                self._items[s["key"]] = (item, s["label"])
        elif kind == "step":
            item, label = self._items.get(ev["key"], (None, ev["label"]))
            if item:
                item.setText("◐  " + label)
                f = item.font()
                f.setBold(True)
                item.setFont(f)
                self.steps.scrollToItem(item)
            self.current.setText(f"Paso {ev['index'] + 1} de {ev['total']}: {ev['label']}…")
            self.bar.setValue(ev.get("percent", 0))
        elif kind in ("step_done", "step_skipped"):
            item, label = self._items.get(ev["key"], (None, ""))
            if item:
                item.setText(("✔  " if kind == "step_done" else "–  ") + label +
                             (f" — {ev['detail']}" if ev.get("detail") else ""))
                f = item.font()
                f.setBold(False)
                item.setFont(f)
            self.bar.setValue(ev.get("percent", 0))
        elif kind == "log":
            self.log.appendPlainText(ev["line"])
        elif kind == "message":
            self.log.appendPlainText("» " + ev["text"])
            self.current.setText(ev["text"])
        elif kind == "error":
            e = ev["error"]
            self.current.setText(f"✖ {e['code']}: {e['message']}")
        elif kind == "finish":
            if ev.get("ok"):
                self.bar.setValue(100)
                self.current.setText("Operación completada.")


class ErrorDialog(QDialog):
    """Descripción, componente, causa, código, solución y registro técnico; acciones de recuperación."""

    RETRY, CANCEL, REPAIR, CONTINUE, ROLLBACK = range(5)

    def __init__(self, error, parent=None, *, can_repair=False, can_continue=False, can_rollback=False, log_text=""):
        super().__init__(parent)
        self.setWindowTitle(f"Error {error.get('code', '')}")
        self.choice = self.CANCEL
        lay = QVBoxLayout(self)
        head = QLabel(f"<b>{error.get('message', 'Error')}</b>")
        head.setWordWrap(True)
        lay.addWidget(head)
        for label, key in (("Componente afectado", "component"), ("Causa probable", "cause"),
                           ("Código de error", "code"), ("Solución recomendada", "solution")):
            if error.get(key):
                l = QLabel(f"<b>{label}:</b> {error[key]}")
                l.setWordWrap(True)
                l.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lay.addWidget(l)
        self.detail = QPlainTextEdit((error.get("detail") or "") + ("\n\n" + log_text if log_text else ""))
        self.detail.setReadOnly(True)
        self.detail.setMinimumHeight(160)
        lay.addWidget(QLabel("Registro técnico:"))
        lay.addWidget(self.detail)
        row = QHBoxLayout()
        export = QPushButton("Exportar registro…")
        export.clicked.connect(self._export)
        row.addWidget(export)
        row.addStretch()
        for text, value, show in (("Reintentar", self.RETRY, True), ("Reparar", self.REPAIR, can_repair),
                                  ("Continuar (seguro)", self.CONTINUE, can_continue and error.get("safe_to_continue")),
                                  ("Revertir cambios", self.ROLLBACK, can_rollback), ("Cancelar", self.CANCEL, True)):
            if show:
                b = QPushButton(text)
                if value == self.RETRY:
                    b.setObjectName("Primary")
                b.clicked.connect(lambda _=False, v=value: self._choose(v))
                row.addWidget(b)
        lay.addLayout(row)
        self.resize(720, 520)

    def _choose(self, v):
        self.choice = v
        self.accept()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar registro", str(Path.home() / "bk-labstock-error.txt"),
                                              "Texto (*.txt)")
        if path:
            Path(path).write_text(self.detail.toPlainText(), encoding="utf-8")


class SecretPrompt(QDialog):
    """Credenciales de superadministrador y confirmación escrita para operaciones destructivas."""

    def __init__(self, parent, title_text, explanation, phrase, need_credentials=True):
        super().__init__(parent)
        self.setWindowTitle(title_text)
        lay = QVBoxLayout(self)
        exp = QLabel(explanation)
        exp.setWordWrap(True)
        lay.addWidget(exp)
        self.user = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        if need_credentials:
            lay.addWidget(QLabel("Usuario superadministrador de BK-LabStock:"))
            lay.addWidget(self.user)
            lay.addWidget(QLabel("Contraseña:"))
            lay.addWidget(self.password)
        self.phrase = phrase
        lay.addWidget(QLabel(f"Para confirmar escriba exactamente: <b>{phrase}</b>"))
        self.confirmation = QLineEdit()
        lay.addWidget(self.confirmation)
        buttons = QDialogButtonBox()
        self.ok = buttons.addButton("Confirmar", QDialogButtonBox.AcceptRole)
        self.ok.setObjectName("Danger")
        self.ok.setEnabled(False)
        buttons.addButton("Cancelar", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.confirmation.textChanged.connect(lambda t: self.ok.setEnabled(t.strip() == phrase))
        self.resize(520, 320)

    def values(self):
        return {"credentials": {"username": self.user.text().strip(), "password": self.password.text()},
                "confirmation": self.confirmation.text().strip()}


def open_url(url):
    QDesktopServices.openUrl(QUrl(url))


def open_path(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

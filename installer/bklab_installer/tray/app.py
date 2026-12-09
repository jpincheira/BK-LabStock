"""Interfaz de la bandeja (PySide6): ícono de estado, menú contextual y ventana de administración.

Las operaciones se ejecutan en segundo plano (QThreadPool): la interfaz nunca se bloquea. «Salir» cierra solo
la bandeja; los servicios de BK-LabStock siguen funcionando. Detener el servidor exige confirmación explícita."""
from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QTextCursor
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QSpinBox, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from . import core

DOT = {core.GREEN: "#16a34a", core.YELLOW: "#eab308", core.RED: "#dc2626", core.GREY: "#94a3b8"}
SERVER_NAME = f"bk-labstock-tray-{os.environ.get('USERNAME') or os.environ.get('USER') or 'usuario'}"
ACTION_LABEL = {"start": "Iniciar servidor", "stop": "Detener servidor", "restart": "Reiniciar servidor",
                "backup": "Respaldo", "healthcheck": "Verificación de servicios", "update": "Actualización",
                "logs": "Registros del servidor"}
MAINTENANCE = {"start", "stop", "restart", "backup", "update"}  # mientras corren, el ícono queda amarillo


# ----------------------------------------------------------------------------------- trabajo en segundo plano

class _Signals(QObject):
    done = Signal(object)


class Job(QRunnable):
    def __init__(self, fn, callback):
        super().__init__()
        self.fn, self.signals = fn, _Signals()
        self.signals.done.connect(callback)

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - se muestra a la persona
            result = exc
        self.signals.done.emit(result)


# ---------------------------------------------------------------------------------------------- íconos

def base_pixmap(size: int, url: str | None) -> QPixmap:
    """Ícono del sistema configurado en BK-LabStock (o el logo incluido si el servidor no responde)."""
    pm = QPixmap()
    if url:
        try:
            import urllib.request

            with urllib.request.urlopen(url.rstrip("/") + "/api/branding/icon/", timeout=3) as r:  # noqa: S310
                pm.loadFromData(r.read())
        except OSError:
            pm = QPixmap()
    if pm.isNull():
        from ..gui import theme

        return theme.logo_pixmap(size)
    return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def status_icon(base: QPixmap, color: str) -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.drawPixmap(0, 0, base.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.setPen(QColor("#ffffff"))
    p.setBrush(QColor(DOT[color]))
    p.drawEllipse(size - 28, size - 28, 26, 26)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------------------------------- diálogos

class SettingsDialog(QDialog):
    def __init__(self, cfg: core.Config, target: core.Target | None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Configuración de la bandeja")
        self.cfg = cfg
        form = QFormLayout(self)
        self.dir = QLineEdit(cfg.install_dir or (target.root if target and target.kind == "scripts" else ""))
        browse = QPushButton("Examinar…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.dir)
        row.addWidget(browse)
        holder = QWidget()
        holder.setLayout(row)
        form.addRow("Carpeta de BK-LabStock", holder)
        self.project = QLineEdit(cfg.project or (target.project if target else ""))
        self.project.setPlaceholderText("Se detecta automáticamente")
        form.addRow("Proyecto Docker", self.project)
        form.addRow("", QLabel("Cambie el proyecto solo si sabe que la instalación usa otro nombre: un nombre\n"
                               "incorrecto haría que Docker cree una instancia y una base de datos nuevas."))
        self.url = QLineEdit(cfg.url)
        self.url.setPlaceholderText(target.url if target else "http://localhost:8080")
        form.addRow("Dirección web", self.url)
        self.poll = QSpinBox()
        self.poll.setRange(5, 300)
        self.poll.setValue(cfg.poll_seconds)
        self.poll.setSuffix(" s")
        form.addRow("Revisar el estado cada", self.poll)
        self.chk = {}
        for key, label in (("autostart_tray", "Iniciar la bandeja al iniciar sesión en Windows"),
                           ("autostart_services", "Iniciar los servicios de BK-LabStock al iniciar la bandeja"),
                           ("notify_errors", "Notificar errores y caídas del servidor"),
                           ("notify_backup", "Notificar respaldos"),
                           ("notify_updates", "Notificar actualizaciones disponibles")):
            cb = QCheckBox(label)
            cb.setChecked(bool(getattr(cfg, key)))
            self.chk[key] = cb
            form.addRow("", cb)
        note = QLabel(core.DOCKER_LIMITATION)
        note.setWordWrap(True)
        note.setStyleSheet("color:#64748b")
        form.addRow(note)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Carpeta de BK-LabStock", self.dir.text() or "C:\\")
        if d:
            self.dir.setText(d)

    def _save(self):
        d = self.dir.text().strip()
        if d and not core.is_labstock_dir(d):
            QMessageBox.warning(self, "Carpeta no válida", "La carpeta no contiene una instalación de BK-LabStock "
                                "(docker-compose.yml y scripts). Revise la ruta.")
            return
        project = core.normalize_project(self.project.text())
        if project and any(h in project for h in core.FOREIGN_HINTS):
            QMessageBox.warning(self, "Proyecto no válido", "Ese nombre corresponde a otra aplicación.")
            return
        self.cfg.install_dir, self.cfg.url, self.cfg.poll_seconds = d, self.url.text().strip(), self.poll.value()
        if project != self.cfg.project:
            self.cfg.project = project
        for key, cb in self.chk.items():
            setattr(self.cfg, key, cb.isChecked())
        self.accept()


class AdminWindow(QWidget):
    def __init__(self, tray: "TrayApp"):
        super().__init__()
        self.tray = tray
        self.setWindowTitle(core.APP_NAME)
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        self.header = QLabel()
        self.header.setTextFormat(Qt.RichText)
        self.header.setOpenExternalLinks(True)
        lay.addWidget(self.header)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Servicio", "Contenedor", "Estado", "Salud", "Puertos"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table)
        row = QHBoxLayout()
        for action, label in (("open", "Abrir BK-LabStock"), ("start", "Iniciar"), ("stop", "Detener…"),
                              ("restart", "Reiniciar"), ("backup", "Respaldar ahora"),
                              ("healthcheck", "Diagnóstico"), ("refresh", "Actualizar estado")):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, a=action: self.tray.do(a))
            row.addWidget(b)
        lay.addLayout(row)
        lay.addWidget(QLabel("Operaciones recientes"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        lay.addWidget(self.log)
        row2 = QHBoxLayout()
        for label, fn in (("Carpeta de respaldos", self.tray.open_backups), ("Registros", self.tray.open_logs),
                          ("Configuración…", self.tray.settings)):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row2.addWidget(b)
        row2.addStretch(1)
        lay.addLayout(row2)

    def refresh(self, st: core.Status, target: core.Target | None):
        t = target
        info = (f"<b>{st.label}</b> · Docker: {st.docker}"
                + (f" · Versión {st.version}" if st.version else "")
                + (f"<br>Proyecto <code>{t.project}</code> · Carpeta {t.root}" if t else "")
                + (f"<br>Acceso local: <a href='{t.url}'>{t.url}</a>" if t else "")
                + ("<br>Acceso desde la red: " + ", ".join(f"<a href='{u}'>{u}</a>" for u in core.network_urls(t.url))
                   if t and core.network_urls(t.url) else "")
                + f"<br>Último respaldo: {st.last_backup or 'sin registros'}"
                + (f"<br><span style='color:#b45309'>{st.message}</span>" if st.message else ""))
        self.header.setText(info)
        self.table.setRowCount(len(st.containers))
        for r, c in enumerate(st.containers):
            for col, key in enumerate(("service", "name", "state", "health", "ports")):
                item = QTableWidgetItem(str(c.get(key, "")))
                if key == "state":
                    item.setForeground(QColor("#16a34a" if c["state"] == "running" else "#dc2626"))
                self.table.setItem(r, col, item)
        self.log.setPlainText("\n".join(reversed(self.tray.cfg.history)))


# ------------------------------------------------------------------------------------------------ bandeja

class TrayApp(QObject):
    def __init__(self, app: QApplication, minimized: bool):
        super().__init__()
        self.app = app
        self.cfg = core.Config.load()
        self.target = core.resolve_target(self.cfg)
        self._pin_project()
        self.status = core.Status()
        self.busy: set[str] = set()
        self.pool = QThreadPool.globalInstance()
        self.base = base_pixmap(64, self.target.url if self.target else None)
        self.tray = QSystemTrayIcon(status_icon(self.base, core.GREY))
        self.tray.setToolTip("BK-LabStock: comprobando estado…")
        self.tray.activated.connect(self._activated)
        self.window = AdminWindow(self)
        self.menu = QMenu()
        self._build_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(max(5, self.cfg.poll_seconds) * 1000)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.check_updates)
        self.update_timer.start(12 * 3600 * 1000)
        if self.cfg.autostart_tray and not core.tray_autostart_enabled():
            self._safe(lambda: core.set_tray_autostart(True))
        self.poll()
        if self.cfg.autostart_services and self.target:
            QTimer.singleShot(2000, lambda: self.do("start", quiet=True))
        if not minimized:
            self.show_window()

    # --- utilidades
    def _safe(self, fn):
        try:
            return fn()
        except Exception:  # noqa: BLE001
            return None

    def _pin_project(self):
        if self.target and not self.cfg.project:
            self.cfg.project = self.target.project
            self.cfg.save()

    def notify(self, title, text, kind="info", setting="notify_errors"):
        if getattr(self.cfg, setting, True):
            icon = {"info": QSystemTrayIcon.Information, "warn": QSystemTrayIcon.Warning,
                    "error": QSystemTrayIcon.Critical}[kind]
            self.tray.showMessage(title, text, icon, 8000)

    def remember(self, text):
        self.cfg.remember(text)
        self.cfg.save()

    # --- menú
    def _build_menu(self):
        m = self.menu
        m.clear()

        def add(label, fn):
            a = m.addAction(label)
            a.triggered.connect(fn)
            return a

        add("Abrir BK-LabStock Manager", lambda: self.do("open"))
        self.state_action = add("Estado del servidor: comprobando…", self.show_window)
        m.addSeparator()
        add("Iniciar servidor", lambda: self.do("start"))
        add("Detener servidor…", lambda: self.do("stop"))
        add("Reiniciar servidor", lambda: self.do("restart"))
        add("Verificar estado de los servicios", lambda: self.do("healthcheck"))
        m.addSeparator()
        add("Realizar respaldo ahora", lambda: self.do("backup"))
        add("Abrir carpeta de respaldos", self.open_backups)
        m.addSeparator()
        add("Buscar actualizaciones", lambda: self.check_updates(manual=True))
        add("Actualizar sistema…", lambda: self.do("update"))
        m.addSeparator()
        add("Ver registros del servidor", lambda: self.do("logs"))
        add("Abrir carpeta de instalación", lambda: self._open(self.target.root if self.target else ""))
        add("Configuración…", self.settings)
        self.autostart_action = add("Iniciar automáticamente con Windows", self.toggle_autostart)
        self.autostart_action.setCheckable(True)
        self.autostart_action.setChecked(self.cfg.autostart_tray)
        add("Acerca de BK-LabStock Manager", self.about)
        m.addSeparator()
        add("Salir (el servidor sigue funcionando)", self.quit)

    def toggle_autostart(self):
        self.cfg.autostart_tray = self.autostart_action.isChecked()
        ok = self._safe(lambda: core.set_tray_autostart(self.cfg.autostart_tray))
        self.cfg.save()
        self.remember("Inicio automático con Windows: " + ("activado" if self.cfg.autostart_tray else "desactivado")
                      + ("" if ok else " (solo se guarda la preferencia: no es Windows)"))

    def _activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.do("open")

    # --- estado
    def poll(self):
        if "poll" in self.busy:
            return
        self.busy.add("poll")
        target = self.target
        self.pool.start(Job(lambda: core.collect_status(target), self._polled))

    def _polled(self, st):
        self.busy.discard("poll")
        if isinstance(st, Exception):
            st = core.Status(message=str(st))
        previous = self.status.color
        if self.busy & MAINTENANCE:
            st.color = core.YELLOW
        self.status = st
        self.tray.setIcon(status_icon(self.base, st.color))
        self.tray.setToolTip(st.tooltip(self.target))
        self.state_action.setText(f"Estado del servidor: {st.label}" + (f" · v{st.version}" if st.version else ""))
        if previous == core.GREEN and st.color in (core.RED, core.GREY) and not self.busy & MAINTENANCE:
            self.notify("BK-LabStock no responde", st.message or st.label, "error")
        if self.window.isVisible():
            self.window.refresh(st, self.target)

    # --- acciones
    def do(self, action, quiet=False):
        if action == "open":
            if self.target:
                webbrowser.open(self.target.url)
            return
        if action == "window":
            return self.show_window()
        if action == "refresh":
            return self.poll()
        if action == "check_updates":
            return self.check_updates(manual=True)
        if not self.target:
            QMessageBox.warning(None, core.APP_NAME, "No se encontró la instalación de BK-LabStock. "
                                "Indique la carpeta en «Configuración».")
            return
        if action in self.busy:
            self.notify(core.APP_NAME, f"{ACTION_LABEL[action]}: ya está en curso.", "info")
            return
        if action == "stop" and not self._confirm_stop():
            return
        if action == "update" and QMessageBox.question(
                None, "Actualizar BK-LabStock",
                "Se abrirá el asistente de actualización. Antes de actualizar se crea y verifica un respaldo; "
                "la base de datos y los volúmenes se conservan. ¿Continuar?") != QMessageBox.Yes:
            return
        self.busy.add(action)
        if action in MAINTENANCE:
            self.tray.setIcon(status_icon(self.base, core.YELLOW))
        self.remember(f"{ACTION_LABEL.get(action, action)}: iniciado")
        target = self.target
        self.pool.start(Job(lambda: core.execute(target, action), lambda r, a=action, q=quiet: self._done(a, r, q)))

    def _confirm_stop(self):
        box = QMessageBox(QMessageBox.Warning, "Detener el servidor BK-LabStock",
                          f"Se detendrán solo los servicios de BK-LabStock (proyecto «{self.target.project}»).\n\n"
                          "Los usuarios no podrán usar el sistema hasta volver a iniciarlo. Los datos se conservan. "
                          "Docker Desktop y otras aplicaciones (por ejemplo InvenTree) no se ven afectadas.")
        stop = box.addButton("Detener servidor", QMessageBox.DestructiveRole)
        box.addButton("Cancelar", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is stop

    def _done(self, action, result, quiet):
        self.busy.discard(action)
        if isinstance(result, Exception):
            code, out = 1, str(result)
        else:
            code, out = result
        label = ACTION_LABEL.get(action, action)
        tail = "\n".join(out.strip().splitlines()[-6:]) if out else ""
        if code == 0:
            self.remember(f"{label}: completado")
            if action == "backup":
                self.notify("Respaldo completado", tail or "El respaldo se creó y verificó.", "info", "notify_backup")
            elif not quiet:
                self.notify(label, "Operación completada.", "info", "notify_backup" if action == "backup" else "notify_errors")
        else:
            self.remember(f"{label}: falló ({code})")
            self.notify(f"{label}: error", tail or f"Código {code}", "error",
                        "notify_backup" if action == "backup" else "notify_errors")
        if action in ("healthcheck", "logs") and not quiet:
            self.show_text(ACTION_LABEL[action], out or "Sin resultados.")
        self.poll()

    def check_updates(self, manual=False):
        target = self.target
        if not target:
            return

        def work():
            if target.kind == "scripts" and (Path(target.root) / ".git").exists():
                core.run(["git", "-C", target.root, "fetch", "--quiet"], timeout=60)
                code, out = core.run(["git", "-C", target.root, "rev-list", "--count", "HEAD..@{u}"], timeout=20)
                return int(out.strip() or 0) if code == 0 and out.strip().isdigit() else None
            return None

        def done(n):
            if isinstance(n, int) and n > 0:
                self.notify("Actualización disponible", f"Hay {n} cambio(s) nuevo(s) de BK-LabStock. Use "
                            "«Actualizar BK-LabStock…» en el menú de la bandeja.", "info", "notify_updates")
            elif manual:
                QMessageBox.information(None, core.APP_NAME, "No se encontraron actualizaciones."
                                        if n == 0 else "No fue posible comprobar actualizaciones desde la bandeja. "
                                        "Use BK-LabStock Manager.")
        self.pool.start(Job(work, done))

    # --- ventanas y carpetas
    def show_text(self, title, text):
        dlg = QDialog()
        dlg.setWindowTitle(title)
        dlg.resize(900, 600)
        lay = QVBoxLayout(dlg)
        box = QPlainTextEdit(text[-200000:])
        box.setReadOnly(True)
        lay.addWidget(box)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        box.moveCursor(QTextCursor.End)
        dlg.exec()

    def show_window(self):
        self.window.refresh(self.status, self.target)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def _open(self, path):
        if path and Path(path).exists():
            os.startfile(path) if hasattr(os, "startfile") else webbrowser.open(Path(path).as_uri())  # noqa: S606
        else:
            QMessageBox.information(None, core.APP_NAME, f"La carpeta no existe: {path}")

    def open_backups(self):
        self._open(self.target.backups_dir if self.target else "")

    def open_logs(self):
        self._open(self.target.logs_dir if self.target else "")

    def settings(self):
        dlg = SettingsDialog(self.cfg, self.target)
        if dlg.exec() == QDialog.Accepted:
            self._safe(lambda: core.set_tray_autostart(self.cfg.autostart_tray))
            self.cfg.save()
            self.target = core.resolve_target(self.cfg)
            self._pin_project()
            self.timer.start(max(5, self.cfg.poll_seconds) * 1000)
            self.poll()

    def about(self):
        QMessageBox.about(None, core.APP_NAME, f"{core.APP_NAME}\n\nAdministra solo el proyecto Docker de "
                          f"BK-LabStock{f' «{self.target.project}»' if self.target else ''}.\nNo detiene Docker "
                          "Desktop ni otras aplicaciones.\n\n" + core.DOCKER_LIMITATION)

    def quit(self):
        # Solo se cierra la bandeja: los contenedores de BK-LabStock siguen en ejecución.
        self.tray.hide()
        self.app.quit()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    QApplication.setApplicationName(core.APP_NAME)
    QApplication.setQuitOnLastWindowClosed(False)
    app = QApplication(sys.argv[:1])
    # Una sola instancia por usuario: la segunda solo muestra la ventana de la primera.
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(500)
        return 0
    QLocalServer.removeServer(SERVER_NAME)
    server = QLocalServer()
    server.listen(SERVER_NAME)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, core.APP_NAME, "La bandeja del sistema no está disponible en esta sesión.")
        return 1
    from ..gui import theme

    app.setWindowIcon(theme.app_icon())
    tray = TrayApp(app, minimized="--minimized" in argv)
    server.newConnection.connect(lambda: (server.nextPendingConnection(), tray.show_window()))
    return app.exec()

"""BK-LabStock Manager (sección 14): administración independiente del backend.

Habla con Docker y con los contenedores a través del motor; funciona aunque la aplicación web esté detenida."""
import json
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QSpinBox,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from .. import MANAGER_NAME, _version
from ..engine.paths import IS_WINDOWS
from . import theme
from .runner import EngineRunner
from .widgets import ErrorDialog, ProgressPanel, SecretPrompt, badge, card, confirm, muted, open_path, open_url, title

SECTIONS = ["Inicio", "Diagnóstico", "Respaldos", "Actualizaciones", "Mantenimiento", "Configuración", "Registros"]
STATUS_STYLE = {"funcionando": "ok", "iniciando": "aviso", "detenido": "falla", "con fallas": "falla",
                "docker detenido": "falla"}


class OperationDialog(QDialog):
    """Ejecuta una operación del motor mostrando su progreso real y gestiona los errores."""

    def __init__(self, parent, args, params=None, title_text="Operación", privileged=True):
        super().__init__(parent)
        self.setWindowTitle(title_text)
        self.args, self.params, self.privileged = args, params, privileged
        self.result = None
        lay = QVBoxLayout(self)
        self.panel = ProgressPanel()
        lay.addWidget(self.panel)
        row = QHBoxLayout()
        row.addStretch()
        self.cancel_btn = QPushButton("Cancelar")
        self.close_btn = QPushButton("Cerrar")
        self.close_btn.setEnabled(False)
        row.addWidget(self.cancel_btn)
        row.addWidget(self.close_btn)
        lay.addLayout(row)
        self.runner = EngineRunner(self)
        self.runner.event.connect(self.panel.handle)
        self.runner.finished.connect(self._done)
        self.cancel_btn.clicked.connect(self._cancel)
        self.close_btn.clicked.connect(self.accept)
        self.resize(820, 620)
        QTimer.singleShot(0, lambda: self.runner.start(args, params=params, privileged=privileged))

    def _cancel(self):
        if confirm(self, "Cancelar", "¿Detener la operación? Lo realizado queda registrado."):
            self.runner.cancel()

    def _done(self, res):
        self.result = res
        self.cancel_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        if not res.get("ok"):
            dlg = ErrorDialog(res.get("error", {}), self, can_repair=self.args[0] not in ("repair",),
                              log_text=self.panel.log.toPlainText()[-6000:])
            dlg.exec()
            if dlg.choice == ErrorDialog.RETRY:
                self.close_btn.setEnabled(False)
                self.cancel_btn.setEnabled(True)
                self.runner.start(self.args, params=self.params, privileged=self.privileged)
            elif dlg.choice == ErrorDialog.REPAIR:
                self.result = {"ok": False, "repair": True}
                self.accept()


def run_op(parent, args, params=None, title_text="Operación", privileged=True):
    dlg = OperationDialog(parent, args, params, title_text, privileged)
    dlg.exec()
    res = dlg.result or {}
    if res.get("repair"):
        inst = args[args.index("--instance") + 1] if "--instance" in args else None
        if inst:
            return run_op(parent, ["repair", "--instance", inst], {}, "Reparar instalación")
    return res


class Manager(QWidget):
    def __init__(self, parent=None, start_section=0):
        super().__init__(parent)
        self.instances = []
        self.status = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        # Cabecera
        header = QWidget()
        header.setObjectName("Header")
        hl = QHBoxLayout(header)
        logo = QLabel()
        logo.setPixmap(theme.logo_pixmap(36))
        hl.addWidget(logo)
        name = QLabel(f"<b style='font-size:14pt'>{MANAGER_NAME}</b>  <span>v{_version()}</span>")
        hl.addWidget(name)
        hl.addStretch()
        hl.addWidget(QLabel("Instancia:"))
        self.selector = QComboBox()
        self.selector.setMinimumWidth(300)
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.selector.currentIndexChanged.connect(self.refresh)
        hl.addWidget(self.selector)
        self.state_badge = QLabel()
        hl.addWidget(self.state_badge)
        self.theme_btn = QPushButton("Modo oscuro")
        self.theme_btn.clicked.connect(self._toggle_theme)
        hl.addWidget(self.theme_btn)
        root.addWidget(header)
        body = QHBoxLayout()
        side = QWidget()
        side.setObjectName("Side")
        side.setFixedWidth(200)
        sl = QVBoxLayout(side)
        self.nav = QButtonGroup(self)
        for i, s in enumerate(SECTIONS):
            b = QPushButton(s)
            b.setCheckable(True)
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addStretch()
        new_btn = QPushButton("＋ Nueva instancia")
        new_btn.clicked.connect(self._new_instance)
        sl.addWidget(new_btn)
        body.addWidget(side)
        self.stack = QStackedWidget()
        for builder in (self._home, self._diag, self._backups, self._updates, self._maint, self._config, self._logs):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(20, 16, 20, 16)
            builder(lay)
            self.stack.addWidget(page)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        self.nav.idClicked.connect(self.stack.setCurrentIndex)
        self.nav.button(start_section).setChecked(True)
        self.stack.setCurrentIndex(start_section)
        self.load_instances()

    # ------------------------------------------------------------------ utilidades
    @property
    def iid(self):
        return self.selector.currentData()

    def _q(self, args, params=None, privileged=None, callback=None):
        """Consulta rápida al motor sin diálogo de progreso."""
        r = EngineRunner(self)
        holder = {}

        def done(res):
            holder["res"] = res
            if callback:
                callback(res)
        r.finished.connect(done)
        r.start(args, params=params, privileged=privileged)
        return r

    def _toggle_theme(self):
        dark = theme._current["mode"] != "dark"
        theme.apply(self.window().app, "dark" if dark else "light")
        self.theme_btn.setText("Modo claro" if dark else "Modo oscuro")

    def load_instances(self, select=None):
        def got(res):
            self.instances = res.get("data") or []
            self.selector.blockSignals(True)
            self.selector.clear()
            for i in self.instances:
                self.selector.addItem(f"{i['name']} ({i['id']})", i["id"])
            self.selector.blockSignals(False)
            if select:
                idx = self.selector.findData(select)
                if idx >= 0:
                    self.selector.setCurrentIndex(idx)
            self.refresh()
        self._q(["list"], privileged=False, callback=got)

    def refresh(self):
        if not self.iid:
            self.home_info.setHtml("<p>No hay instalaciones de BK-LabStock en este equipo.</p>"
                                   "<p>Use «＋ Nueva instancia» para instalar.</p>")
            return
        self._q(["status", "--instance", self.iid], callback=self._show_status)

    def _show_status(self, res):
        if not res.get("ok"):
            self.home_info.setHtml(f"<p style='color:#b91c1c'>No fue posible obtener el estado: "
                                   f"{res.get('error', {}).get('message')}</p>")
            return
        s = self.status = res["data"]
        st = STATUS_STYLE.get(s["overall"], "aviso")
        color = theme.STATUS_COLORS[st]
        self.state_badge.setText(f"  {s['overall'].upper()}  ")
        self.state_badge.setStyleSheet(f"background:{color}; color:white; border-radius:9px; padding:3px 8px; font-weight:700;")
        services = "".join(f"<li>{k}: {v['state']}{(' / ' + v['health']) if v['health'] else ''}</li>"
                           for k, v in s["services"].items()) or "<li>sin contenedores</li>"
        urls = "".join(f"<li><a href='{u}'>{u}</a></li>" for u in s["urls"])
        upd = s.get("update_check") or {}
        self.home_info.setHtml(
            f"<table cellpadding='4'>"
            f"<tr><td><b>Versión instalada</b></td><td>{s['version']}</td></tr>"
            f"<tr><td><b>Fecha de instalación</b></td><td>{s.get('installed_at') or '—'}</td></tr>"
            f"<tr><td><b>Carpeta de instalación</b></td><td>{s.get('install_dir')}</td></tr>"
            f"<tr><td><b>Carpeta de datos</b></td><td>{s.get('root')}</td></tr>"
            f"<tr><td><b>Último respaldo</b></td><td>{s.get('last_backup') or 'nunca'}</td></tr>"
            f"<tr><td><b>Última actualización</b></td><td>{s.get('last_update') or '—'}</td></tr>"
            f"<tr><td><b>Funcionando desde</b></td><td>{s.get('started_at') or '—'}</td></tr>"
            f"<tr><td><b>Inicio automático</b></td><td>{'sí' if s.get('autostart') else 'no'}</td></tr>"
            f"<tr><td><b>Docker</b></td><td>{s['docker'].get('server') or 'no responde'} · Compose {s['docker'].get('compose')}</td></tr>"
            f"</table><p><b>Direcciones de acceso</b></p><ul>{urls}</ul><p><b>Servicios</b></p><ul>{services}</ul>")
        self.cfg_load(s)

    # ------------------------------------------------------------------ Inicio
    def _home(self, lay):
        lay.addLayout(title("Inicio", "Estado de la instancia seleccionada."))
        row = QHBoxLayout()
        for text, fn, obj in (("Abrir BK-LabStock", self._open, "Primary"), ("Iniciar servidor", self._start, ""),
                              ("Detener servidor", self._stop, ""), ("Reiniciar servidor", self._restart, ""),
                              ("Actualizar estado", self.refresh, "")):
            b = QPushButton(text)
            if obj:
                b.setObjectName(obj)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.home_info = QTextBrowser()
        self.home_info.setOpenExternalLinks(True)
        lay.addWidget(self.home_info, 1)

    def _open(self):
        urls = self.status.get("urls") or []
        if urls:
            open_url(urls[0])

    def _start(self):
        run_op(self, ["start", "--instance", self.iid], title_text="Iniciar servidor")
        self.refresh()

    def _stop(self):
        if confirm(self, "Detener", "Los usuarios no podrán usar BK-LabStock hasta iniciarlo de nuevo. Los datos se "
                                    "conservan. ¿Detener?"):
            run_op(self, ["stop", "--instance", self.iid], title_text="Detener servidor")
            self.refresh()

    def _restart(self):
        run_op(self, ["restart", "--instance", self.iid], title_text="Reiniciar servidor")
        self.refresh()

    # ------------------------------------------------------------------ Diagnóstico
    def _diag(self, lay):
        lay.addLayout(title("Diagnóstico", "Estado detallado, uso de recursos y errores recientes."))
        row = QHBoxLayout()
        for text, fn in (("Ejecutar diagnóstico", self._run_diag), ("Consultar registros", lambda: self._goto(6)),
                         ("Reiniciar servicios", self._restart), ("Reparar problemas", self._repair),
                         ("Exportar informe…", self._export_diag)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.diag_table = QTableWidget(0, 3)
        self.diag_table.setHorizontalHeaderLabels(["Elemento", "Estado", "Detalle"])
        self.diag_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.diag_table.verticalHeader().setVisible(False)
        self.diag_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.diag_table, 2)
        self.diag_extra = QTextBrowser()
        lay.addWidget(self.diag_extra, 1)

    def _goto(self, i):
        self.nav.button(i).setChecked(True)
        self.stack.setCurrentIndex(i)
        if i == 6:
            self._load_logs()

    def _run_diag(self):
        self.diag_extra.setPlainText("Ejecutando diagnóstico…")
        self._q(["diagnose", "--instance", self.iid], callback=self._show_diag)

    def _show_diag(self, res):
        if not res.get("ok"):
            self.diag_extra.setPlainText(res.get("error", {}).get("message", "Error"))
            return
        d = res["data"]
        rows = [(c["label"], c["ok"], c["detail"]) for c in d.get("checks", [])]
        inst = d["instance"]
        rows = [("Estado general", inst["overall"] == "funcionando", inst["overall"]),
                ("Docker", d["docker"]["running"], f"{d['docker'].get('server')} · Compose {d['docker'].get('compose')}")] + rows
        self.diag_table.setRowCount(len(rows))
        for r, (label, ok, detail) in enumerate(rows):
            self.diag_table.setItem(r, 0, QTableWidgetItem(label))
            self.diag_table.setCellWidget(r, 1, badge("Correcto" if ok else "Falla", "ok" if ok else "falla"))
            self.diag_table.setItem(r, 2, QTableWidgetItem(str(detail)))
        self.diag_table.resizeColumnsToContents()
        self.diag_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        h = d["host"]
        stats = "".join(f"<li>{s['name']}: CPU {s['cpu']} · RAM {s['mem']}</li>" for s in d.get("stats", []))
        errors = "".join(f"<li><code>{e}</code></li>" for e in d.get("recent_errors", [])[-10:]) or "<li>ninguno</li>"
        self.diag_extra.setHtml(
            f"<p><b>Equipo:</b> {h['os']} · {h['arch']} · RAM {h['ram_gb']} GB · {h['cpus']} CPU · libre {h['disk_free_gb']} GB · "
            f"IP {h['ip']} · Puertos {inst['ports']} · Versión {inst['version']} · Espacio usado {d['disk_used_mb']} MB</p>"
            f"<p><b>Uso por contenedor</b></p><ul>{stats}</ul><p><b>Errores recientes</b></p><ul>{errors}</ul>")

    def _export_diag(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar informe", str(Path.home() / "diagnostico-bk-labstock.json"),
                                              "JSON (*.json);;Texto (*.txt)")
        if path:
            res = run_op(self, ["diagnose", "--instance", self.iid, "--export", path], title_text="Exportar informe")
            if res.get("ok"):
                QMessageBox.information(self, "Informe", f"Informe guardado sin contraseñas ni secretos:\n{path}")

    def _repair(self):
        res = run_op(self, ["repair", "--instance", self.iid], {}, "Reparar instalación")
        data = res.get("data") or {}
        pending = [a for a in data.get("actions", []) if not a["ok"]]
        if any("Puerto ocupado" in a["problem"] for a in pending):
            if confirm(self, "Puertos ocupados", "Otro programa usa el puerto de BK-LabStock. ¿Cambiar a puertos libres? "
                                                 "Se creará antes un respaldo."):
                from ..engine import system

                http = system.suggest_port(8080)
                https = system.suggest_port(8443, avoid=(http,))
                run_op(self, ["repair", "--instance", self.iid],
                       {"allow_config_changes": True, "new_ports": {"http": http, "https": https}}, "Reparar instalación")
        self.refresh()

    # ------------------------------------------------------------------ Respaldos
    def _backups(self, lay):
        lay.addLayout(title("Respaldos y restauración", "Base de datos, usuarios, inventario, compras, auditoría, "
                                                         "configuración y documentos adjuntos."))
        row = QHBoxLayout()
        for text, fn in (("Crear respaldo", self._create_backup), ("Verificar integridad", self._verify_backup),
                         ("Restaurar…", self._restore_backup), ("Restaurar desde archivo…", self._restore_file),
                         ("Exportar a otra carpeta…", self._export_backup), ("Actualizar lista", self._load_backups)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.bk_table = QTableWidget(0, 4)
        self.bk_table.setHorizontalHeaderLabels(["Archivo", "Fecha", "Tamaño", "Origen"])
        self.bk_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.bk_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.bk_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bk_table.verticalHeader().setVisible(False)
        lay.addWidget(self.bk_table, 1)
        box = QGroupBox("Respaldos automáticos")
        form = QFormLayout(box)
        self.sch_enabled = QCheckBox("Activados")
        self.sch_freq = QComboBox()
        self.sch_freq.addItem("Diario", "daily")
        self.sch_freq.addItem("Semanal", "weekly")
        self.sch_hour = QSpinBox()
        self.sch_hour.setRange(0, 23)
        self.sch_ret = QSpinBox()
        self.sch_ret.setRange(1, 3650)
        save = QPushButton("Guardar programación")
        save.clicked.connect(self._save_schedule)
        form.addRow(self.sch_enabled)
        form.addRow("Frecuencia:", self.sch_freq)
        form.addRow("Hora:", self.sch_hour)
        form.addRow("Retención (días):", self.sch_ret)
        form.addRow(save)
        lay.addWidget(box)
        self.bk_files = []

    def _load_backups(self):
        def got(res):
            data = res.get("data") or {}
            self.bk_files = data.get("files", [])
            self.bk_table.setRowCount(len(self.bk_files))
            for r, f in enumerate(self.bk_files):
                self.bk_table.setItem(r, 0, QTableWidgetItem(f["name"] + ("  🔒" if f["encrypted"] else "")))
                self.bk_table.setItem(r, 1, QTableWidgetItem(f["modified"].replace("T", " ")))
                self.bk_table.setItem(r, 2, QTableWidgetItem(f"{f['size'] / 1024 / 1024:.1f} MB"))
                self.bk_table.setItem(r, 3, QTableWidgetItem(f["origin"]))
            s = data.get("schedule") or {}
            self.sch_enabled.setChecked(bool(s.get("enabled")))
            self.sch_freq.setCurrentIndex(1 if s.get("frequency") == "weekly" else 0)
            self.sch_hour.setValue(int(s.get("hour", 1)))
            self.sch_ret.setValue(int(s.get("retention_days", 30)))
        if self.iid:
            self._q(["backups", "--instance", self.iid], callback=got)

    def _selected_backup(self):
        rows = self.bk_table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, "Respaldos", "Seleccione un respaldo de la lista.")
            return None
        return self.bk_files[rows[0].row()]

    def _ask_passphrase(self, text="Frase de cifrado (déjela vacía para no cifrar):", required=False):
        dlg = QDialog(self)
        dlg.setWindowTitle("Cifrado del respaldo")
        l = QVBoxLayout(dlg)
        l.addWidget(QLabel(text))
        e = QLineEdit()
        e.setEchoMode(QLineEdit.Password)
        l.addWidget(e)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        l.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return None
        if e.text() and len(e.text()) < 16 and not required:
            QMessageBox.warning(self, "Cifrado", "La frase debe tener al menos 16 caracteres.")
            return None
        return e.text()

    def _create_backup(self):
        p = self._ask_passphrase()
        if p is None:
            return
        run_op(self, ["backup", "--instance", self.iid], {"passphrase": p or None}, "Crear respaldo")
        self._load_backups()
        self.refresh()

    def _verify_backup(self):
        f = self._selected_backup()
        if not f:
            return
        params = {}
        if f["encrypted"]:
            p = self._ask_passphrase("Frase de cifrado del respaldo:", required=True)
            if p is None:
                return
            params["passphrase"] = p
        def got(res):
            if res.get("ok"):
                m = res["data"]
                QMessageBox.information(self, "Integridad verificada",
                                        f"El respaldo es íntegro (SHA-256 y contenido).\nVersión {m['app_version']} · "
                                        f"{m['created']} · instancia {m['instance']}")
            else:
                ErrorDialog(res.get("error", {}), self).exec()
        self._q(["verify-backup", "--file", f["file"]], params=params, privileged=True, callback=got)

    def _restore_path(self, path, encrypted):
        params = {}
        if encrypted:
            p = self._ask_passphrase("Frase de cifrado del respaldo:", required=True)
            if p is None:
                return
            params["passphrase"] = p
        dlg = SecretPrompt(self, "Restaurar respaldo",
                           f"Se reemplazarán TODOS los datos actuales por el contenido de:\n{path}\n\nAntes se creará "
                           "automáticamente un respaldo de seguridad del estado actual.", "RESTAURAR",
                           need_credentials=False)
        if dlg.exec() != QDialog.Accepted:
            return
        run_op(self, ["restore", "--instance", self.iid, "--file", path], params, "Restaurar respaldo")
        self._load_backups()
        self.refresh()

    def _restore_backup(self):
        f = self._selected_backup()
        if f:
            self._restore_path(f["file"], f["encrypted"])

    def _restore_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Elegir respaldo", str(Path.home()),
                                              "Respaldos de BK-LabStock (*.bklsbackup *.bklsbackup.enc)")
        if path:
            self._restore_path(path, path.endswith(".enc"))

    def _export_backup(self):
        f = self._selected_backup()
        if not f:
            return
        dest = QFileDialog.getExistingDirectory(self, "Carpeta de destino (disco externo, otro equipo…)")
        if dest:
            try:
                shutil.copy2(f["file"], dest)
                if Path(f["file"] + ".sha256").exists():
                    shutil.copy2(f["file"] + ".sha256", dest)
                QMessageBox.information(self, "Exportado", f"Copiado a {dest} junto con su huella SHA-256.\nPara "
                                        "migrar a otro computador (Windows o Linux): instale BK-LabStock allí y use "
                                        "«Restaurar desde archivo».")
            except OSError as exc:
                QMessageBox.warning(self, "Exportar", f"No se pudo copiar (¿permisos?): {exc}")

    def _save_schedule(self):
        run_op(self, ["schedule-backups", "--instance", self.iid],
               {"enabled": self.sch_enabled.isChecked(), "frequency": self.sch_freq.currentData(),
                "hour": self.sch_hour.value(), "retention_days": self.sch_ret.value()}, "Programar respaldos")

    # ------------------------------------------------------------------ Actualizaciones
    def _updates(self, lay):
        lay.addLayout(title("Actualizaciones", "Versiones publicadas en GitHub Releases, verificadas antes de instalar."))
        row = QHBoxLayout()
        for text, fn in (("Buscar actualizaciones", self._check_updates), ("Instalar actualización", self._install_update),
                         ("Actualizar desde carpeta o paquete…", self._update_from_folder)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.upd_info = QTextBrowser()
        self.upd_info.setOpenExternalLinks(True)
        lay.addWidget(self.upd_info, 1)
        box = QGroupBox("Modo de actualización")
        bl = QHBoxLayout(box)
        self.upd_mode = QComboBox()
        self.upd_mode.addItem("Manual", "manual")
        self.upd_mode.addItem("Avisar cuando haya una nueva versión (semanal)", "notify")
        self.upd_mode.addItem("Instalar automáticamente (domingo de madrugada, con respaldo previo)", "auto")
        self.upd_hour = QSpinBox()
        self.upd_hour.setRange(0, 23)
        self.upd_hour.setValue(3)
        save = QPushButton("Guardar")
        save.clicked.connect(lambda: run_op(self, ["schedule-updates", "--instance", self.iid],
                                            {"mode": self.upd_mode.currentData(), "hour": self.upd_hour.value()},
                                            "Programar actualizaciones"))
        bl.addWidget(self.upd_mode, 1)
        bl.addWidget(QLabel("Hora:"))
        bl.addWidget(self.upd_hour)
        bl.addWidget(save)
        lay.addWidget(box)
        self.release = None

    def _check_updates(self):
        self.upd_info.setPlainText("Consultando GitHub Releases…")

        def got(res):
            if not res.get("ok"):
                e = res.get("error", {})
                self.upd_info.setHtml(f"<p><b>{e.get('message')}</b></p><p>{e.get('solution', '')}</p>")
                return
            d = res["data"]
            self.release = d.get("release") if d.get("available") else None
            notes = (d.get("release") or {}).get("notes", "").replace("\n", "<br>")
            self.upd_info.setHtml(f"<p><b>Versión instalada:</b> {d['installed']}<br><b>Última versión compatible:</b> "
                                  f"{d.get('latest') or '—'}</p><p>{'Hay una actualización disponible.' if d['available'] else 'Tiene la versión más reciente.'}</p>"
                                  f"<h4>Novedades</h4><p>{notes or '—'}</p>")
        self._q(["update-check", "--instance", self.iid], params={}, callback=got)

    def _confirm_update(self):
        return confirm(self, "Actualizar", "Se comprobará compatibilidad y espacio, se creará un respaldo verificado, se "
                                           "detendrá la aplicación unos minutos y se aplicarán las migraciones. Si algo "
                                           "falla se volverá automáticamente a la versión anterior. ¿Continuar?")

    def _install_update(self):
        if not self.release:
            QMessageBox.information(self, "Actualizaciones", "Primero busque actualizaciones.")
            return
        if self._confirm_update():
            run_op(self, ["update", "--instance", self.iid, "--latest"], {}, "Actualizar BK-LabStock")
            self.refresh()

    def _update_from_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Carpeta del programa nuevo (contiene docker-compose.yml)")
        if path and self._confirm_update():
            run_op(self, ["update", "--instance", self.iid, "--from-payload", path], {}, "Actualizar BK-LabStock")
            self.refresh()

    # ------------------------------------------------------------------ Mantenimiento
    def _maint(self, lay):
        lay.addLayout(title("Mantenimiento", "Reparar, resetear y desinstalar. Las operaciones con pérdida de datos piden "
                                             "credenciales, respaldo previo verificado y confirmación escrita."))
        grid = QGridLayout()
        items = [
            ("Reparar instalación", "Detecta y corrige archivos, contenedores, permisos, migraciones y acceso web sin "
                                    "borrar datos.", self._repair, ""),
            ("Nivel 1 · Resetear configuración del servidor", "Puertos, red y HTTPS vuelven a los valores recomendados. "
                                                              "Conserva todos los datos.", self._reset1, ""),
            ("Nivel 2 · Resetear preferencias", "Apariencia, terminología, vistas y tableros. Conserva los datos "
                                                "operacionales.", lambda: self._reset_app(2), ""),
            ("Nivel 3 · Resetear datos seleccionados", "Elija qué eliminar; se analizan las dependencias antes.",
             lambda: self._reset_app(3), "Danger"),
            ("Nivel 4 · Restablecimiento de fábrica", "Deja BK-LabStock como recién instalado (respaldo previo "
                                                      "obligatorio).", self._factory, "Danger"),
            ("Desinstalar", "Conservando datos (predeterminado), completa o con respaldo.", self._uninstall, "Danger"),
            ("Política de reseteo", "Restringe o desactiva el reseteo selectivo y de fábrica en producción.",
             self._policy, ""),
        ]
        for r, (t, desc, fn, style) in enumerate(items):
            b = QPushButton(t)
            if style:
                b.setObjectName(style)
            b.clicked.connect(fn)
            b.setMinimumWidth(320)
            grid.addWidget(b, r, 0)
            grid.addWidget(muted(desc), r, 1)
        lay.addLayout(grid)
        lay.addStretch()

    def _reset1(self):
        if confirm(self, "Nivel 1", "Se restablecerán puertos, red y HTTPS (se guarda una copia de la configuración "
                                    "actual). Los datos no se modifican. ¿Continuar?"):
            run_op(self, ["reset", "--instance", self.iid, "--level", "1"], {}, "Resetear configuración del servidor")
            self.refresh()

    def _reset_app(self, level):
        groups = []
        if level == 3:
            groups = self._choose_groups()
            if not groups:
                return
        dlg = SecretPrompt(self, f"Reseteo de nivel {level}",
                           "Se creará y verificará un respaldo previo fuera de la instancia. La operación queda "
                           "registrada.", "RESETEAR")
        if dlg.exec() != QDialog.Accepted:
            return
        run_op(self, ["reset", "--instance", self.iid, "--level", str(level)], {**dlg.values(), "groups": groups},
               f"Reseteo de nivel {level}")
        self.refresh()

    def _choose_groups(self):
        res = {}
        r = self._q(["reset-groups", "--instance", self.iid], callback=lambda x: res.update(x))
        while r.running():
            from PySide6.QtWidgets import QApplication

            QApplication.processEvents()
        if not res.get("ok"):
            ErrorDialog(res.get("error", {}), self).exec()
            return []
        dlg = QDialog(self)
        dlg.setWindowTitle("Datos a eliminar")
        l = QVBoxLayout(dlg)
        l.addWidget(QLabel("Seleccione la información que desea eliminar:"))
        boxes = {}
        for key, g in res["data"].items():
            cb = QCheckBox(g["label"])
            boxes[key] = cb
            l.addWidget(cb)
        plan_view = QTextBrowser()
        l.addWidget(plan_view)
        analyze = QPushButton("Analizar dependencias y registros afectados")
        l.addWidget(analyze)
        bb = QDialogButtonBox()
        go = bb.addButton("Continuar", QDialogButtonBox.AcceptRole)
        go.setEnabled(False)
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        l.addWidget(bb)

        def show(pr):
            if not pr.get("ok"):
                plan_view.setPlainText(pr.get("error", {}).get("message", ""))
                return
            p = pr["data"]
            counts = "".join(f"<li>{k}: {v}</li>" for k, v in p["counts"].items())
            blockers = "".join(f"<li style='color:#b91c1c'>{b['detail']}</li>" for b in p["blockers"])
            cons = "".join(f"<li>{c}</li>" for c in p["consequences"] + p["notes"])
            plan_view.setHtml(f"<p><b>Total de registros afectados: {p['total']}</b></p><ul>{counts}</ul>"
                              + (f"<p><b>Bloqueos (no se permite):</b></p><ul>{blockers}</ul>" if blockers else "")
                              + (f"<p><b>Consecuencias:</b></p><ul>{cons}</ul>" if cons else ""))
            go.setEnabled(p["allowed"])
            for k in p["groups"]:
                boxes[k].setChecked(True)

        analyze.clicked.connect(lambda: self._q(["reset-plan", "--instance", self.iid, "--level", "3", "--groups",
                                                 ",".join(k for k, b in boxes.items() if b.isChecked())], callback=show))
        for cb in boxes.values():
            cb.toggled.connect(lambda _: go.setEnabled(False))
        dlg.resize(640, 640)
        if dlg.exec() != QDialog.Accepted:
            return []
        return [k for k, b in boxes.items() if b.isChecked()]

    def _factory(self):
        dlg = SecretPrompt(self, "Restablecimiento de fábrica",
                           "Se eliminarán TODOS los datos operacionales y configuraciones de esta instancia (productos, "
                           "inventario, lotes, movimientos, compras, usuarios, adjuntos). Antes se crea y verifica un "
                           "respaldo completo fuera de la instancia. Después se iniciará el asistente de configuración "
                           "inicial.", "RESETEAR BK-LABSTOCK")
        if dlg.exec() != QDialog.Accepted:
            return
        res = run_op(self, ["reset", "--instance", self.iid, "--level", "4"], dlg.values(), "Restablecimiento de fábrica")
        if res.get("ok") and self.status.get("urls"):
            QMessageBox.information(self, "Asistente inicial", "BK-LabStock quedó como recién instalado. Se abrirá el "
                                                               "navegador para crear el administrador.")
            open_url(self.status["urls"][0])
        self.refresh()

    def _uninstall(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Desinstalar BK-LabStock")
        l = QVBoxLayout(dlg)
        opts = {}
        for key, text, desc in (("keep_data", "Desinstalar conservando datos (recomendado)",
                                 "Elimina contenedores, servicios y accesos directos. Conserva base de datos, adjuntos, "
                                 "configuración y respaldos para reinstalar después."),
                                ("full", "Desinstalación completa", "Elimina aplicación, servicios, contenedores, "
                                                                    "configuración, accesos directos, reglas de firewall y "
                                                                    "tareas propias."),
                                ("with_backup", "Desinstalación con respaldo", "Crea un respaldo completo y verificable "
                                                                               "en la carpeta que elija y luego desinstala.")):
            rb = QRadioButton(text)
            opts[key] = rb
            l.addWidget(rb)
            l.addWidget(muted(desc))
        opts["keep_data"].setChecked(True)
        delete = QCheckBox("Eliminar también los datos persistentes (base de datos, adjuntos y respaldos de la instancia)")
        delete.setStyleSheet("color:#b91c1c; font-weight:600;")
        l.addWidget(delete)
        folder = QLineEdit()
        folder.setPlaceholderText("Carpeta para el respaldo (fuera de la instalación)")
        browse = QPushButton("Examinar…")
        browse.clicked.connect(lambda: folder.setText(QFileDialog.getExistingDirectory(dlg, "Carpeta del respaldo") or folder.text()))
        fr = QHBoxLayout()
        fr.addWidget(folder, 1)
        fr.addWidget(browse)
        l.addLayout(fr)
        l.addWidget(muted("Nunca se desinstalan Docker, WSL2 ni otros componentes compartidos."))
        bb = QDialogButtonBox()
        bb.addButton("Desinstalar", QDialogButtonBox.AcceptRole).setObjectName("Danger")
        bb.addButton("Cancelar", QDialogButtonBox.RejectRole)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        l.addWidget(bb)
        dlg.resize(620, 420)
        if dlg.exec() != QDialog.Accepted:
            return
        mode = next(k for k, b in opts.items() if b.isChecked())
        args = ["uninstall", "--instance", self.iid, "--mode", mode]
        params = {}
        if mode != "keep_data" and delete.isChecked():
            sp = SecretPrompt(self, "Eliminación definitiva", "Se eliminarán definitivamente todos los datos de esta "
                                                              "instancia. Se creará antes un respaldo verificado.",
                              "ELIMINAR TODOS LOS DATOS", need_credentials=False)
            if sp.exec() != QDialog.Accepted:
                return
            args.append("--delete-data")
            params["confirmation"] = sp.values()["confirmation"]
        if mode == "with_backup" or delete.isChecked():
            if not folder.text().strip():
                QMessageBox.warning(self, "Desinstalar", "Elija la carpeta donde se guardará el respaldo.")
                return
            args += ["--backup-dir", folder.text().strip()]
        elif not confirm(self, "Desinstalar", "¿Desinstalar conservando los datos?"):
            return
        run_op(self, args, params, "Desinstalar")
        self.load_instances()

    def _policy(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Política de reseteo")
        l = QVBoxLayout(dlg)
        sel = QCheckBox("Permitir el reseteo de datos seleccionados (nivel 3)")
        fac = QCheckBox("Permitir el restablecimiento de fábrica (nivel 4)")
        sel.setChecked(True)
        fac.setChecked(True)
        l.addWidget(sel)
        l.addWidget(fac)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        l.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        sp = SecretPrompt(self, "Cambiar política", "Requiere un superadministrador de BK-LabStock.", "CONFIRMAR")
        if sp.exec() == QDialog.Accepted:
            run_op(self, ["set-policy", "--instance", self.iid],
                   {"policy": {"allow_selective_reset": sel.isChecked(), "allow_factory_reset": fac.isChecked()},
                    "credentials": sp.values()["credentials"]}, "Política de reseteo")

    # ------------------------------------------------------------------ Configuración
    def _config(self, lay):
        lay.addLayout(title("Configuración del servidor"))
        form = QFormLayout()
        self.c_http = QSpinBox()
        self.c_http.setRange(1, 65535)
        self.c_https = QSpinBox()
        self.c_https.setRange(1, 65535)
        self.c_mode = QComboBox()
        self.c_mode.addItem("Solo este computador", "local")
        self.c_mode.addItem("Red local", "network")
        self.c_mode.addItem("Nombre de dominio", "domain")
        self.c_server = QLineEdit()
        self.c_domain = QLineEdit()
        self.c_tls = QComboBox()
        self.c_tls.addItem("Sin HTTPS", "off")
        self.c_tls.addItem("HTTPS con certificado interno", "internal")
        self.c_tls.addItem("HTTPS con certificados propios (carpeta certs)", "files")
        form.addRow("Puerto HTTP:", self.c_http)
        form.addRow("Puerto HTTPS:", self.c_https)
        form.addRow("Acceso:", self.c_mode)
        form.addRow("Nombre del servidor:", self.c_server)
        form.addRow("Dominio:", self.c_domain)
        form.addRow("HTTPS:", self.c_tls)
        lay.addLayout(form)
        apply_btn = QPushButton("Aplicar cambios (reinicia los servicios)")
        apply_btn.setObjectName("Primary")
        apply_btn.clicked.connect(self._apply_config)
        lay.addWidget(apply_btn)
        box = QGroupBox("Inicio automático y firewall")
        bl = QVBoxLayout(box)
        self.c_auto = QCheckBox("Iniciar BK-LabStock automáticamente al encender el computador")
        self.c_auto.clicked.connect(self._toggle_autostart)
        bl.addWidget(self.c_auto)
        if IS_WINDOWS:
            bl.addWidget(muted("Con Docker Desktop, el inicio automático ocurre después de iniciar sesión en Windows."))
        fw = QHBoxLayout()
        b1 = QPushButton("Permitir en el firewall (red privada)")
        b1.clicked.connect(lambda: run_op(self, ["firewall", "--instance", self.iid, "open"], title_text="Firewall"))
        b2 = QPushButton("Quitar reglas creadas por el instalador")
        b2.clicked.connect(lambda: run_op(self, ["firewall", "--instance", self.iid, "close"], title_text="Firewall"))
        fw.addWidget(b1)
        fw.addWidget(b2)
        fw.addStretch()
        bl.addLayout(fw)
        cert = QPushButton("Exportar certificado raíz HTTPS para los clientes…")
        cert.clicked.connect(self._export_ca)
        bl.addWidget(cert)
        lay.addWidget(box)
        lay.addStretch()

    def cfg_load(self, s):
        ports = s.get("ports") or {}
        self.c_http.setValue(int(ports.get("http", 8080)))
        self.c_https.setValue(int(ports.get("https", 8443)))
        self.c_mode.setCurrentIndex(max(0, self.c_mode.findData(s.get("mode"))))
        self.c_tls.setCurrentIndex(max(0, self.c_tls.findData(s.get("https"))))
        self.c_auto.setChecked(bool(s.get("autostart")))

    def _apply_config(self):
        if confirm(self, "Configuración", "Se aplicará la nueva configuración y se reiniciarán los servicios. ¿Continuar?"):
            run_op(self, ["configure", "--instance", self.iid],
                   {"ports": {"http": self.c_http.value(), "https": self.c_https.value()},
                    "mode": self.c_mode.currentData(), "server_name": self.c_server.text().strip(),
                    "domain": self.c_domain.text().strip(), "https": self.c_tls.currentData()}, "Configuración")
            self.refresh()

    def _toggle_autostart(self, checked):
        run_op(self, ["autostart", "--instance", self.iid, "on" if checked else "off"], title_text="Inicio automático")
        self.refresh()

    def _export_ca(self):
        path, _ = QFileDialog.getSaveFileName(self, "Guardar certificado raíz", str(Path.home() / "bk-labstock-raiz.crt"),
                                              "Certificado (*.crt)")
        if not path:
            return

        def got(res):
            pem = (res.get("data") or {}).get("pem", "")
            if res.get("ok") and pem:
                Path(path).write_text(pem, encoding="utf-8")
                QMessageBox.information(self, "Certificado", f"Guardado en {path}. Instálelo como «entidad raíz de "
                                                             "confianza» en cada computador cliente (ver manual).")
            else:
                QMessageBox.warning(self, "Certificado", "Esta instancia no usa HTTPS con certificado interno, o el "
                                                         "servicio web está detenido.")
        self._q(["ca", "--instance", self.iid], callback=got)

    # ------------------------------------------------------------------ Registros
    def _logs(self, lay):
        lay.addLayout(title("Registros", "Registros técnicos sin contraseñas ni claves."))
        row = QHBoxLayout()
        self.log_service = QComboBox()
        self.log_service.addItem("Todos los servicios", "")
        for s in ("backend", "worker", "web", "db", "redis"):
            self.log_service.addItem(s, s)
        load = QPushButton("Mostrar")
        load.clicked.connect(self._load_logs)
        folder = QPushButton("Abrir carpeta de registros")
        folder.clicked.connect(lambda: open_path(Path(self.status.get("root", ".")) / "logs"))
        row.addWidget(self.log_service)
        row.addWidget(load)
        row.addWidget(folder)
        row.addStretch()
        lay.addLayout(row)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        lay.addWidget(self.log_view, 1)

    def _load_logs(self):
        args = ["logs", "--instance", self.iid, "--tail", "400"]
        if self.log_service.currentData():
            args += ["--service", self.log_service.currentData()]
        self._q(args, callback=lambda res: self.log_view.setPlainText((res.get("data") or {}).get("text", "")))

    # ------------------------------------------------------------------ nueva instancia
    def _new_instance(self):
        self.window().show_wizard()

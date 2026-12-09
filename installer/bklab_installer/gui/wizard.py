"""Asistente gráfico de instalación en 14 etapas (sección 6)."""
import re
import sys
import zoneinfo

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QRadioButton, QSpinBox,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget,
                               QHeaderView, QAbstractItemView)

from .. import MANAGER_NAME, PRODUCT, _version
from ..engine import deps, system
from ..engine.paths import IS_LINUX, IS_MAC, IS_WINDOWS, default_data_dir, default_install_dir, offline_bundle_candidates
from . import theme
from .runner import EngineRunner
from .widgets import ErrorDialog, ProgressPanel, badge, card, muted, open_url, title

STAGES = ["Bienvenida", "Detección del sistema", "Requisitos", "Tipo de instalación", "Carpeta de destino",
          "Red", "Laboratorio", "Administrador", "Almacenamiento", "Respaldos", "Resumen", "Instalación",
          "Verificación", "Finalización"]

HELP = {
    0: "El asistente instala BK-LabStock y todo lo que necesita. No tiene que escribir comandos. Puede volver "
       "atrás en cualquier momento antes de iniciar la instalación.",
    1: "Se revisa el equipo: sistema operativo, memoria, disco, permisos, Docker y red. No se modifica nada.",
    2: "«Requiere instalación» significa que el asistente lo instalará por usted, con su autorización. "
       "«No compatible» impide continuar.",
    3: "Rápida usa los valores recomendados. Servidor permite el acceso desde otros computadores de la red local. "
       "Local limita el acceso a este computador. Demostración crea una instancia separada con datos ficticios.",
    4: "Los archivos del programa y los datos del laboratorio se guardan en carpetas separadas: las actualizaciones "
       "nunca reemplazan los datos.",
    5: "La base de datos nunca se expone a la red: solo la interfaz web. HTTPS con «certificado interno» requiere "
       "instalar el certificado raíz en los computadores clientes (vea el manual).",
    6: "Estos datos aparecen en la aplicación y en los documentos. Puede cambiarlos después en Configuración.",
    7: "No existen contraseñas predeterminadas. Use al menos 10 caracteres, no solo números ni palabras comunes.",
    8: "La base de datos y los adjuntos se guardan en volúmenes de Docker propios de esta instalación; los respaldos, "
       "registros y certificados en la carpeta de datos.",
    9: "Los respaldos programados incluyen base de datos y adjuntos, con huella SHA-256. La frase de cifrado es "
       "opcional: guárdela fuera del equipo, sin ella no se pueden recuperar los respaldos cifrados.",
    10: "Revise los datos. Al pulsar «Instalar» comenzará la instalación real.",
    11: "Cada paso se ejecuta realmente; la barra avanza solo cuando un paso termina.",
    12: "Antes de informar éxito se comprueban todos los servicios esenciales.",
    13: "BK-LabStock Manager permite iniciar, detener, respaldar, actualizar, reparar y desinstalar.",
}


def lineedit(text="", placeholder=""):
    w = QLineEdit(text)
    w.setPlaceholderText(placeholder)
    return w


class Wizard(QWidget):
    done = Signal(dict)

    def __init__(self, parent=None, resume=None):
        super().__init__(parent)
        self.cfg = {}
        self.detect = None
        self.result = None
        self.runner = EngineRunner(self)
        self.resume = resume
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        body = QHBoxLayout()
        side = QWidget()
        side.setObjectName("Side")
        side.setFixedWidth(230)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 16, 12, 16)
        self.stage_labels = []
        for i, s in enumerate(STAGES):
            l = QLabel(f"{i + 1:>2}. {s}")
            self.stage_labels.append(l)
            sl.addWidget(l)
        sl.addStretch()
        body.addWidget(side)
        self.stack = QStackedWidget()
        content = QVBoxLayout()
        content.setContentsMargins(22, 18, 22, 12)
        content.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        self.help_btn = QPushButton("Ayuda")
        self.cancel_btn = QPushButton("Cancelar")
        self.back_btn = QPushButton("← Atrás")
        self.next_btn = QPushButton("Siguiente →")
        self.next_btn.setObjectName("Primary")
        nav.addWidget(self.help_btn)
        nav.addStretch()
        nav.addWidget(self.cancel_btn)
        nav.addWidget(self.back_btn)
        nav.addWidget(self.next_btn)
        content.addLayout(nav)
        cw = QWidget()
        cw.setLayout(content)
        body.addWidget(cw, 1)
        root.addLayout(body)
        self.pages = [self._welcome(), self._detection(), self._requirements(), self._type(), self._folders(),
                      self._network(), self._lab(), self._admin(), self._storage(), self._backups(), self._summary(),
                      self._installing(), self._verification(), self._finish()]
        for p in self.pages:
            self.stack.addWidget(p)
        self.help_btn.clicked.connect(lambda: QMessageBox.information(self, "Ayuda", HELP.get(self.stack.currentIndex(), "")))
        self.back_btn.clicked.connect(self.back)
        self.next_btn.clicked.connect(self.next)
        self.cancel_btn.clicked.connect(self.cancel)
        self.runner.event.connect(self._on_event)
        self.runner.finished.connect(self._on_finished)
        self.go(0)
        self._try_resume()

    # ------------------------------------------------------------------ reanudación tras un reinicio
    def _try_resume(self):
        """Si una instalación quedó esperando un reinicio, se recuperan las opciones ya elegidas y se continúa
        desde la cuenta del administrador (la contraseña nunca se guarda en disco: se pide otra vez)."""
        from ..engine import install as engine_install

        try:
            pending = engine_install.load_pending()
            if pending or self.resume:
                deps.clear_resume()
        except Exception:
            pending = None
        if not pending:
            self.resume = False if self.resume and not pending else self.resume
            return
        try:
            self._apply_cfg(pending)
        except Exception:
            return  # opciones ilegibles: el asistente empieza normalmente
        self.cfg = dict(pending)
        self.resume = True
        self.resume_note.setText("Instalación reanudada después del reinicio. Sus opciones se conservaron. "
                                 "Por seguridad la contraseña no se guardó: escríbala de nuevo y pulse «Siguiente» "
                                 "hasta «Instalar»; la instalación continuará desde donde quedó.")
        self.resume_note.setVisible(True)
        self._run_detect()
        self.go(7)

    def _apply_cfg(self, c):
        def combo_data(combo, value):
            i = combo.findData(value)
            if i >= 0:
                combo.setCurrentIndex(i)

        t = c.get("install_type", "quick")
        for b in self.type_group.buttons():
            b.setChecked(b.property("key") == t)
        self.install_dir.setText(c.get("install_dir") or self.install_dir.text())
        self.data_dir.setText(c.get("data_dir") or self.data_dir.text())
        self.backup_dir.setText(c.get("backup_dir") or "")
        self.instance_id.setText(c.get("instance_id") or "produccion")
        self.instance_name.setText(c.get("name") or self.instance_name.text())
        ports = c.get("ports") or {}
        self.http_port.setValue(int(ports.get("http") or 8080))
        self.https_port.setValue(int(ports.get("https") or 8443))
        self.mode_buttons.get(c.get("mode"), self.mode_buttons["network"]).setChecked(True)
        self.server_name.setText(c.get("server_name") or "")
        self.domain.setText(c.get("domain") or "")
        combo_data(self.https, c.get("https") or "off")
        self.autostart.setChecked(bool(c.get("autostart")))
        self.firewall.setChecked(bool(c.get("open_firewall")))
        self.license_box.setChecked(bool(c.get("accept_docker_license")))
        self.demo_data.setChecked(bool(c.get("demo_data")))
        lab = c.get("lab") or {}
        self.lab_name.setText(lab.get("lab_name") or "")
        self.institution.setText(lab.get("institution_name") or "")
        combo_data(self.country, lab.get("country") or "CL")
        combo_data(self.language, lab.get("language") or "es")
        if lab.get("timezone"):
            self.timezone.setCurrentText(lab["timezone"])
        if lab.get("main_currency"):
            self.currency.setCurrentText(lab["main_currency"])
        self.secondary.setText(", ".join(lab.get("secondary_currencies") or []))
        if lab.get("date_format"):
            self.date_format.setCurrentText(lab["date_format"])
        combo_data(self.time_format, lab.get("time_format") or "24h")
        adm = c.get("admin") or {}
        self.adm_user.setText(adm.get("username") or "")
        self.adm_email.setText(adm.get("email") or "")
        self.adm_first.setText(adm.get("first_name") or "")
        self.adm_last.setText(adm.get("last_name") or "")
        bk = c.get("backups") or {}
        self.bk_enabled.setChecked(bool(bk.get("enabled")))
        combo_data(self.bk_freq, bk.get("frequency") or "daily")
        self.bk_hour.setValue(int(bk.get("hour") if bk.get("hour") is not None else 1))
        self.bk_ret.setValue(int(bk.get("retention_days") or 30))
        custom = t == "custom"
        for wdg in (self.data_dir, self.backup_dir, self.instance_id, self.data_btn, self.backup_btn):
            wdg.setEnabled(custom)

    # ------------------------------------------------------------------ navegación
    def go(self, i):
        self.stack.setCurrentIndex(i)
        c = theme.colors()
        for j, l in enumerate(self.stage_labels):
            style = (f"color:{c['accent']}; font-weight:700;" if j == i else
                     f"color:{c['text']};" if j < i else f"color:{c['muted']};")
            l.setStyleSheet(style + "padding:3px 4px;")
        self.back_btn.setEnabled(0 < i < 11)
        self.next_btn.setText("Instalar" if i == 10 else "Finalizar" if i == 13 else "Siguiente →")
        self.next_btn.setEnabled(i not in (11,) and not (i == 2 and self._blocked()))
        self.cancel_btn.setEnabled(i != 13)
        enter = getattr(self, f"_enter_{i}", None)
        if enter:
            enter()

    def next(self):
        i = self.stack.currentIndex()
        check = getattr(self, f"_leave_{i}", None)
        if check and not check():
            return
        if i == 10:
            self.go(11)
            self._start_install()
            return
        if i == 13:
            self.done.emit(self.result or {})
            return
        self.go(i + 1)

    def back(self):
        self.go(max(0, self.stack.currentIndex() - 1))

    def cancel(self):
        if self.runner.running():
            if QMessageBox.question(self, "Cancelar instalación",
                                    "¿Detener la instalación? Lo realizado queda registrado y podrá continuar "
                                    "o reparar después desde BK-LabStock Manager.") == QMessageBox.Yes:
                self.runner.cancel()
            return
        if QMessageBox.question(self, "Salir", "¿Salir del asistente? No se instalará nada.") == QMessageBox.Yes:
            self.window().close()

    # ------------------------------------------------------------------ 1. bienvenida
    def _welcome(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        top = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(theme.logo_pixmap(72))
        top.addWidget(logo)
        top.addLayout(title(f"Bienvenido al instalador de {PRODUCT}", f"Versión {_version()} · Inventario de reactivos "
                                                                     "e insumos de laboratorio clínico"))
        top.addStretch()
        lay.addLayout(top)
        lay.addWidget(card(muted(
            "Este asistente instalará BK-LabStock en este computador en unos pocos pasos:\n\n"
            "• Revisará el equipo y le dirá qué falta.\n"
            "• Instalará automáticamente lo necesario (Docker), siempre pidiendo su autorización.\n"
            "• Configurará la red, el laboratorio y la cuenta del administrador.\n"
            "• Iniciará la aplicación y comprobará que funcione antes de terminar.\n\n"
            "No necesita conocimientos técnicos ni escribir comandos. Sus datos se guardan separados del programa "
            "y nunca se eliminan sin su confirmación expresa.")))
        row = QHBoxLayout()
        row.addWidget(QLabel("Apariencia:"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["Claro", "Oscuro"])
        self.theme_combo.currentIndexChanged.connect(
            lambda i: (theme.apply(self.window().app, "dark" if i else "light"), self.go(self.stack.currentIndex())))
        row.addWidget(self.theme_combo)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()
        return w

    # ------------------------------------------------------------------ 2. detección
    def _detection(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Detección del sistema", "Información del equipo detectada automáticamente."))
        self.sysinfo = QTableWidget(0, 2)
        self.sysinfo.horizontalHeader().setVisible(False)
        self.sysinfo.verticalHeader().setVisible(False)
        self.sysinfo.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.sysinfo.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.sysinfo)
        self.detect_status = muted("Analizando el equipo…")
        lay.addWidget(self.detect_status)
        return w

    def _enter_1(self):
        if self.detect is None:
            self.next_btn.setEnabled(False)
            self._run_detect()

    def _run_detect(self):
        self.detect_runner = EngineRunner(self)
        self.detect_runner.finished.connect(self._detected)
        http = int(self.cfg.get("ports", {}).get("http", 8080))
        https = int(self.cfg.get("ports", {}).get("https", 8443))
        self.detect_runner.start(["detect", "--ports", f"{http},{https}"], privileged=False)

    def _detected(self, res):
        if not res.get("ok"):
            ErrorDialog(res.get("error", {}), self).exec()
            return
        self.detect = d = res["data"]
        osi = d["os"]
        rows = [("Sistema operativo", osi.get("name")), ("Versión", osi.get("version_id") or osi.get("release")),
                ("Arquitectura", osi.get("arch")), ("Memoria RAM", f"{d['ram_gb']} GB"),
                ("Procesadores", str(d["cpus"])), ("Espacio libre", f"{d['disk_free_gb']} GB"),
                ("Permisos de administrador", "Sí" if d["admin"] else "Se solicitarán al instalar"),
                ("Conexión a Internet", {True: "Disponible", False: "Sin conexión", None: "—"}[d["internet"]]),
                ("Dirección IP local", d["ip"]),
                ("Interfaces de red", ", ".join(f"{i['name']} ({i['ipv4']})" for i in d["interfaces"]) or "—"),
                ("Docker", d["docker"].get("server") or ("instalado, detenido" if d["docker"]["installed"] else "no instalado")),
                ("Docker Compose", d["docker"].get("compose") or "—")]
        if osi.get("package_manager"):
            rows.append(("Gestor de paquetes", osi["package_manager"]))
        if d.get("wsl") is not None:
            rows.append(("WSL2", "instalado" if d["wsl"].get("installed") else "no instalado"))
        rows.append(("Instalaciones anteriores", ", ".join(i["name"] for i in d["installations"]) or "ninguna"))
        self.sysinfo.setRowCount(len(rows))
        for r, (k, v) in enumerate(rows):
            self.sysinfo.setItem(r, 0, QTableWidgetItem(k))
            self.sysinfo.setItem(r, 1, QTableWidgetItem(str(v)))
        self.sysinfo.resizeColumnToContents(0)
        self.detect_status.setText("Detección completa." + (" Se encontró una instalación existente: al terminar "
                                                            "se abrirá el menú de mantenimiento." if d["installations"] else ""))
        self.next_btn.setEnabled(True)
        self._fill_requirements()

    # ------------------------------------------------------------------ 3. requisitos
    def _requirements(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Comprobación de requisitos", "Estado de cada requisito y lo que hará el instalador."))
        self.reqs = QTableWidget(0, 3)
        self.reqs.setHorizontalHeaderLabels(["Requisito", "Estado", "Detalle"])
        self.reqs.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.reqs.verticalHeader().setVisible(False)
        self.reqs.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.reqs.setWordWrap(True)
        lay.addWidget(self.reqs, 1)
        self.license_box = QCheckBox("Acepto el contrato de licencia de Docker Desktop en nombre de mi organización")
        self.license_text = muted(deps.DOCKER_DESKTOP_LICENSE)
        self.license_box.toggled.connect(lambda _: self.next_btn.setEnabled(not self._blocked()))
        lay.addWidget(self.license_text)
        lay.addWidget(self.license_box)
        self.block_msg = QLabel("")
        self.block_msg.setWordWrap(True)
        self.block_msg.setStyleSheet("color:#b91c1c; font-weight:600;")
        lay.addWidget(self.block_msg)
        return w

    def _needs_desktop_license(self):
        return bool(self.detect) and (IS_WINDOWS or IS_MAC) and not self.detect["docker"]["installed"]

    def _blocked(self):
        if not self.detect:
            return True
        if self.detect["blocking"]:
            return True
        return self._needs_desktop_license() and not self.license_box.isChecked()

    def _fill_requirements(self):
        d = self.detect
        reqs = d["requirements"]
        self.reqs.setRowCount(len(reqs))
        for r, req in enumerate(reqs):
            self.reqs.setItem(r, 0, QTableWidgetItem(req["label"]))
            self.reqs.setCellWidget(r, 1, badge(req["status_label"], req["status"]))
            self.reqs.setItem(r, 2, QTableWidgetItem(req["detail"]))
        self.reqs.resizeColumnsToContents()
        self.reqs.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.reqs.resizeRowsToContents()
        need = self._needs_desktop_license()
        self.license_box.setVisible(need)
        self.license_text.setVisible(need)
        if d["blocking"]:
            self.block_msg.setText("No es posible continuar: " + "; ".join(r["label"] for r in d["blocking"]) +
                                   ". Revise el detalle y la sección «Requisitos mínimos» del manual.")
        else:
            self.block_msg.setText("")

    def _enter_2(self):
        self.next_btn.setEnabled(not self._blocked())

    # ------------------------------------------------------------------ 4. tipo
    def _type(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Tipo de instalación"))
        self.type_group = QButtonGroup(self)
        options = [("quick", "Instalación rápida (recomendada)", "Valores recomendados; solo se piden los datos esenciales. "
                                                                 "Accesible desde la red local."),
                   ("custom", "Instalación personalizada", "Elija carpetas, puertos, nombre del servidor, red, HTTPS, "
                                                          "inicio automático y respaldos."),
                   ("server", "Instalación de servidor", "Varios computadores de la red local acceden con el navegador; "
                                                        "configura el firewall (con su autorización) y el inicio automático."),
                   ("local", "Instalación local", "Solo se usa desde este computador; no es accesible desde la red."),
                   ("demo", "Instalación de demostración", "Instancia de prueba con datos ficticios, totalmente separada "
                                                           "de producción (otros puertos, base de datos y volúmenes).")]
        for i, (key, label, desc) in enumerate(options):
            rb = QRadioButton(label)
            rb.setProperty("key", key)
            rb.setStyleSheet("font-weight:600;")
            if i == 0:
                rb.setChecked(True)
            self.type_group.addButton(rb)
            lay.addWidget(rb)
            d = muted(desc)
            d.setContentsMargins(26, 0, 0, 8)
            lay.addWidget(d)
        lay.addStretch()
        return w

    def _leave_3(self):
        t = self.type_group.checkedButton().property("key")
        self.cfg["install_type"] = t
        defaults = {"quick": ("network", True), "custom": ("network", True), "server": ("network", True),
                    "local": ("local", True), "demo": ("local", False)}[t]
        self.mode_buttons[defaults[0]].setChecked(True)
        self.autostart.setChecked(defaults[1])
        self.firewall.setChecked(t == "server")
        if t == "demo":
            self.http_port.setValue(8090)
            self.https_port.setValue(8453)
            self.instance_id.setText("demo")
            self.instance_name.setText("BK-LabStock Demostración")
        self.demo_data.setChecked(t == "demo")
        custom = t == "custom"
        for wdg in (self.data_dir, self.backup_dir, self.instance_id, self.instance_name, self.data_btn, self.backup_btn):
            wdg.setEnabled(custom or wdg in (self.instance_name,))
        return True

    # ------------------------------------------------------------------ 5. carpetas
    def _folders(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Carpeta de destino", "Programa y datos se guardan por separado."))
        form = QFormLayout()
        self.install_dir = lineedit(str(default_install_dir()))
        self.data_dir = lineedit(str(default_data_dir()))
        self.backup_dir = lineedit("", "Predeterminada: <datos>/instances/<instancia>/backups")
        self.instance_id = lineedit("produccion")
        self.instance_name = lineedit("BK-LabStock Producción")

        def browse(edit):
            path = QFileDialog.getExistingDirectory(self, "Elegir carpeta", edit.text() or "/")
            if path:
                edit.setText(path)

        def row(edit):
            h = QHBoxLayout()
            h.addWidget(edit, 1)
            b = QPushButton("Examinar…")
            b.clicked.connect(lambda: browse(edit))
            h.addWidget(b)
            return h, b

        r1, _ = row(self.install_dir)
        r2, self.data_btn = row(self.data_dir)
        r3, self.backup_btn = row(self.backup_dir)
        form.addRow("Carpeta del programa:", r1)
        form.addRow("Carpeta de datos:", r2)
        form.addRow("Carpeta de respaldos:", r3)
        form.addRow("Identificador de la instancia:", self.instance_id)
        form.addRow("Nombre visible:", self.instance_name)
        lay.addLayout(form)
        self.space = muted("")
        lay.addWidget(self.space)
        lay.addWidget(card(muted("Estructura: programa (Manager y paquete) en la carpeta del programa; en la carpeta de "
                                 "datos: configuración protegida, respaldos, registros, certificados y archivos temporales. "
                                 "La base de datos y los adjuntos quedan en volúmenes de Docker con el nombre de la instancia.")))
        lay.addStretch()
        self.data_dir.textChanged.connect(self._update_space)
        return w

    def _update_space(self):
        self.space.setText(f"Espacio libre en la carpeta de datos: {system.disk_free_gb(self.data_dir.text() or '/')} GB "
                           f"(mínimo {system.MIN_DISK_GB} GB).")

    def _enter_4(self):
        self._update_space()

    def _leave_4(self):
        from ..engine.errors import EngineError
        from ..engine.paths import validate_dir, validate_instance_id

        try:
            validate_dir(self.install_dir.text(), label="carpeta del programa")
            validate_dir(self.data_dir.text(), label="carpeta de datos")
            if self.backup_dir.text().strip():
                validate_dir(self.backup_dir.text(), label="carpeta de respaldos")
            validate_instance_id(self.instance_id.text().strip())
        except EngineError as exc:
            QMessageBox.warning(self, "Revise las carpetas", exc.message + ("\n" + exc.solution if exc.solution else ""))
            return False
        if any(i["id"] == self.instance_id.text().strip() for i in (self.detect or {}).get("installations", [])):
            QMessageBox.warning(self, "Instancia existente", "Ya existe una instancia con ese identificador. No se "
                                "sobrescribe: use BK-LabStock Manager para mantenerla, o elija otro identificador.")
            return False
        return True

    # ------------------------------------------------------------------ 6. red
    def _network(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Configuración de red"))
        box = QGroupBox("Acceso")
        bl = QVBoxLayout(box)
        self.mode_buttons = {}
        for key, label in (("local", "Solo desde este computador"), ("network", "Desde la red local (otros computadores)"),
                           ("domain", "Mediante un nombre de dominio configurado")):
            rb = QRadioButton(label)
            self.mode_buttons[key] = rb
            bl.addWidget(rb)
        self.mode_buttons["network"].setChecked(True)
        lay.addWidget(box)
        form = QFormLayout()
        self.server_name = lineedit("", "p. ej. inventario")
        self.domain = lineedit("", "p. ej. inventario.bklab.test")
        self.http_port = QSpinBox()
        self.http_port.setRange(1, 65535)
        self.http_port.setValue(8080)
        self.https_port = QSpinBox()
        self.https_port.setRange(1, 65535)
        self.https_port.setValue(8443)
        self.port_state = QLabel("")
        suggest = QPushButton("Comprobar y sugerir")
        suggest.clicked.connect(self._check_ports)
        prow = QHBoxLayout()
        prow.addWidget(QLabel("HTTP"))
        prow.addWidget(self.http_port)
        prow.addWidget(QLabel("HTTPS"))
        prow.addWidget(self.https_port)
        prow.addWidget(suggest)
        prow.addWidget(self.port_state, 1)
        self.https = QComboBox()
        self.https.addItem("Sin HTTPS (red local de confianza)", "off")
        self.https.addItem("HTTPS con certificado interno generado automáticamente", "internal")
        self.https.addItem("HTTPS con certificados de la institución (cert.pem y key.pem)", "files")
        self.firewall = QCheckBox("Autorizo crear una regla de firewall para el puerto web (solo red privada/dominio)")
        self.autostart = QCheckBox("Iniciar BK-LabStock automáticamente al encender el computador")
        self.autostart.setChecked(True)
        form.addRow("Nombre del servidor:", self.server_name)
        form.addRow("Dominio:", self.domain)
        form.addRow("Puertos:", prow)
        form.addRow("Seguridad:", self.https)
        lay.addLayout(form)
        lay.addWidget(self.firewall)
        lay.addWidget(self.autostart)
        note = ("Nota: con Docker Desktop, el inicio automático ocurre después de que un usuario inicia sesión en "
                "Windows; no funciona antes del inicio de sesión." if IS_WINDOWS else
                "La base de datos y Redis nunca se exponen a la red. No se abre el acceso desde Internet.")
        lay.addWidget(muted(note))
        lay.addStretch()
        return w

    def _check_ports(self):
        msgs = []
        for spin in (self.http_port, self.https_port):
            if not system.port_free(spin.value()):
                alt = system.suggest_port(spin.value() + 1, avoid=(self.http_port.value(), self.https_port.value()))
                msgs.append(f"{spin.value()} ocupado → se propone {alt}")
                if alt:
                    spin.setValue(alt)
        self.port_state.setText("; ".join(msgs) if msgs else "Puertos disponibles ✔")

    def _enter_5(self):
        self._check_ports()

    def _leave_5(self):
        mode = next(k for k, b in self.mode_buttons.items() if b.isChecked())
        if mode == "domain" and not self.domain.text().strip():
            QMessageBox.warning(self, "Red", "Indique el nombre de dominio.")
            return False
        for v in (self.server_name.text(), self.domain.text()):
            if v and not re.fullmatch(r"[A-Za-z0-9.-]+", v):
                QMessageBox.warning(self, "Red", f"Nombre no válido: {v}")
                return False
        if self.http_port.value() == self.https_port.value():
            QMessageBox.warning(self, "Red", "Los puertos HTTP y HTTPS deben ser distintos.")
            return False
        return True

    # ------------------------------------------------------------------ 7. laboratorio
    def _lab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Configuración inicial del laboratorio", "Valores recomendados para Chile; modificables "
                                                                     "después en la aplicación."))
        form = QFormLayout()
        self.lab_name = lineedit("", "Laboratorio Clínico …")
        self.institution = lineedit("", "Institución")
        self.country = QComboBox()
        for code, name in (("CL", "Chile"), ("AR", "Argentina"), ("PE", "Perú"), ("CO", "Colombia"), ("MX", "México"),
                           ("ES", "España"), ("UY", "Uruguay"), ("EC", "Ecuador"), ("BO", "Bolivia"), ("PY", "Paraguay")):
            self.country.addItem(name, code)
        self.language = QComboBox()
        self.language.addItem("Español (Chile)", "es")
        self.timezone = QComboBox()
        zones = sorted(z for z in zoneinfo.available_timezones() if z.startswith("America/") or z.startswith("Europe/"))
        self.timezone.addItems(zones or ["America/Santiago"])
        self.timezone.setCurrentText("America/Santiago")
        self.currency = QComboBox()
        self.currency.addItems(["CLP", "USD", "EUR", "ARS", "PEN", "COP", "MXN", "UF"])
        self.secondary = lineedit("USD, EUR")
        self.date_format = QComboBox()
        self.date_format.addItems(["DD-MM-YYYY", "DD/MM/YYYY", "YYYY-MM-DD"])
        self.time_format = QComboBox()
        self.time_format.addItem("24 horas", "24h")
        self.time_format.addItem("12 horas (a. m./p. m.)", "12h")
        form.addRow("Nombre del laboratorio *:", self.lab_name)
        form.addRow("Institución:", self.institution)
        form.addRow("País:", self.country)
        form.addRow("Idioma:", self.language)
        form.addRow("Zona horaria:", self.timezone)
        form.addRow("Moneda principal:", self.currency)
        form.addRow("Monedas adicionales:", self.secondary)
        form.addRow("Formato de fecha:", self.date_format)
        form.addRow("Formato de hora:", self.time_format)
        lay.addLayout(form)
        lay.addStretch()
        return w

    def _leave_6(self):
        if not self.lab_name.text().strip():
            QMessageBox.warning(self, "Laboratorio", "Indique el nombre del laboratorio.")
            return False
        return True

    # ------------------------------------------------------------------ 8. administrador
    def _admin(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Usuario administrador", "Cuenta con acceso total. No hay contraseñas predeterminadas."))
        form = QFormLayout()
        self.adm_first = lineedit()
        self.adm_last = lineedit()
        self.adm_user = lineedit("", "p. ej. jefatura")
        self.adm_email = lineedit("", "correo@institucion.cl")
        self.adm_pass = lineedit()
        self.adm_pass.setEchoMode(QLineEdit.Password)
        self.adm_pass2 = lineedit()
        self.adm_pass2.setEchoMode(QLineEdit.Password)
        self.pass_hint = muted("")
        self.resume_note = QLabel("")
        self.resume_note.setWordWrap(True)
        self.resume_note.setStyleSheet("font-weight:600; padding:8px 0;")
        self.resume_note.setVisible(False)
        lay.addWidget(self.resume_note)
        self.adm_pass.textChanged.connect(self._pass_hint)
        form.addRow("Nombre:", self.adm_first)
        form.addRow("Apellidos:", self.adm_last)
        form.addRow("Nombre de usuario *:", self.adm_user)
        form.addRow("Correo electrónico *:", self.adm_email)
        form.addRow("Contraseña *:", self.adm_pass)
        form.addRow("Repita la contraseña *:", self.adm_pass2)
        lay.addLayout(form)
        lay.addWidget(self.pass_hint)
        lay.addStretch()
        return w

    def _pass_problems(self):
        p = self.adm_pass.text()
        problems = []
        if len(p) < 10:
            problems.append("al menos 10 caracteres")
        if p.isdigit():
            problems.append("no solo números")
        if p and p.lower() in (self.adm_user.text().lower(), "password1234", "contraseña123", "1234567890"):
            problems.append("no use datos evidentes")
        return problems

    def _pass_hint(self):
        probs = self._pass_problems()
        self.pass_hint.setText("Requisitos pendientes: " + ", ".join(probs) if probs else "Contraseña aceptable ✔")

    def _leave_7(self):
        if not re.fullmatch(r"[\w.@+-]{3,150}", self.adm_user.text().strip()):
            QMessageBox.warning(self, "Administrador", "Nombre de usuario no válido (mínimo 3 caracteres, sin espacios).")
            return False
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", self.adm_email.text().strip()):
            QMessageBox.warning(self, "Administrador", "Correo electrónico no válido.")
            return False
        if self._pass_problems():
            QMessageBox.warning(self, "Administrador", "La contraseña necesita: " + ", ".join(self._pass_problems()))
            return False
        if self.adm_pass.text() != self.adm_pass2.text():
            QMessageBox.warning(self, "Administrador", "Las contraseñas no coinciden.")
            return False
        return True

    # ------------------------------------------------------------------ 9. almacenamiento
    def _storage(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Configuración de almacenamiento"))
        self.storage_text = QTextBrowser()
        lay.addWidget(self.storage_text, 1)
        self.demo_data = QCheckBox("Cargar datos ficticios de demostración")
        lay.addWidget(self.demo_data)
        self.offline_label = muted("")
        lay.addWidget(self.offline_label)
        return w

    def _enter_8(self):
        iid = self.instance_id.text().strip()
        data = self.data_dir.text().strip()
        sep = "\\" if IS_WINDOWS else "/"
        root = f"{data}{sep}instances{sep}{iid}"
        self.storage_text.setHtml(
            f"<p><b>Carpeta de la instancia:</b> {root}</p><ul>"
            f"<li><b>Configuración</b> (permisos restringidos): {root}{sep}config</li>"
            f"<li><b>Respaldos:</b> {self.backup_dir.text().strip() or root + sep + 'backups'}</li>"
            f"<li><b>Registros:</b> {root}{sep}logs</li><li><b>Certificados:</b> {root}{sep}certs</li>"
            f"<li><b>Temporales:</b> {root}{sep}tmp</li>"
            f"<li><b>Respaldos de seguridad</b> (previos a operaciones destructivas): {data}{sep}safety-backups{sep}{iid}</li>"
            f"<li><b>Base de datos:</b> volumen Docker <code>bklabstock-{iid}_db_data</code></li>"
            f"<li><b>Documentos adjuntos:</b> volumen Docker <code>bklabstock-{iid}_media_data</code></li>"
            f"<li><b>Programa y scripts de administración:</b> {self.install_dir.text().strip()}</li></ul>"
            "<p>Las actualizaciones reemplazan solo el programa; nunca los datos.</p>")
        bundles = offline_bundle_candidates()
        self.offline_label.setText(("Paquete sin conexión detectado: " + bundles[0].name + " (se verificará su SHA-256).")
                                   if bundles else "Modalidad en línea: las imágenes se construirán descargando "
                                                   "componentes oficiales (requiere Internet).")

    # ------------------------------------------------------------------ 10. respaldos
    def _backups(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Configuración de respaldos"))
        self.bk_enabled = QCheckBox("Programar respaldos automáticos completos (base de datos + adjuntos)")
        self.bk_enabled.setChecked(True)
        form = QFormLayout()
        self.bk_freq = QComboBox()
        self.bk_freq.addItem("Diario", "daily")
        self.bk_freq.addItem("Semanal (domingo)", "weekly")
        self.bk_hour = QSpinBox()
        self.bk_hour.setRange(0, 23)
        self.bk_hour.setValue(1)
        self.bk_ret = QSpinBox()
        self.bk_ret.setRange(1, 3650)
        self.bk_ret.setValue(30)
        self.bk_pass = lineedit("", "Opcional, mínimo 16 caracteres")
        self.bk_pass.setEchoMode(QLineEdit.Password)
        self.bk_pass2 = lineedit()
        self.bk_pass2.setEchoMode(QLineEdit.Password)
        form.addRow("Frecuencia:", self.bk_freq)
        form.addRow("Hora:", self.bk_hour)
        form.addRow("Conservar (días):", self.bk_ret)
        form.addRow("Frase de cifrado:", self.bk_pass)
        form.addRow("Repita la frase:", self.bk_pass2)
        lay.addWidget(self.bk_enabled)
        lay.addLayout(form)
        lay.addWidget(muted("Además, la aplicación mantiene su respaldo diario de la base de datos (configurable en "
                            "Configuración → Respaldos dentro de BK-LabStock)."))
        lay.addStretch()
        return w

    def _leave_9(self):
        if self.bk_pass.text() and len(self.bk_pass.text()) < 16:
            QMessageBox.warning(self, "Respaldos", "La frase de cifrado debe tener al menos 16 caracteres.")
            return False
        if self.bk_pass.text() != self.bk_pass2.text():
            QMessageBox.warning(self, "Respaldos", "Las frases de cifrado no coinciden.")
            return False
        self._build_cfg()
        return True

    # ------------------------------------------------------------------ 11. resumen
    def _summary(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Resumen de instalación", "Revise antes de instalar."))
        self.summary = QTextBrowser()
        lay.addWidget(self.summary, 1)
        return w

    def _build_cfg(self):
        mode = next(k for k, b in self.mode_buttons.items() if b.isChecked())
        secondary = [s.strip().upper() for s in self.secondary.text().split(",") if s.strip()]
        self.cfg.update({
            "instance_id": self.instance_id.text().strip(), "name": self.instance_name.text().strip(),
            "install_dir": self.install_dir.text().strip(), "data_dir": self.data_dir.text().strip(),
            "backup_dir": self.backup_dir.text().strip() or None,
            "ports": {"http": self.http_port.value(), "https": self.https_port.value()},
            "mode": mode, "server_name": self.server_name.text().strip(), "domain": self.domain.text().strip(),
            "https": self.https.currentData(), "autostart": self.autostart.isChecked(),
            "open_firewall": self.firewall.isChecked() and mode != "local",
            "accept_docker_license": self.license_box.isChecked(), "demo_data": self.demo_data.isChecked(),
            "lab": {"lab_name": self.lab_name.text().strip(), "institution_name": self.institution.text().strip(),
                    "country": self.country.currentData(), "language": self.language.currentData(),
                    "timezone": self.timezone.currentText(), "main_currency": self.currency.currentText(),
                    "secondary_currencies": secondary, "date_format": self.date_format.currentText(),
                    "time_format": self.time_format.currentData()},
            "admin": {"username": self.adm_user.text().strip(), "email": self.adm_email.text().strip(),
                      "first_name": self.adm_first.text().strip(), "last_name": self.adm_last.text().strip(),
                      "password": self.adm_pass.text()},
            "backups": {"enabled": self.bk_enabled.isChecked(), "frequency": self.bk_freq.currentData(),
                        "hour": self.bk_hour.value(), "retention_days": self.bk_ret.value(),
                        "passphrase": self.bk_pass.text() or None},
        })

    def _enter_10(self):
        c = self.cfg
        types = {"quick": "Rápida", "custom": "Personalizada", "server": "Servidor", "local": "Local", "demo": "Demostración"}
        modes = {"local": "solo este computador", "network": "red local", "domain": "dominio"}
        deps_needed = [r["label"] for r in (self.detect or {}).get("requirements", [])
                       if r["status"] in ("requiere_instalacion", "requiere_actualizacion")]
        rows = [("Tipo", types[c["install_type"]]), ("Instancia", f"{c['name']} ({c['instance_id']})"),
                ("Programa", c["install_dir"]), ("Datos", c["data_dir"]),
                ("Acceso", modes[c["mode"]]), ("Puertos", f"HTTP {c['ports']['http']} · HTTPS {c['ports']['https']}"),
                ("HTTPS", self.https.currentText()), ("Firewall", "se configurará" if c["open_firewall"] else "sin cambios"),
                ("Inicio automático", "sí" if c["autostart"] else "no"), ("Laboratorio", c["lab"]["lab_name"]),
                ("Zona horaria / moneda", f"{c['lab']['timezone']} · {c['lab']['main_currency']} "
                                          f"(+{', '.join(c['lab']['secondary_currencies'])})"),
                ("Administrador", f"{c['admin']['username']} <{c['admin']['email']}>"),
                ("Respaldos", (f"{self.bk_freq.currentText()} a las {c['backups']['hour']}:30, {c['backups']['retention_days']} días"
                               + (", cifrados" if c["backups"]["passphrase"] else "")) if c["backups"]["enabled"] else "solo el diario de la aplicación"),
                ("Datos de demostración", "sí" if c["demo_data"] else "no"),
                ("Dependencias a instalar", ", ".join(deps_needed) or "ninguna (se reutilizan)")]
        self.summary.setHtml("<table cellpadding='5'>" + "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in rows)
                             + "</table><p>Se generarán automáticamente credenciales internas seguras para la base de "
                               "datos y la aplicación.</p>")

    # ------------------------------------------------------------------ 12. instalación
    def _installing(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.progress = ProgressPanel()
        lay.addWidget(self.progress)
        return w

    def _start_install(self):
        self.next_btn.setEnabled(False)
        self.back_btn.setEnabled(False)
        args = ["install"] + (["--resume"] if self.resume else [])
        self.runner.start(args, params=self.cfg, privileged=True)

    def _on_event(self, ev):
        self.progress.handle(ev)

    def _on_finished(self, res):
        if res.get("ok"):
            self.result = res["data"]
            self.go(12)
            return
        err = res.get("error", {})
        if err.get("code") == "BKL-113":
            text = err.get("message", "") + "\n\n" + err.get("solution", "")
            if IS_WINDOWS:
                if QMessageBox.question(self, "Reinicio necesario", text + "\n\n¿Reiniciar el equipo ahora? "
                                        "Guarde antes su trabajo en otros programas.") == QMessageBox.Yes:
                    import subprocess

                    subprocess.Popen(["shutdown.exe", "/r", "/t", "10", "/c",
                                      "BK-LabStock: reinicio para continuar la instalación"], creationflags=0x08000000)
            else:
                QMessageBox.information(self, "Reinicio necesario", text)
            self.window().close()
            return
        dlg = ErrorDialog(err, self, can_repair=False, log_text=self.progress.log.toPlainText()[-6000:])
        dlg.exec()
        if dlg.choice == ErrorDialog.RETRY:
            self.resume = True
            self._start_install()
        else:
            self.cancel_btn.setEnabled(True)
            self.back_btn.setEnabled(True)
            self.progress.current.setText("Instalación detenida. Puede reintentar (continuará desde lo ya hecho) o "
                                          "volver atrás para cambiar la configuración.")
            self.next_btn.setText("Reintentar")
            self.next_btn.setEnabled(True)
            try:
                self.next_btn.clicked.disconnect()
            except RuntimeError:
                pass
            self.next_btn.clicked.connect(self._retry)

    def _retry(self):
        self.next_btn.clicked.disconnect()
        self.next_btn.clicked.connect(self.next)
        self.resume = True
        self._start_install()

    # ------------------------------------------------------------------ 13. verificación
    def _verification(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("Verificación de funcionamiento"))
        self.checks = QTableWidget(0, 3)
        self.checks.setHorizontalHeaderLabels(["Comprobación", "Resultado", "Detalle"])
        self.checks.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.checks.verticalHeader().setVisible(False)
        self.checks.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.checks)
        return w

    def _enter_12(self):
        checks = (self.result or {}).get("checks", [])
        self.checks.setRowCount(len(checks))
        for r, c in enumerate(checks):
            self.checks.setItem(r, 0, QTableWidgetItem(c["label"]))
            self.checks.setCellWidget(r, 1, badge("Correcto" if c["ok"] else "Falla", "ok" if c["ok"] else "falla"))
            self.checks.setItem(r, 2, QTableWidgetItem(c["detail"]))
        self.checks.resizeColumnsToContents()
        self.checks.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.next_btn.setEnabled(True)
        self.back_btn.setEnabled(False)

    # ------------------------------------------------------------------ 14. final
    def _finish(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addLayout(title("¡BK-LabStock está instalado!", "La instalación terminó y todos los servicios esenciales "
                                                            "funcionan."))
        self.urls = QVBoxLayout()
        box = QGroupBox("Direcciones de acceso")
        box.setLayout(self.urls)
        lay.addWidget(box)
        self.open_btn = QPushButton("Abrir BK-LabStock en el navegador")
        self.open_btn.setObjectName("Primary")
        lay.addWidget(self.open_btn)
        self.final_notes = muted("")
        lay.addWidget(self.final_notes)
        lay.addStretch()
        return w

    def _enter_13(self):
        urls = (self.result or {}).get("urls", [])
        while self.urls.count():
            self.urls.takeAt(0).widget().deleteLater()
        for u in urls:
            l = QLabel(f"<a href='{u}'>{u}</a>")
            l.setOpenExternalLinks(True)
            self.urls.addWidget(l)
        if urls:
            try:
                self.open_btn.clicked.disconnect()
            except RuntimeError:
                pass
            self.open_btn.clicked.connect(lambda: open_url(urls[0]))
        notes = ["Se crearon accesos directos: «Abrir BK-LabStock», «BK-LabStock Manager», manual y diagnóstico.",
                 f"Inicie sesión con el usuario «{self.cfg.get('admin', {}).get('username')}».",
                 "Use BK-LabStock Manager para iniciar, detener, respaldar, actualizar, reparar o desinstalar."]
        if self.cfg.get("https") == "internal":
            notes.append("HTTPS interno: instale el certificado raíz en cada computador cliente (Manager → "
                         "Configuración → Exportar certificado; ver manual).")
        if IS_WINDOWS and self.cfg.get("autostart"):
            notes.append("Recuerde: con Docker Desktop, BK-LabStock se inicia después de iniciar sesión en Windows.")
        self.final_notes.setText("\n".join("• " + n for n in notes))
        self.cfg.get("admin", {}).pop("password", None)

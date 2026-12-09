"""Capturas reales de la interfaz para los manuales.

Recorre el asistente con el motor real (detección real e instalación real de una instancia), luego abre
BK-LabStock Manager sobre esa instancia y guarda una imagen PNG por pantalla. No simula resultados: si la
instalación falla, la captura muestra el error.

Uso (Linux, como root, con Docker funcionando):
    QT_QPA_PLATFORM=offscreen python tools/screenshots.py --out ../docs/instalador/capturas \
        [--theme light|dark] [--instance capturas] [--port 8180]
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from bklab_installer.gui import theme  # noqa: E402
from bklab_installer.gui.app import MainWindow  # noqa: E402


def pump(app, seconds=0.3):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def wait(app, pred, timeout=1800):
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if pred():
            return True
        time.sleep(0.05)
    raise TimeoutError("tiempo de espera agotado")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--theme", default="light")
    ap.add_argument("--instance", default="capturas")
    ap.add_argument("--port", type=int, default=8180)
    ap.add_argument("--data-dir", default="/var/opt/bk-labstock-capturas")
    ap.add_argument("--install-dir", default="/opt/bk-labstock-capturas")
    ap.add_argument("--manager-only", action="store_true", help="solo capturas del Manager (instancia ya instalada)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    # Los cuadros de mensaje bloquearían la ejecución desatendida: se registran en consola.
    for name in ("information", "warning", "critical"):
        setattr(QMessageBox, name, staticmethod(lambda _p, t, m, *x, **k: print(f"[diálogo] {t}: {m}") or 0))

    app = QApplication(sys.argv[:1])
    theme.apply(app, a.theme)
    win = MainWindow(app, mode="manager" if a.manager_only else "wizard")
    win.resize(1180, 780)
    win.show()
    wz = win.centralWidget()
    n = [14 if a.manager_only else 0]

    def shot(name):
        pump(app, 0.4)
        n[0] += 1
        path = out / f"{n[0]:02d}_{name}.png"
        win.grab().save(str(path))
        print("captura", path)

    if a.manager_only:
        wz.load_instances(select=a.instance)
        return manager_shots(app, win, shot)
    shot("bienvenida")
    wz.next()  # detección real
    wait(app, lambda: wz.detect is not None)
    shot("deteccion")
    wz.next()
    shot("requisitos")
    wz.next()
    # Personalizada: permite elegir carpetas e instancia sin tocar la instalación de producción.
    for b in wz.type_group.buttons():
        if b.property("key") == "custom":
            b.setChecked(True)
    shot("tipo")
    wz.next()
    wz.install_dir.setText(a.install_dir)
    wz.data_dir.setText(a.data_dir)
    wz.instance_id.setText(a.instance)
    wz.instance_name.setText("BK-LabStock (capturas del manual)")
    shot("carpetas")
    wz.next()
    wz.http_port.setValue(a.port)
    wz.https_port.setValue(a.port + 263)
    wz.server_name.setText("inventario")
    wz.autostart.setChecked(False)
    wz._check_ports()
    pump(app, 2)
    shot("red")
    wz.next()
    wz.lab_name.setText("Laboratorio Clínico BKLAB")
    wz.institution.setText("BKLAB")
    shot("laboratorio")
    wz.next()
    wz.adm_first.setText("Jefatura")
    wz.adm_last.setText("Laboratorio")
    wz.adm_user.setText("jefatura")
    wz.adm_email.setText("jefatura@laboratorio.example")
    pw = "Capturas-" + os.urandom(6).hex()
    wz.adm_pass.setText(pw)
    wz.adm_pass2.setText(pw)
    shot("administrador")
    wz.next()
    shot("almacenamiento")
    wz.next()
    wz.bk_enabled.setChecked(False)
    shot("respaldos")
    wz.next()
    shot("resumen")
    wz.next()  # instalación real
    pump(app, 20)
    shot("instalando")
    wait(app, lambda: wz.stack.currentIndex() == 12 or not wz.runner.running())
    pump(app, 1)
    shot("verificacion")
    if wz.stack.currentIndex() != 12:
        print("La instalación no terminó correctamente; ver la captura.")
        return 1
    wz.next()
    shot("final")
    wz.next()  # abre el Manager
    pump(app, 1)
    return manager_shots(app, win, shot)


def manager_shots(app, win, shot):
    m = win.centralWidget()
    wait(app, lambda: m.iid is not None, 60)
    pump(app, 6)
    names = ["manager_inicio", "manager_diagnostico", "manager_respaldos", "manager_actualizaciones",
             "manager_mantenimiento", "manager_configuracion", "manager_registros"]
    for i, name in enumerate(names):
        m._goto(i)
        if i == 1:
            m._run_diag()
            pump(app, 15)
        pump(app, 3)
        shot(name)
    theme.apply(app, "dark")
    m._goto(0)
    pump(app, 2)
    shot("manager_inicio_oscuro")
    QTimer.singleShot(0, app.quit)
    return 0


if __name__ == "__main__":
    sys.exit(main())

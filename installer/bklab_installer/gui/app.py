"""Ventana principal: abre el asistente si no hay instalaciones, o BK-LabStock Manager (menú de
mantenimiento) si ya existe una. Nunca sobrescribe una instalación existente."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox

from .. import MANAGER_NAME, PRODUCT, _version
from . import theme


class MainWindow(QMainWindow):
    def __init__(self, app, mode="auto", section=0, resume=False):
        super().__init__()
        self.app = app
        self.setWindowIcon(theme.app_icon())
        self.resize(1180, 780)
        self.resume = resume
        if mode == "wizard":
            self.show_wizard()
        elif mode == "manager":
            self.show_manager(section)
        else:
            from ..engine.instance import Registry

            try:
                has = bool(Registry.load().instances())
            except Exception:
                has = False
            self.show_manager(section) if has and not resume else self.show_wizard()

    def show_wizard(self):
        from .wizard import Wizard

        self.setWindowTitle(f"Instalador de {PRODUCT} {_version()}")
        w = Wizard(self, resume=self.resume)
        w.done.connect(lambda res: self.show_manager(0, select=res.get("instance")))
        self.setCentralWidget(w)

    def show_manager(self, section=0, select=None):
        from .manager import Manager

        self.setWindowTitle(f"{MANAGER_NAME} {_version()}")
        m = Manager(self, start_section=section)
        if select:
            m.load_instances(select=select)
        self.setCentralWidget(m)


def main(argv):
    QApplication.setApplicationName(MANAGER_NAME)
    app = QApplication(sys.argv[:1])
    app.setWindowIcon(theme.app_icon())
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark if hasattr(app.styleHints(), "colorScheme") else False
    theme.apply(app, "dark" if dark else "light")
    mode = "wizard" if "--wizard" in argv or "--resume" in argv else "manager" if "--diagnose" in argv else "auto"
    section = 1 if "--diagnose" in argv else 0
    win = MainWindow(app, mode=mode, section=section, resume="--resume" in argv)
    win.show()
    return app.exec()

# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: BK-LabStock Manager en modo carpeta (arranque rápido y sin extraer a temporales).
# Uso: pyinstaller --noconfirm --distpath dist --workpath build packaging/bk-labstock-manager.spec
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
icon = str(ROOT / "packaging" / "windows" / "bk-labstock.ico") if sys.platform == "win32" else None

a = Analysis(
    [str(ROOT / "bk_labstock_manager.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "bklab_installer" / "gui" / "logo.svg"), "bklab_installer/gui")]
          + ([(str(ROOT / "bklab_installer" / "release_pubkey.pem"), "bklab_installer")]
             if (ROOT / "bklab_installer" / "release_pubkey.pem").exists() else []),
    hiddenimports=["PySide6.QtSvg"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
)
pyz = PYZ(a.pure)
# Interfaz gráfica (sin consola). En Windows solicita permisos de administrador (UAC) al abrirse.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="bk-labstock-manager", console=False,
          icon=icon, uac_admin=(sys.platform == "win32"))
# Motor de línea de comandos (con consola): lo usan la interfaz, pkexec, systemd y el Programador de tareas.
engine = EXE(pyz, a.scripts, [], exclude_binaries=True, name="bk-labstock-engine", console=True,
             icon=icon, uac_admin=False)
coll = COLLECT(exe, engine, a.binaries, a.datas, name="manager")

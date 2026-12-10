# -*- mode: python ; coding: utf-8 -*-
# PyInstaller: BK-LabStock Manager — Server Tray (aplicación de bandeja, Windows 11 x64).
# Uso: pyinstaller --noconfirm --distpath dist --workpath build packaging/bk-labstock-tray.spec
# Resultado: dist/tray/BK-LabStock-Manager.exe (carpeta propia: el nombre no choca con bk-labstock-manager.exe,
# que en Windows sería el mismo archivo por no distinguir mayúsculas). Sin UAC: inicia con la sesión del usuario.
import sys
from pathlib import Path

ROOT = Path(SPECPATH).parent
icon = str(ROOT / "packaging" / "windows" / "bk-labstock.ico") if sys.platform == "win32" else None

a = Analysis(
    [str(ROOT / "bk_labstock_tray.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "bklab_installer" / "gui" / "logo.svg"), "bklab_installer/gui")],
    hiddenimports=["PySide6.QtSvg", "PySide6.QtNetwork"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BK-LabStock-Manager", console=False, icon=icon,
          uac_admin=False)
coll = COLLECT(exe, a.binaries, a.datas, name="tray")

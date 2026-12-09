"""Punto de entrada para PyInstaller: BK-LabStock Manager — Server Tray (BK-LabStock-Manager.exe)."""
import sys

from bklab_installer.tray.app import main

if __name__ == "__main__":
    sys.exit(main())

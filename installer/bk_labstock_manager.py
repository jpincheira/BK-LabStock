"""Punto de entrada para PyInstaller (BK-LabStock Manager / instalador)."""
import multiprocessing
import sys

from bklab_installer.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())

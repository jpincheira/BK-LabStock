"""Punto de entrada único del ejecutable:

    bk-labstock-manager                 abre el asistente (sin instalación) o el Manager
    bk-labstock-manager --wizard        fuerza el asistente de instalación
    bk-labstock-manager --resume        continúa una instalación interrumpida (tras un reinicio)
    bk-labstock-manager engine ...      motor por línea de comandos (lo usa la interfaz, también para pkexec)
"""
import sys


def main():
    import os

    args = sys.argv[1:]
    exe = os.path.basename(sys.executable).lower()
    if getattr(sys, "frozen", False) and exe.startswith("bk-labstock-engine"):
        from .cli import main as cli_main

        return cli_main(args)
    if args and args[0] in ("engine", "cli"):
        from .cli import main as cli_main

        return cli_main(args[1:])
    from .gui.app import main as gui_main

    return gui_main(args)


if __name__ == "__main__":
    sys.exit(main())

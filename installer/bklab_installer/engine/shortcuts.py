"""Accesos directos (sección 13): Abrir BK-LabStock, BK-LabStock Manager, Manual de usuario, Diagnóstico."""
import os
import sys
from pathlib import Path

from . import proc
from .paths import IS_LINUX, IS_WINDOWS, manager_executable, payload_dir


def _items(inst):
    exe = manager_executable()
    manual = inst.app_dir() / "docs" / "instalador" / "01_MANUAL_DE_INSTALACION.md"
    pdf = inst.app_dir() / "frontend" / "public" / "manuales" / "pdf" / "12_MANUAL_USUARIO.pdf"
    items = [
        ("Abrir BK-LabStock" + ("" if inst.id == "produccion" else f" ({inst.name})"), "open", inst.local_url()),
        ("BK-LabStock Manager", "manager", None),
        ("Manual de usuario de BK-LabStock", "file", str(pdf if pdf.exists() else manual)),
        ("Diagnóstico de BK-LabStock", "diagnose", None),
    ]
    return exe, items


def create(inst, desktop=True):
    exe, items = _items(inst)
    created = []
    if IS_WINDOWS:
        start_menu = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs\BK-LabStock"
        start_menu.mkdir(parents=True, exist_ok=True)
        public_desktop = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"
        for name, kind, target in items:
            if kind == "open":
                # Archivo .url: abre la dirección en el navegador predeterminado.
                body = f"[InternetShortcut]\r\nURL={target}\r\n"
                (start_menu / f"{name}.url").write_text(body, encoding="utf-8")
                if desktop:
                    (public_desktop / f"{name}.url").write_text(body, encoding="utf-8")
                created.append(name)
                continue
            if kind == "manager" or (kind == "diagnose" and not exe):
                continue  # el acceso al Manager lo crea el paquete (Inno Setup / .deb)
            args = {"diagnose": f"--diagnose --instance {inst.id}", "file": ""}[kind]
            tgt = str(exe) if kind != "file" else target
            for folder in [start_menu]:
                lnk = folder / f"{name}.lnk"
                proc.powershell(f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
                                f"$s.TargetPath='{tgt}';$s.Arguments='{args}';$s.Save()", check=False)
            created.append(name)
    elif IS_LINUX:
        apps = Path("/usr/share/applications")
        if not apps.is_dir():
            return created
        cmd = str(exe) if exe else f"{sys.executable} -m bklab_installer"
        icon = "bk-labstock"
        entries = {
            f"bk-labstock-abrir-{inst.id}.desktop": (items[0][0], f"xdg-open {inst.local_url()}"),
            f"bk-labstock-diagnostico-{inst.id}.desktop": ("Diagnóstico de BK-LabStock", f"{cmd} --diagnose --instance {inst.id}"),
            "bk-labstock-manual.desktop": ("Manual de usuario de BK-LabStock", f"xdg-open {items[2][2]}"),
        }
        for fname, (name, execline) in entries.items():
            (apps / fname).write_text(
                f"[Desktop Entry]\nType=Application\nName={name}\nExec={execline}\nIcon={icon}\n"
                f"Terminal=false\nCategories=Office;Science;\n", encoding="utf-8")
            created.append(name)
    inst.data["shortcuts"] = created
    inst.save()
    return created


def remove(inst):
    if IS_WINDOWS:
        start_menu = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / r"Microsoft\Windows\Start Menu\Programs\BK-LabStock"
        public_desktop = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop"
        for name in inst.data.get("shortcuts", []):
            for folder in (start_menu, public_desktop):
                for ext in (".url", ".lnk"):
                    (folder / f"{name}{ext}").unlink(missing_ok=True)
    elif IS_LINUX:
        for f in (f"bk-labstock-abrir-{inst.id}.desktop", f"bk-labstock-diagnostico-{inst.id}.desktop"):
            Path("/usr/share/applications", f).unlink(missing_ok=True)
    inst.data["shortcuts"] = []
    inst.save()

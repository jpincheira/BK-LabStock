"""Inicio automático (sección 22).

- Linux: unidad systemd «bk-labstock-<id>.service» (después de docker.service) + política de reinicio
  «unless-stopped» de los contenedores. Funciona sin iniciar sesión.
- Windows: Docker Desktop se inicia al iniciar sesión; una tarea programada «al iniciar sesión» espera a
  Docker y levanta la instancia. LIMITACIÓN: con Docker Desktop no funciona antes de iniciar sesión.
- macOS: launchd (preparado, sin pruebas).
Desactivar: se elimina la unidad/tarea y los contenedores pasan a «on-failure» (Docker no los inicia al
encender el equipo)."""
import shutil
import sys
from pathlib import Path

from . import network, proc
from .paths import IS_LINUX, IS_MAC, IS_WINDOWS, manager_executable

WINDOWS_LIMITATION = ("Con Docker Desktop, BK-LabStock se inicia automáticamente solo después de que un usuario "
                      "inicia sesión en Windows. Para un servidor que debe funcionar sin sesión iniciada, use Linux.")


def describe():
    if IS_WINDOWS:
        return "tarea programada al iniciar sesión (Docker Desktop requiere sesión iniciada)"
    if IS_LINUX:
        return "servicio systemd" if has_systemd() else "política de reinicio de Docker (sin systemd)"
    return "launchd"


def has_systemd():
    return Path("/run/systemd/system").is_dir() and bool(shutil.which("systemctl"))


def unit_name(inst):
    return f"bk-labstock-{inst.id}.service"


def _compose_cmdline(inst):
    return " ".join(f"'{c}'" if " " in c else c for c in inst.compose().base())


def _manager_cmd(*args):
    exe = manager_executable()
    if exe:
        engine = exe.with_name("bk-labstock-engine.exe" if IS_WINDOWS else "bk-labstock-engine")
        return [str(engine), *args] if engine.exists() else [str(exe), "engine", *args]
    return [sys.executable, "-m", "bklab_installer", "engine", *args]


def enable(inst):
    inst.data["autostart"] = True
    inst.save()
    network.write_override(inst)
    if IS_LINUX and has_systemd():
        unit = Path("/etc/systemd/system") / unit_name(inst)
        compose = _compose_cmdline(inst)
        unit.write_text(f"""[Unit]
Description=BK-LabStock ({inst.name})
Requires=docker.service
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart={compose} up -d --no-build
ExecStop={compose} stop
TimeoutStartSec=900

[Install]
WantedBy=multi-user.target
""", encoding="utf-8")
        proc.run(["systemctl", "daemon-reload"], check=False)
        proc.run(["systemctl", "enable", "docker.service"], check=False)
        proc.run(["systemctl", "enable", unit_name(inst)], check=False)
    elif IS_WINDOWS:
        cmd = _manager_cmd("start", "--instance", inst.id, "--wait-docker")
        tr = " ".join(f'"{c}"' if " " in c else c for c in cmd)
        proc.run(["schtasks", "/Create", "/F", "/TN", f"BK-LabStock\\Iniciar {inst.id}", "/SC", "ONLOGON",
                  "/RL", "HIGHEST", "/TR", tr], check=False)
        # Docker Desktop: iniciar al iniciar sesión (configuración del propio Docker Desktop).
        proc.powershell("$p=\"$env:APPDATA\\Docker\\settings-store.json\"; if (Test-Path $p) { "
                        "$j=Get-Content $p -Raw | ConvertFrom-Json; $j | Add-Member -Force AutoStart $true; "
                        "$j | ConvertTo-Json -Depth 20 | Set-Content $p -Encoding UTF8 }", check=False)
    elif IS_MAC:
        plist = Path("/Library/LaunchDaemons") / f"cl.bklab.labstock.{inst.id}.plist"
        args = "".join(f"<string>{a}</string>" for a in _manager_cmd("start", "--instance", inst.id, "--wait-docker"))
        plist.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>cl.bklab.labstock.{inst.id}</string>
<key>ProgramArguments</key><array>{args}</array><key>RunAtLoad</key><true/></dict></plist>
""")
        proc.run(["launchctl", "load", "-w", str(plist)], check=False)
    return describe()


def disable(inst):
    inst.data["autostart"] = False
    inst.save()
    network.write_override(inst)
    remove(inst)


def remove(inst):
    if IS_LINUX and has_systemd():
        proc.run(["systemctl", "disable", unit_name(inst)], check=False)
        Path("/etc/systemd/system", unit_name(inst)).unlink(missing_ok=True)
        proc.run(["systemctl", "daemon-reload"], check=False)
    elif IS_WINDOWS:
        proc.run(["schtasks", "/Delete", "/F", "/TN", f"BK-LabStock\\Iniciar {inst.id}"], check=False)
    elif IS_MAC:
        plist = Path("/Library/LaunchDaemons") / f"cl.bklab.labstock.{inst.id}.plist"
        proc.run(["launchctl", "unload", "-w", str(plist)], check=False)
        plist.unlink(missing_ok=True)


def status(inst):
    if IS_LINUX and has_systemd():
        return proc.output(["systemctl", "is-enabled", unit_name(inst)]) == "enabled"
    if IS_WINDOWS:
        rc, _ = proc.run(["schtasks", "/Query", "/TN", f"BK-LabStock\\Iniciar {inst.id}"], check=False)
        return rc == 0
    return bool(inst.data.get("autostart"))

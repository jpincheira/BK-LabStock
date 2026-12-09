"""Panel de diagnóstico (sección 23) e informe exportable sin contraseñas, tokens ni secretos."""
import datetime
import json
import platform
import re
from pathlib import Path

from . import lifecycle, log, proc, system, verify


def container_stats(inst):
    out = proc.output(["docker", "stats", "--no-stream", "--format", "{{json .}}"], timeout=60)
    rows = []
    for line in out.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("Name", "").startswith(inst.project + "-"):
            rows.append({"name": r["Name"], "cpu": r.get("CPUPerc"), "mem": r.get("MemUsage"), "mem_pct": r.get("MemPerc")})
    return rows


def recent_errors(inst, limit=30):
    errors = []
    logs = inst.compose().logs(tail=400)
    for line in logs.splitlines():
        if re.search(r"\b(ERROR|CRITICAL|Traceback|FATAL)\b", line):
            errors.append(log.redact(line)[:400])
    for f in ("instalacion.log", "manager.log"):
        p = inst.logs_dir / f
        if p.is_file():
            for line in p.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]:
                if "[ERROR]" in line:
                    errors.append(line[:400])
    return errors[-limit:]


def run(inst, *, full=True):
    st = lifecycle.status(inst)
    report = {
        "generated": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "instance": {k: st[k] for k in ("id", "name", "version", "overall", "installed_at", "last_backup",
                                        "last_update", "started_at", "urls", "ports", "mode", "https", "autostart")},
        "host": {"os": system.os_info()["name"], "arch": system.normalize_arch(platform.machine()),
                 "ram_gb": system.ram_gb(), "cpus": __import__("os").cpu_count(),
                 "disk_free_gb": system.disk_free_gb(inst.root), "ip": system.primary_ip()},
        "docker": {k: st["docker"].get(k) for k in ("client", "server", "compose", "running")},
        "services": st["services"],
        "disk_used_mb": inst.disk_usage_mb(),
    }
    if full and st["docker"]["running"]:
        report["stats"] = container_stats(inst)
        report["checks"] = verify.run(inst)["checks"]
        report["recent_errors"] = recent_errors(inst)
    return report


def export(inst, dest):
    """Escribe el informe en `dest` (.json o .txt). Se eliminan los secretos conocidos y las asignaciones
    sensibles; no se incluye el archivo .env."""
    report = run(inst)
    env = inst.env().as_dict()
    for k, v in env.items():
        if log.SECRET_KEYS.search(k):
            log.add_secret(v)
    text = log.redact(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    for k, v in env.items():
        if log.SECRET_KEYS.search(k) and v and v in text:
            raise RuntimeError("Se detectó un secreto en el informe; no se exportó.")
    dest = Path(dest)
    if dest.suffix == ".txt":
        lines = [f"Informe de diagnóstico de BK-LabStock — {report['generated']}", ""]
        for section, data in json.loads(text).items():
            lines.append(f"== {section}")
            lines.append(json.dumps(data, indent=2, ensure_ascii=False))
        dest.write_text("\n".join(lines), encoding="utf-8")
    else:
        dest.write_text(text, encoding="utf-8")
    return str(dest)

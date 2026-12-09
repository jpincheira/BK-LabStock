"""Motor por línea de comandos. La interfaz gráfica lo ejecuta como proceso aparte (con pkexec en Linux
cuando se necesitan privilegios) y lee sus eventos JSON línea a línea; también sirve para soporte técnico
y para las tareas programadas (inicio automático, respaldos y actualizaciones).

Los datos sensibles (contraseñas, frases de cifrado, configuración de instalación) se pasan como JSON por
la entrada estándar con --stdin, nunca como argumentos."""
import argparse
import json
import sys

from .engine import log, proc, system
from .engine.errors import EngineError
from .engine.progress import json_sink


def _human_sink(event):
    kind = event.get("event")
    if kind == "start":
        print(f"== {event['title']}")
    elif kind == "step":
        print(f"[{event['index'] + 1}/{event['total']}] {event['label']}…")
    elif kind in ("step_done", "step_skipped"):
        print(f"    {'listo' if kind == 'step_done' else 'omitido'} {event.get('detail') or ''}".rstrip())
    elif kind == "log":
        print(f"      {event['line']}")
    elif kind == "message":
        print(f"  ! {event['text']}")
    elif kind == "error":
        e = event["error"]
        print(f"ERROR {e['code']}: {e['message']}\n  Componente: {e['component']}\n  Solución: {e['solution']}",
              file=sys.stderr)
    elif kind == "finish":
        print("Operación completada." if event["ok"] else "La operación no se completó.")
    sys.stdout.flush()


def build_parser():
    p = argparse.ArgumentParser(prog="bk-labstock-manager engine", description="Motor de BK-LabStock Manager")
    p.add_argument("--json", action="store_true", help="eventos JSON línea a línea")
    p.add_argument("--stdin", action="store_true", help="leer parámetros JSON desde la entrada estándar")
    sub = p.add_subparsers(dest="command", required=True)

    def cmd(name, instance=True, **kw):
        s = sub.add_parser(name, **kw)
        if instance:
            s.add_argument("--instance", default="produccion")
        return s

    s = cmd("detect", instance=False)
    s.add_argument("--install-dir")
    s.add_argument("--data-dir")
    s.add_argument("--ports", default="8080,8443")
    s.add_argument("--no-internet", action="store_true")
    cmd("list", instance=False)
    cmd("status")
    s = cmd("install", instance=False)
    s.add_argument("--resume", action="store_true")
    s = cmd("start")
    s.add_argument("--wait-docker", action="store_true")
    cmd("stop")
    cmd("restart")
    cmd("verify")
    s = cmd("backup")
    s.add_argument("--dest")
    s.add_argument("--scheduled", action="store_true")
    s = cmd("verify-backup", instance=False)
    s.add_argument("--file", required=True)
    s = cmd("restore")
    s.add_argument("--file", required=True)
    cmd("backups")
    cmd("schedule-backups")
    cmd("update-check")
    s = cmd("update")
    s.add_argument("--from-payload")
    s.add_argument("--latest", action="store_true")
    s.add_argument("--scheduled", action="store_true")
    cmd("schedule-updates")
    cmd("repair")
    cmd("reset-groups")
    s = cmd("reset-plan")
    s.add_argument("--level", type=int, required=True)
    s.add_argument("--groups", default="")
    s = cmd("reset")
    s.add_argument("--level", type=int, required=True)
    cmd("set-policy")
    s = cmd("uninstall")
    s.add_argument("--mode", default="keep_data", choices=["keep_data", "full", "with_backup"])
    s.add_argument("--delete-data", action="store_true")
    s.add_argument("--backup-dir")
    cmd("reinstall")
    s = cmd("diagnose")
    s.add_argument("--export")
    s = cmd("logs")
    s.add_argument("--service")
    s.add_argument("--tail", type=int, default=300)
    s = cmd("autostart")
    s.add_argument("state", choices=["on", "off", "status"])
    cmd("configure")
    cmd("ca")
    s = cmd("firewall")
    s.add_argument("state", choices=["open", "close"])
    return p


def dispatch(args, params, sink):
    from .engine import (autostart, backup, diagnostics, install, lifecycle, network, repair, reset, system,
                         uninstall, update, verify)
    from .engine.instance import Registry

    c = args.command
    if c == "detect":
        ports = tuple(int(x) for x in args.ports.split(",") if x)
        return system.detect(args.install_dir, args.data_dir, ports=ports, check_internet=not args.no_internet)
    if c == "list":
        return [i.summary() for i in Registry.load().instances()]
    if c == "install":
        return install.install(params, sink, resume=args.resume)
    inst = Registry.load().get(args.instance) if hasattr(args, "instance") else None
    if inst is not None:
        log.open_file(str(inst.logs_dir / "manager.log"))
        for k, v in inst.env().as_dict().items():
            if log.SECRET_KEYS.search(k):
                log.add_secret(v)
    if c == "status":
        return lifecycle.status(inst)
    if c == "start":
        return lifecycle.start(inst, sink, wait_docker=args.wait_docker)
    if c == "stop":
        return lifecycle.stop(inst, sink)
    if c == "restart":
        return lifecycle.restart(inst, sink, services=params.get("services", ()))
    if c == "verify":
        return verify.run(inst)
    if c == "backup":
        kind = "programado" if args.scheduled else params.get("kind", "manual")
        passphrase = params.get("passphrase") or None
        path = backup.create(inst, dest_dir=args.dest, kind=kind, passphrase=passphrase, sink=sink,
                             label=params.get("label", ""))
        removed = backup.retention(inst, int(inst.data.get("backups", {}).get("retention_days") or 0)) \
            if args.scheduled else []
        return {"file": str(path), "retention_removed": removed}
    if c == "verify-backup":
        return backup.verify_file(args.file, passphrase=params.get("passphrase"))
    if c == "restore":
        return backup.restore(inst, args.file, passphrase=params.get("passphrase"), sink=sink)
    if c == "backups":
        return {"files": backup.list_backups(inst), "history": backup.history(inst),
                "schedule": inst.data.get("backups", {})}
    if c == "schedule-backups":
        backup.schedule(inst, params)
        return inst.data.get("backups")
    if c == "update-check":
        return update.check(inst, include_prerelease=params.get("prerelease", False))
    if c == "update":
        if args.scheduled:
            return update.scheduled_run(inst, sink)
        if args.latest:
            info = update.check(inst)
            if not info["available"]:
                return {"action": "none", **info}
            return update.apply(inst, release=info["release"], sink=sink)
        return update.apply(inst, args.from_payload, sink=sink)
    if c == "schedule-updates":
        update.schedule(inst, params)
        return inst.data.get("updates")
    if c == "repair":
        return repair.run(inst, sink=sink, allow_config_changes=params.get("allow_config_changes", False),
                          new_ports=params.get("new_ports"))
    if c == "reset-groups":
        return reset.list_groups(inst)
    if c == "reset-plan":
        groups = [g for g in args.groups.split(",") if g]
        return reset.plan(inst, args.level, groups)
    if c == "reset":
        if args.level == 1:
            return reset.reset_server_config(inst, sink)
        if args.level in (2, 3):
            return reset.reset_app(inst, args.level, groups=params.get("groups", []),
                                   credentials=params.get("credentials"), confirmation=params.get("confirmation"),
                                   sink=sink)
        if args.level == 4:
            return reset.factory_reset(inst, credentials=params.get("credentials"),
                                       confirmation=params.get("confirmation"), admin=params.get("admin"), sink=sink)
        raise EngineError("BKL-131", "Nivel de reseteo no válido (1–4).", component="Reseteo")
    if c == "set-policy":
        return reset.set_policy(inst, params.get("policy", {}), params.get("credentials"))
    if c == "uninstall":
        return uninstall.run(inst, mode=args.mode, delete_data=args.delete_data, backup_dir=args.backup_dir,
                             confirmation=params.get("confirmation", ""), sink=sink)
    if c == "reinstall":
        return uninstall.reinstall(inst, sink)
    if c == "diagnose":
        if args.export:
            return {"file": diagnostics.export(inst, args.export)}
        return diagnostics.run(inst)
    if c == "logs":
        return {"text": log.redact(inst.compose().logs(args.service, tail=args.tail))}
    if c == "autostart":
        if args.state == "on":
            return {"enabled": True, "detail": autostart.enable(inst), "limitation": autostart.WINDOWS_LIMITATION
                    if sys.platform == "win32" else ""}
        if args.state == "off":
            autostart.disable(inst)
            return {"enabled": False}
        return {"enabled": autostart.status(inst)}
    if c == "firewall":
        if args.state == "open":
            return {"rules": network.open_firewall(inst)}
        network.close_firewall(inst)
        return {"rules": []}
    if c == "configure":
        return configure(inst, params, sink)
    if c == "ca":
        rc, out = inst.compose().exec("web", "cat", "/data/caddy/pki/authorities/local/root.crt", check=False)
        pem = out[out.find("-----BEGIN"):] if rc == 0 and "-----BEGIN" in out else ""
        return {"pem": pem}
    raise EngineError("BKL-131", f"Comando desconocido: {c}")


def configure(inst, params, sink):
    """Modifica la configuración del servidor (puertos, acceso, HTTPS, nombre, respaldos de la aplicación)."""
    from .engine import install as installer, lifecycle, network, system
    from .engine.progress import Progress

    p = Progress(f"Configuración de {inst.name}", [("validate", "Validación"), ("apply", "Aplicación"),
                                                   ("restart", "Reinicio de servicios")], sink)
    try:
        p.step("validate")
        merged = {"install_type": inst.data.get("install_type", "custom"), "instance_id": inst.id,
                  "install_dir": inst.data.get("install_dir"), "data_dir": inst.data.get("data_dir"),
                  "ports": dict(inst.data.get("ports", {})), "mode": inst.data.get("mode"),
                  "https": inst.data.get("https"), "domain": inst.data.get("domain"),
                  "server_name": inst.data.get("server_name")}
        for k in ("mode", "https", "domain", "server_name"):
            if k in params:
                merged[k] = params[k]
        if "ports" in params:
            merged["ports"].update({k: int(v) for k, v in params["ports"].items()})
        cfg = installer.normalize(merged)
        changed_ports = cfg["ports"] != inst.data.get("ports")
        if changed_ports:
            for port in cfg["ports"].values():
                if port not in inst.data.get("ports", {}).values() and not system.port_free(port):
                    raise EngineError("BKL-120", f"El puerto {port} está ocupado.", component="Red",
                                      solution=f"Pruebe con {system.suggest_port(port + 1)}.")
        p.step_done("validate")
        p.step("apply")
        inst.data.update({k: cfg[k] for k in ("ports", "mode", "https", "domain", "server_name")})
        inst.save()
        env = inst.env()
        network.apply_network(inst, env)
        if "app_backup_hour" in params:
            env.set("BACKUP_HOUR", int(params["app_backup_hour"]))
        env.save()
        network.write_override(inst)
        p.step_done("apply")
        p.step("restart")
        inst.compose().up(on_line=p.line)
        installer.wait_backend(inst, p, 600)
        if inst.data.get("firewall_rules") and inst.data["mode"] != "local":
            network.close_firewall(inst)
            network.open_firewall(inst)
        p.step_done("restart")
        out = {"urls": inst.urls()}
        p.finish(True, out)
        return out
    except EngineError as exc:
        p.emit("error", error=exc.as_dict())
        p.finish(False)
        raise


def main(argv=None):
    args = build_parser().parse_args(argv)
    # Salida legible en UTF-8 también en Windows (la consola usa cp1252/cp850 por defecto).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    system.isolate_docker_credentials()
    params = {}
    if args.stdin:
        # Los parámetros llegan siempre en UTF-8 (nombres con acentos, contraseñas), sin depender de la consola.
        raw = sys.stdin.buffer.read().decode("utf-8-sig")
        params = json.loads(raw) if raw.strip() else {}
    sink = json_sink if args.json else _human_sink
    try:
        result = dispatch(args, params, sink)
        if args.json:
            json_sink({"event": "result", "ok": True, "data": result})
        elif result is not None and args.command in ("detect", "list", "status", "verify", "backups",
                                                     "update-check", "reset-plan", "reset-groups", "diagnose",
                                                     "verify-backup", "autostart"):
            print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
        elif args.command == "logs":
            print(result["text"])
        return 0
    except EngineError as exc:
        if args.json:
            json_sink({"event": "result", "ok": False, "error": exc.as_dict()})
        else:
            print(f"ERROR {exc.code}: {exc.message}", file=sys.stderr)
            if exc.solution:
                print(f"Solución: {exc.solution}", file=sys.stderr)
        return 2 if exc.code == "BKL-113" else 1
    except KeyboardInterrupt:
        proc.request_cancel()
        return 130
    except Exception as exc:  # error inesperado: se informa con código BKL-900
        import traceback

        log.error(traceback.format_exc())
        err = EngineError("BKL-900", f"Error inesperado: {exc}", detail=traceback.format_exc()).as_dict()
        if args.json:
            json_sink({"event": "result", "ok": False, "error": err})
        else:
            print(f"ERROR BKL-900: {exc}", file=sys.stderr)
        return 1

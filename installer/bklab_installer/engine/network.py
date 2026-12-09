"""Red: direcciones permitidas, HTTPS, archivo Compose adicional y reglas de firewall.

La base de datos y Redis nunca publican puertos (docker-compose.yml). Solo el servicio web se publica,
en 127.0.0.1 (instalación local) o en todas las interfaces de la red local. Nunca se abre el acceso
desde Internet: no se configura el enrutador ni reglas para redes públicas."""
import shutil

from . import log, proc, system
from .paths import IS_LINUX, IS_WINDOWS


def hosts_for(inst):
    mode = inst.data.get("mode", "network")
    hosts = ["localhost", "127.0.0.1"]
    if mode != "local":
        hosts += [i["ipv4"] for i in system.interfaces() if i.get("ipv4")]
        for extra in (inst.data.get("server_name"), inst.data.get("domain")):
            if extra:
                hosts.append(extra)
    out = []
    for h in hosts:
        if h and h not in out:
            out.append(h)
    return out


def apply_network(inst, env):
    """Escribe en `env` los valores de red y HTTPS de la instancia."""
    hosts = hosts_for(inst)
    http, https_port = inst.http_port, inst.https_port
    tls = inst.data.get("https", "off")
    origins = []
    for h in hosts:
        origins.append(f"http://{h}" + ("" if http == 80 else f":{http}"))
        if tls != "off":
            origins.append(f"https://{h}" + ("" if https_port == 443 else f":{https_port}"))
    env.set("LABSTOCK_PORT", http)
    env.set("LABSTOCK_HTTPS_PORT", https_port)
    env.set("DJANGO_ALLOWED_HOSTS", ",".join(hosts))
    env.set("DJANGO_CSRF_TRUSTED_ORIGINS", ",".join(origins))
    if tls == "off":
        env.set("LABSTOCK_SITE", ":80")
        env.set("LABSTOCK_TLS", "off")
        env.set("USE_HTTPS", "false")
        env.set("LABSTOCK_DEFAULT_SNI", "localhost")
    else:
        names = [h for h in hosts if h != "127.0.0.1"]
        preferred = inst.data.get("domain") or inst.data.get("server_name")
        if preferred and preferred in names:
            names.remove(preferred)
            names.insert(0, preferred)
        env.set("LABSTOCK_SITE", ", ".join(f"https://{n}" for n in names))
        env.set("LABSTOCK_TLS", tls)
        env.set("USE_HTTPS", "true")
        ips = [n for n in names if n[0].isdigit()]
        env.set("LABSTOCK_DEFAULT_SNI", ips[0] if ips else names[0])


def write_override(inst):
    """Archivo Compose adicional de la instancia: acceso solo local y política de reinicio."""
    lines = ["# Generado por BK-LabStock Manager. No lo edite: se reescribe al cambiar la configuración.",
             "services:"]
    local = inst.data.get("mode") == "local"
    autostart = inst.data.get("autostart", True)
    services = {}
    if local:
        services.setdefault("web", []).extend([
            "    ports: !override",
            '      - "127.0.0.1:${LABSTOCK_PORT:-8080}:80"',
            '      - "127.0.0.1:${LABSTOCK_HTTPS_PORT:-8443}:443"',
        ])
    if not autostart:
        # «on-failure» sigue reiniciando un servicio que falla, pero Docker no lo inicia al encender el equipo.
        for svc in ("db", "redis", "backend", "worker", "web"):
            services.setdefault(svc, []).append('    restart: "on-failure"')
    if not services:
        inst.override_path.unlink(missing_ok=True)
        return False
    for svc, body in services.items():
        lines.append(f"  {svc}:")
        lines.extend(body)
    inst.override_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True


# --------------------------------------------------------------------------- firewall

def firewall_rule_name(inst, port):
    return f"BK-LabStock {inst.id} TCP {port}"


def open_firewall(inst, progress=None):
    """Permite el puerto web en redes privadas/de dominio. Solo se llama con autorización del usuario."""
    ports = [inst.https_port if inst.data.get("https", "off") != "off" else inst.http_port]
    if inst.data.get("https", "off") != "off":
        ports.append(inst.http_port)  # redirección http → https
    created = []
    for port in ports:
        name = firewall_rule_name(inst, port)
        if IS_WINDOWS:
            proc.powershell(f"if (-not (Get-NetFirewallRule -DisplayName '{name}' -ErrorAction SilentlyContinue)) "
                            f"{{ New-NetFirewallRule -DisplayName '{name}' -Direction Inbound -Protocol TCP "
                            f"-LocalPort {port} -Action Allow -Profile Private,Domain | Out-Null }}", check=False)
            created.append({"type": "windows", "name": name, "port": port})
        elif IS_LINUX and shutil.which("ufw") and "active" in proc.output(["ufw", "status"]).lower() \
                and "inactive" not in proc.output(["ufw", "status"]).lower():
            proc.run(["ufw", "allow", f"{port}/tcp", "comment", name], check=False)
            created.append({"type": "ufw", "name": name, "port": port})
        elif IS_LINUX and shutil.which("firewall-cmd") and proc.output(["firewall-cmd", "--state"]) == "running":
            proc.run(["firewall-cmd", "--permanent", f"--add-port={port}/tcp"], check=False)
            proc.run(["firewall-cmd", "--reload"], check=False)
            created.append({"type": "firewalld", "name": name, "port": port})
        else:
            msg = "No hay un firewall activo que configurar (Docker publica el puerto directamente)."
            log.info(msg)
            if progress:
                progress.line(msg)
    known = inst.data.setdefault("firewall_rules", [])
    for rule in created:
        if rule not in known:
            known.append(rule)
    inst.save()
    return created


def close_firewall(inst):
    """Elimina únicamente las reglas que creó el instalador para esta instancia."""
    for rule in inst.data.get("firewall_rules", []):
        if rule["type"] == "windows":
            proc.powershell(f"Remove-NetFirewallRule -DisplayName '{rule['name']}' -ErrorAction SilentlyContinue",
                            check=False)
        elif rule["type"] == "ufw":
            proc.run(["ufw", "delete", "allow", f"{rule['port']}/tcp"], check=False)
        elif rule["type"] == "firewalld":
            proc.run(["firewall-cmd", "--permanent", f"--remove-port={rule['port']}/tcp"], check=False)
            proc.run(["firewall-cmd", "--reload"], check=False)
    inst.data["firewall_rules"] = []
    inst.save()

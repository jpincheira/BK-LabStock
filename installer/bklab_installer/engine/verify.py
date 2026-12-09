"""Verificación posterior a la instalación (sección 12). Solo se informa éxito si todo lo esencial funciona."""
import json
import time
import socket
import ssl
import urllib.request

from . import proc, system

SERVICES = ("db", "redis", "backend", "worker", "web")


def _http(url, timeout=10, cafile=None, host_header=None):
    ctx = None
    if url.startswith("https://"):
        ctx = ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()
    req = urllib.request.Request(url, headers={"User-Agent": "BK-LabStock-Manager", **({"Host": host_header} if host_header else {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
    with opener.open(req, timeout=timeout) as resp:
        return resp.status, resp.read(400000).decode("utf-8", errors="replace")


def _https_probe(inst, ip, path):
    """Prueba HTTPS contra el certificado de la autoridad interna (o los certificados propios)."""
    import tempfile

    tls = inst.data.get("https")
    if tls == "internal":
        rc, ca = inst.compose().exec("web", "cat", "/data/caddy/pki/authorities/local/root.crt", check=False)
        if rc != 0:
            raise OSError("No se pudo leer el certificado raíz interno.")
    else:
        ca = (inst.certs_dir / "cert.pem").read_text()
    with tempfile.NamedTemporaryFile("w", suffix=".crt", delete=False) as fh:
        fh.write(ca)
        cafile = fh.name
    # El certificado cubre los nombres de LABSTOCK_SITE (localhost, nombre/dominio e IP de red), no 127.0.0.1.
    sni = inst.data.get("domain") or inst.data.get("server_name") or ("localhost" if ip.startswith("127.") else ip)
    ctx = ssl.create_default_context(cafile=cafile)
    port = inst.https_port
    with socket.create_connection((ip, port), timeout=10) as raw:
        with ctx.wrap_socket(raw, server_hostname=sni) as s:
            s.sendall(f"GET {path} HTTP/1.1\r\nHost: {sni}\r\nConnection: close\r\n\r\n".encode())
            data = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split()[1])
    return status, body.decode("utf-8", errors="replace")


def _get(inst, ip, path):
    if inst.data.get("https", "off") != "off":
        return _https_probe(inst, ip, path)
    return _http(f"http://{ip}:{inst.http_port}{path}")


def run(inst, *, network_check=True):
    checks = []

    def add(key, label, ok, detail, essential=True):
        checks.append({"key": key, "label": label, "ok": bool(ok), "detail": detail, "essential": essential})

    compose = inst.compose()
    states = {s: compose.health(s) for s in SERVICES}
    # Justo después de un arranque (p. ej. al encender el equipo) los chequeos de salud de Docker pueden
    # seguir en «starting» aunque el servicio ya responda: se espera a que se estabilicen (máx. 3 min).
    deadline = time.time() + 180
    while any(v.endswith("/starting") for v in states.values()) and time.time() < deadline:
        time.sleep(5)
        states = {s: compose.health(s) for s in SERVICES}
    all_running = all(v.startswith("running") for v in states.values())
    add("services", "Estado de los servicios", all_running and "unhealthy" not in "".join(states.values()),
        ", ".join(f"{k}: {v}" for k, v in states.items()))
    add("backend", "Backend", states["backend"].endswith("/healthy"), states["backend"])
    rc, out = compose.exec("db", "sh", "-c", 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"', check=False, timeout=60)
    add("database", "Conexión a la base de datos", rc == 0, out.strip()[-200:])
    rc, out = compose.manage("migrate", "--check", check=False, timeout=180)
    add("migrations", "Migraciones aplicadas", rc == 0, "sin migraciones pendientes" if rc == 0 else out[-300:])
    info = {}
    try:
        status, body = _get(inst, "127.0.0.1", "/api/public-info/")
        info = json.loads(body)
        add("api", "API (acceso local)", status == 200 and "version" in info, f"versión {info.get('version')}")
    except Exception as exc:
        add("api", "API (acceso local)", False, str(exc))
    add("admin", "Usuario administrador", info and info.get("needs_setup") is False,
        "existe" if info.get("needs_setup") is False else "no existe ningún usuario")
    try:
        status, body = _get(inst, "127.0.0.1", "/")
        add("frontend", "Interfaz web (frontend)", status == 200 and 'id="root"' in body, f"HTTP {status}")
    except Exception as exc:
        add("frontend", "Interfaz web (frontend)", False, str(exc))
    rc, out = compose.exec("backend", "sh", "-c",
                           "set -e; for d in /backups /app/media; do f=$d/.bk-write-test; echo ok > $f; "
                           "cat $f >/dev/null; rm -f $f; done; echo escritura-ok", check=False, timeout=60)
    add("write", "Permisos de escritura (respaldos y adjuntos)", rc == 0 and "escritura-ok" in out, out.strip()[-200:])
    vols = compose.volumes()
    db_vol = f"{inst.project}_db_data"
    add("persistence", "Persistencia de datos (volúmenes propios)", db_vol in vols,
        ", ".join(vols) or "sin volúmenes")
    if inst.data.get("mode") != "local" and network_check:
        ips = [i["ipv4"] for i in system.interfaces() if i.get("ipv4")]
        if ips:
            try:
                status, _ = _get(inst, ips[0], "/api/public-info/")
                add("lan", f"Acceso por red ({ips[0]})", status == 200, f"HTTP {status}")
            except Exception as exc:
                add("lan", f"Acceso por red ({ips[0]})", False, str(exc))
        else:
            add("lan", "Acceso por red", False, "No se detectó una dirección IP de red local.", essential=False)
    elif inst.data.get("mode") == "local":
        ips = [i["ipv4"] for i in system.interfaces() if i.get("ipv4")]
        if ips and inst.data.get("https", "off") == "off":
            try:
                _http(f"http://{ips[0]}:{inst.http_port}/api/public-info/", timeout=4)
                add("local_only", "Acceso restringido a este computador", False,
                    f"Responde también en {ips[0]}: revise la configuración.")
            except Exception:
                add("local_only", "Acceso restringido a este computador", True, f"No responde desde {ips[0]} (correcto).")
    ok = all(c["ok"] for c in checks if c["essential"])
    return {"ok": ok, "checks": checks}

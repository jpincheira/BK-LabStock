"""Pruebas reales del instalador y del Manager en Linux (Ubuntu 24.04), sin simulaciones.

Ejecuta el motor por línea de comandos (el mismo que usa la interfaz) contra Docker real y registra cada
escenario como «exitosa», «fallida» u «omitida» en un JSON que alimenta el registro de pruebas.

    sudo python3 installer/tests/e2e_linux.py --out resultados.json

ADVERTENCIA: elimina las instancias de BK-LabStock del equipo donde se ejecuta. Úselo en una VM limpia.

Las imágenes bk-labstock-backend:<v> y bk-labstock-web:<v> deben poder construirse (con Internet) o estar
ya cargadas (paquete sin conexión). Para probar actualizaciones se generan paquetes 1 parche más nuevos
reutilizando las mismas imágenes con otra etiqueta (no se publica nada)."""
import argparse
import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = sys.executable
ENGINE_CMD = None  # --engine: ejecutable empaquetado (p. ej. /opt/bk-labstock/manager/bk-labstock-engine)
ENV = {**os.environ, "PYTHONPATH": str(REPO / "installer")}
ADMIN = {"username": "jorge", "password": "Prueba-" + os.urandom(8).hex(), "email": "admin@example.com",
         "first_name": "Jorge"}
CREDS = {"username": ADMIN["username"], "password": ADMIN["password"]}
RESULTS = []


def engine(*args, params=None, check=True, env=None, timeout=3600):
    cmd = (ENGINE_CMD or [PY, "-m", "bklab_installer", "engine"]) + ["--json"] + (["--stdin"] if params is not None else []) + list(args)
    p = subprocess.run(cmd, input=json.dumps(params) if params is not None else None, capture_output=True, text=True,
                       env={**ENV, **(env or {})}, timeout=timeout, cwd=str(REPO / "installer"))
    events = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
    result = next((e for e in reversed(events) if e.get("event") == "result"), {"ok": False, "error": p.stderr[-2000:]})
    if check and not result.get("ok"):
        raise AssertionError(f"engine {' '.join(args)} falló: {json.dumps(result.get('error'), ensure_ascii=False)[:1500]}")
    return result, events


def sh(cmd, check=True):
    p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise AssertionError(f"{cmd}: {p.stdout[-500:]} {p.stderr[-500:]}")
    return p.stdout.strip()


def manage_shell(instance, code):
    inst_root = Path(f"/var/opt/bk-labstock/instances/{instance}")
    meta = json.loads((inst_root / "config/instance.json").read_text())
    app = inst_root / "app" / meta["version"]
    base = (f"docker compose -p bklabstock-{instance} --project-directory {app} -f {app}/docker-compose.yml "
            + (f"-f {inst_root}/config/compose.override.yml " if (inst_root / "config/compose.override.yml").exists() else "")
            + f"--env-file {inst_root}/config/.env")
    p = subprocess.run(base.split() + ["exec", "-T", "backend", "python", "manage.py", "shell", "-c", code],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise AssertionError(p.stderr[-800:])
    return p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""


def public_info(port):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/api/public-info/", timeout=10) as r:
        return json.loads(r.read())


def scenario(sid, title, requirement):
    def deco(fn):
        def run():
            started = time.time()
            entry = {"id": sid, "title": title, "requirement": requirement, "status": "fallida", "detail": "",
                     "started": datetime.datetime.now().isoformat(timespec="seconds")}
            try:
                detail = fn()
                entry["status"] = "exitosa"
                entry["detail"] = detail or ""
            except Skip as s:
                entry["status"] = "omitida"
                entry["detail"] = str(s)
            except Exception as exc:
                entry["detail"] = f"{exc}\n{traceback.format_exc()[-1500:]}"
            entry["seconds"] = round(time.time() - started)
            RESULTS.append(entry)
            print(f"[{entry['status'].upper():8}] {sid} {title} ({entry['seconds']} s)\n           {entry['detail'][:300]}",
                  flush=True)
        run.sid = sid
        return run
    return deco


class Skip(Exception):
    pass


def cleanup_all():
    projects = set(sh("docker ps -a --format '{{.Label \"com.docker.compose.project\"}}'", check=False).split())
    projects |= set(sh("docker volume ls --format '{{.Label \"com.docker.compose.project\"}}'", check=False).split())
    for proj in sorted(p for p in projects if p.startswith("bklabstock-")):
        ids = sh(f"docker ps -aq --filter label=com.docker.compose.project={proj}", check=False)
        if ids:
            sh(f"docker rm -f {' '.join(ids.split())}", check=False)
        vols = sh(f"docker volume ls -q --filter label=com.docker.compose.project={proj}", check=False)
        if vols:
            sh(f"docker volume rm {' '.join(vols.split())}", check=False)
        sh(f"docker network rm {proj}_default", check=False)
    for p in ("/var/opt/bk-labstock", "/etc/bk-labstock", "/srv/bklab-personalizado", "/srv/bklab-respaldo-externo"):
        shutil.rmtree(p, ignore_errors=True)


def install_cfg(**kw):
    cfg = {"install_type": "quick", "lab": {"lab_name": "Laboratorio Clínico BKLAB", "institution_name": "BKLAB"},
           "server_name": "inventario", "admin": ADMIN}
    cfg.update(kw)
    return cfg


def make_payload(version, broken_migration=False):
    """Copia del programa con otra versión (para probar actualizaciones) y sus imágenes re-etiquetadas."""
    dest = Path(tempfile.mkdtemp(prefix=f"payload-{version}-")) / "payload"
    shutil.copytree(REPO, dest, ignore=shutil.ignore_patterns(".git", "node_modules", ".venv", "__pycache__", "installer",
                                                              "e2e", "dist", "build"))
    s = dest / "backend/config/settings.py"
    s.write_text(re.sub(r'APP_VERSION = "[^"]+"', f'APP_VERSION = "{version}"', s.read_text()))
    tmp = Path(tempfile.mkdtemp())
    docker_lines = [f"FROM bk-labstock-backend:{BASE}", "USER root",
                    f"RUN sed -i 's/^APP_VERSION = .*/APP_VERSION = \"{version}\"/' /app/config/settings.py"]
    if broken_migration:
        mig = sorted((dest / "backend/apps/core/migrations").glob("00*.py"))[-1].stem
        (dest / "backend/apps/core/migrations/0099_prueba_falla.py").write_text(
            "from django.db import migrations\n\n\ndef boom(apps, schema_editor):\n"
            "    raise RuntimeError('Migración de prueba que falla a propósito')\n\n\n"
            f"class Migration(migrations.Migration):\n    dependencies = [('core', '{mig}')]\n"
            "    operations = [migrations.RunPython(boom, migrations.RunPython.noop)]\n")
        # La migración debe estar dentro de la imagen.
        shutil.copy(dest / "backend/apps/core/migrations/0099_prueba_falla.py", tmp)
        docker_lines.append("COPY 0099_prueba_falla.py /app/apps/core/migrations/")
    docker_lines.append("USER labstock")
    # Imagen derivada con la versión nueva (equivale a construir el código nuevo sin volver a descargar todo).
    (tmp / "Dockerfile").write_text("\n".join(docker_lines) + "\n")
    sh(f"docker build -q -t bk-labstock-backend:{version} {tmp}")
    sh(f"docker tag bk-labstock-web:{BASE} bk-labstock-web:{version}")
    return dest


BASE = None


def main():
    global BASE, ENGINE_CMD
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="resultados-e2e.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--keep", action="store_true", help="no eliminar las instancias de prueba al terminar")
    ap.add_argument("--engine", default="", help="probar el motor empaquetado en lugar del código fuente")
    args = ap.parse_args()
    if args.engine:
        ENGINE_CMD = [args.engine]
    m = re.search(r'APP_VERSION = "([^"]+)"', (REPO / "backend/config/settings.py").read_text())
    BASE = m.group(1)
    if os.geteuid() != 0:
        sys.exit("Ejecute como root (sudo).")

    @scenario("T01", "Instalación limpia (tipo rápida) en Ubuntu 24.04 con Docker previamente instalado",
              "31: instalación limpia en Ubuntu; instalación con Docker previamente instalado; 12: verificación")
    def t01():
        cleanup_all()
        sh("docker volume create otra-app-datos && docker run -d --restart unless-stopped --name otra-app -v otra-app-datos:/datos "
           "redis:7-alpine", check=False)
        res, events = engine("install", params=install_cfg(backups={"enabled": True, "frequency": "daily", "hour": 1,
                                                                    "retention_days": 14}))
        steps = [e for e in events if e["event"] in ("step_done", "step_skipped")]
        checks = res["data"]["checks"]
        assert all(c["ok"] for c in checks), checks
        info = public_info(8080)
        assert info["needs_setup"] is False and info["lab_name"] == "Laboratorio Clínico BKLAB"
        env = Path("/var/opt/bk-labstock/instances/produccion/config/.env")
        assert oct(env.stat().st_mode)[-3:] == "600"
        txt = env.read_text()
        assert re.search(r"^POSTGRES_PASSWORD=[A-Za-z0-9]{40}$", txt, re.M)
        assert ADMIN["password"] not in txt
        for log in Path("/var/opt/bk-labstock/instances/produccion/logs").glob("*.log"):
            assert ADMIN["password"] not in log.read_text(), f"contraseña en {log}"
        ports = sh("docker ps --filter label=com.docker.compose.project=bklabstock-produccion --format '{{.Names}} {{.Ports}}'")
        exposed = [l for l in ports.splitlines() if "0.0.0.0" in l]
        assert all("web" in l for l in exposed), ports
        return (f"{len(steps)} pasos reales, {len(checks)} verificaciones correctas; .env 600 con claves aleatorias; "
                f"contraseña ausente de registros; solo «web» publica puertos. URLs: {res['data']['urls']}")

    @scenario("T02", "Detección de instalación existente (no sobrescribe)", "15: detección de instalaciones existentes")
    def t02():
        res, _ = engine("install", params=install_cfg(), check=False)
        assert not res["ok"] and "ya está instalada" in res["error"]["message"], res
        det, _ = engine("detect", "--no-internet")
        prev = det["data"]["installations"]
        assert prev and prev[0]["id"] == "produccion"
        return f"Rechazo: «{res['error']['message']}». Detección: {prev[0]['name']} {prev[0]['version']}"

    @scenario("T03", "Detener, iniciar y reiniciar", "14 y 31: detención y reinicio")
    def t03():
        engine("stop", "--instance", "produccion")
        try:
            public_info(8080)
            raise AssertionError("sigue respondiendo detenido")
        except OSError:
            pass
        engine("start", "--instance", "produccion")
        assert public_info(8080)["version"] == BASE
        engine("restart", "--instance", "produccion")
        assert public_info(8080)["version"] == BASE
        return "Detenido (sin respuesta HTTP), iniciado y reiniciado con verificación de salud."

    @scenario("T04", "Respaldo verificado (normal y cifrado)", "21 y 31: respaldo")
    def t04():
        manage_shell("produccion", "from apps.catalog.models import Supplier; Supplier.objects.create(legal_name='Proveedor Respaldo SpA'); print('ok')")
        res, _ = engine("backup", "--instance", "produccion", params={})
        f = res["data"]["file"]
        v, _ = engine("verify-backup", "--file", f)
        assert v["data"]["format"] == "bklsbackup-1" and not v["data"]["contains_secrets"]
        res2, _ = engine("backup", "--instance", "produccion", params={"passphrase": "frase-de-prueba-larga-2026"})
        f2 = res2["data"]["file"]
        assert f2.endswith(".enc")
        bad, _ = engine("verify-backup", "--file", f2, params={"passphrase": "otra-frase-incorrecta-123"}, check=False)
        assert not bad["ok"]
        engine("verify-backup", "--file", f2, params={"passphrase": "frase-de-prueba-larga-2026"})
        # Integridad: un byte alterado se detecta
        tmp = Path(f + ".copia")
        shutil.copy(f, tmp)
        shutil.copy(f + ".sha256", str(tmp) + ".sha256")
        data = bytearray(tmp.read_bytes())
        data[len(data) // 2] ^= 0xFF
        tmp.write_bytes(bytes(data))
        Path(str(tmp) + ".sha256").write_text(Path(f + ".sha256").read_text().replace(Path(f).name, tmp.name))
        alt, _ = engine("verify-backup", "--file", str(tmp), check=False)
        assert not alt["ok"]
        tmp.unlink()
        Path(str(tmp) + ".sha256").unlink()
        env = Path("/var/opt/bk-labstock/instances/produccion/config/.env").read_text()
        pw = re.search(r"^POSTGRES_PASSWORD=(.*)$", env, re.M).group(1)
        assert pw.encode() not in Path(f).read_bytes()
        return f"{Path(f).name} y {Path(f2).name}; frase incorrecta y archivo alterado rechazados; sin credenciales internas."

    @scenario("T05", "Restauración (recupera datos eliminados)", "21 y 31: restauración")
    def t05():
        files = sorted(Path("/var/opt/bk-labstock/instances/produccion/backups").glob("*-manual.bklsbackup"))
        manage_shell("produccion", "from apps.catalog.models import Supplier; Supplier.objects.all().delete(); print('ok')")
        assert manage_shell("produccion", "from apps.catalog.models import Supplier; print(Supplier.objects.count())") == "0"
        engine("restore", "--instance", "produccion", "--file", str(files[-1]), params={})
        n = manage_shell("produccion", "from apps.catalog.models import Supplier; print(Supplier.objects.filter(legal_name='Proveedor Respaldo SpA').count())")
        assert n == "1"
        safety = list(Path("/var/opt/bk-labstock/safety-backups/produccion").glob("*antes-de-restaurar*"))
        assert safety
        return f"Proveedor recuperado; respaldo de seguridad previo: {safety[0].name}"

    @scenario("T06", "Instalación en carpeta personalizada con puerto ocupado (instancia de pruebas)",
              "31: carpeta personalizada; puertos ocupados; 27: instancias múltiples")
    def t06():
        blocker = socket.socket()
        blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        blocker.bind(("0.0.0.0", 8100))
        blocker.listen()
        cfg = install_cfg(install_type="custom", instance_id="pruebas", name="BK-LabStock Pruebas",
                          data_dir="/srv/bklab-personalizado", ports={"http": 8100, "https": 8543}, mode="local")
        try:
            res, _ = engine("install", params=cfg, check=False)
            assert not res["ok"] and res["error"]["code"] == "BKL-120", res
            suggestion = res["error"]["solution"]
        finally:
            blocker.close()
        cfg["ports"] = {"http": 8101, "https": 8543}
        engine("install", "--resume", params=cfg)
        assert Path("/srv/bklab-personalizado/instances/pruebas/config/.env").exists()
        assert public_info(8101)["version"] == BASE and public_info(8080)["version"] == BASE
        lst, _ = engine("list")
        assert {i["id"] for i in lst["data"]} >= {"produccion", "pruebas"}
        return f"Puerto 8100 ocupado detectado (BKL-120, «{suggestion}»); reanudado en 8101; dos instancias independientes."

    @scenario("T07", "Instancia local no accesible desde la red", "10: acceso solo desde este computador")
    def t07():
        res, _ = engine("verify", "--instance", "pruebas")
        c = {x["key"]: x for x in res["data"]["checks"]}
        if "local_only" not in c:
            raise Skip("No hay IP de red distinta de 127.0.0.1 en este equipo.")
        assert c["local_only"]["ok"], c["local_only"]
        bind = sh("docker ps --filter name=bklabstock-pruebas-web --format '{{.Ports}}'")
        assert "127.0.0.1:8101" in bind, bind
        return f"{c['local_only']['detail']} Publicación: {bind}"

    @scenario("T08", "Reparación (contenedor eliminado, archivo dañado, permisos de .env)", "17 y 31: reparación")
    def t08():
        root = Path("/var/opt/bk-labstock/instances/produccion")
        sh("docker rm -f bklabstock-produccion-worker-1 bklabstock-produccion-web-1")
        compose = root / "app" / BASE / "frontend" / "Caddyfile"
        compose.write_text("roto")
        os.chmod(root / "config/.env", 0o644)
        res, _ = engine("repair", "--instance", "produccion", params={})
        acts = res["data"]["actions"]
        assert res["data"]["ok"], acts
        assert oct((root / "config/.env").stat().st_mode)[-3:] == "600"
        assert "reverse_proxy" in compose.read_text()
        assert public_info(8080)["needs_setup"] is False
        return "; ".join(f"{a['problem']} → {a['action']}" for a in acts)

    @scenario("T09", "Reseteo de configuración del servidor (nivel 1)", "18 y 31: reseteo de configuración")
    def t09():
        before = manage_shell("produccion", "from apps.catalog.models import Supplier; print(Supplier.objects.count())")
        env = Path("/var/opt/bk-labstock/instances/produccion/config/.env")
        secret = re.search(r"^DJANGO_SECRET_KEY=(.*)$", env.read_text(), re.M).group(1)
        txt = env.read_text().replace("SESSION_IDLE_MINUTES=30", "SESSION_IDLE_MINUTES=5")
        env.write_text(txt)
        engine("reset", "--instance", "produccion", "--level", "1", params={})
        new = env.read_text()
        assert "SESSION_IDLE_MINUTES=30" in new and secret in new
        after = manage_shell("produccion", "from apps.catalog.models import Supplier; print(Supplier.objects.count())")
        assert before == after
        return f"Valores técnicos restablecidos, claves conservadas, datos intactos ({after} proveedores)."

    @scenario("T10", "Reseteo de preferencias (nivel 2) con autenticación y confirmación", "18, 19")
    def t10():
        manage_shell("produccion", "from apps.core.models import SystemSetting; SystemSetting.put('primary_color','#ff0000'); print('ok')")
        bad, _ = engine("reset", "--instance", "produccion", "--level", "2",
                        params={"credentials": {"username": "jorge", "password": "mala-clave-123"}, "confirmation": "RESETEAR"},
                        check=False)
        assert not bad["ok"] and bad["error"]["code"] == "BKL-320"
        nocf, _ = engine("reset", "--instance", "produccion", "--level", "2",
                         params={"credentials": CREDS, "confirmation": "resetear"}, check=False)
        assert not nocf["ok"]
        engine("reset", "--instance", "produccion", "--level", "2", params={"credentials": CREDS, "confirmation": "RESETEAR"})
        color = manage_shell("produccion", "from apps.core.models import SystemSetting; print(SystemSetting.get('primary_color'))")
        assert color == "#3368c6"  # predeterminado desde 1.5.0 (azul institucional)
        log = Path("/var/opt/bk-labstock/instances/produccion/logs/operaciones.log").read_text()
        assert "Nivel 2" in log and "Autenticación rechazada" in log
        return "Clave incorrecta y confirmación incorrecta rechazadas; preferencias restablecidas; operación registrada."

    @scenario("T11", "Reseteo selectivo (nivel 3) con análisis de dependencias", "18 y 31: reseteo selectivo")
    def t11():
        manage_shell("produccion", "from django.core.management import call_command; call_command('seed_demo', admin_user='jorge'); print('ok')")
        plan, _ = engine("reset-plan", "--instance", "produccion", "--level", "3", "--groups", "catalogo")
        assert plan["data"]["allowed"] is False and plan["data"]["blockers"]
        res, _ = engine("reset", "--instance", "produccion", "--level", "3",
                        params={"groups": ["catalogo"], "credentials": CREDS, "confirmation": "RESETEAR"}, check=False)
        assert not res["ok"]
        plan2, _ = engine("reset-plan", "--instance", "produccion", "--level", "3", "--groups", "movimientos")
        assert plan2["data"]["allowed"], plan2
        engine("reset", "--instance", "produccion", "--level", "3",
               params={"groups": ["movimientos"], "credentials": CREDS, "confirmation": "RESETEAR"})
        counts = manage_shell("produccion", "from apps.inventory.models import StockMovement, Lot; from apps.catalog.models import Product; "
                                            "print(StockMovement._base_manager.count(), Lot.objects.count(), Product.objects.count())")
        mov, lots, prods = map(int, counts.split())
        assert mov == 0 and lots > 0 and prods > 0
        return (f"«catalogo» bloqueado ({len(plan['data']['blockers'])} dependencias); «movimientos» arrastra «inventario» "
                f"y se aplica: 0 movimientos, {lots} lotes y {prods} productos conservados.")

    @scenario("T12", "Política administrativa que desactiva el reseteo selectivo", "19: política en producción")
    def t12():
        engine("set-policy", "--instance", "produccion", params={"policy": {"allow_selective_reset": False}, "credentials": CREDS})
        res, _ = engine("reset", "--instance", "produccion", "--level", "3",
                        params={"groups": ["notificaciones"], "credentials": CREDS, "confirmation": "RESETEAR"}, check=False)
        assert not res["ok"] and "política" in res["error"]["message"].lower()
        engine("set-policy", "--instance", "produccion", params={"policy": {"allow_selective_reset": True}, "credentials": CREDS})
        return "Reseteo selectivo rechazado por la política y vuelto a habilitar."

    @scenario("T13", "Actualización conservando datos", "16 y 31: actualización conservando datos")
    def t13():
        before = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        new = BASE.rsplit(".", 1)[0] + "." + str(int(BASE.rsplit(".", 1)[1]) + 1)
        payload = make_payload(new)
        res, _ = engine("update", "--instance", "produccion", "--from-payload", str(payload))
        assert public_info(8080)["version"] == new
        after = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        assert before == after
        meta = json.loads(Path("/var/opt/bk-labstock/instances/produccion/config/instance.json").read_text())
        assert meta["version"] == new and meta["previous_version"] == BASE
        return f"{BASE} → {new}; {after} productos conservados; respaldo previo {Path(res['data']['safety_backup']).name}"

    @scenario("T14", "Recuperación ante una actualización fallida (migración que falla)",
              "16 y 31: recuperación ante actualización fallida")
    def t14():
        cur = public_info(8080)["version"]
        before = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        bad = cur.rsplit(".", 1)[0] + "." + str(int(cur.rsplit(".", 1)[1]) + 1)
        payload = make_payload(bad, broken_migration=True)
        res, events = engine("update", "--instance", "produccion", "--from-payload", str(payload), check=False)
        assert not res["ok"] and res["error"]["code"] == "BKL-312", res
        assert public_info(8080)["version"] == cur
        after = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        assert before == after
        return f"Falló {cur} → {bad} y se revirtió a {cur} con los datos previos ({after} productos)."

    @scenario("T15", "Recuperación después de un reinicio del motor Docker (equivalente a reinicio del equipo)",
              "22 y 31: recuperación después de un reinicio; inicio automático")
    def t15():
        if Path("/run/systemd/system").is_dir():
            raise Skip("Con systemd use un reinicio real de la VM (ver registro).")
        sh("pkill -TERM dockerd; sleep 8", check=False)
        subprocess.Popen(["dockerd"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(60):
            try:
                if public_info(8080)["needs_setup"] is False:
                    break
            except OSError:
                time.sleep(3)
        else:
            raise AssertionError("no volvió tras reiniciar Docker")
        res, _ = engine("verify", "--instance", "produccion")
        assert res["data"]["ok"], res["data"]
        pruebas_running = sh("docker ps -q --filter name=bklabstock-pruebas-web", check=False)
        assert not pruebas_running, "la instancia sin inicio automático no debía arrancar sola"
        engine("start", "--instance", "pruebas")
        return ("Tras detener y reiniciar dockerd, «produccion» (inicio automático activo) volvió sola y verificó OK; "
                "«pruebas» (inicio automático desactivado) quedó detenida, como corresponde, y se inició desde el Manager.")

    @scenario("T16", "Diagnóstico exportado sin secretos", "23: informe sin contraseñas ni tokens")
    def t16():
        out = "/tmp/diagnostico-bklabstock.json"
        engine("diagnose", "--instance", "produccion", "--export", out)
        text = Path(out).read_text()
        env = Path("/var/opt/bk-labstock/instances/produccion/config/.env").read_text()
        for key in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD"):
            val = re.search(rf"^{key}=(.*)$", env, re.M).group(1)
            assert val not in text
        assert ADMIN["password"] not in text
        data = json.loads(text)
        return f"Informe con {len(data.get('checks', []))} comprobaciones y {len(data.get('stats', []))} contenedores; sin secretos."

    @scenario("T17", "Restablecimiento de fábrica (nivel 4)", "18, 19 y 31: restablecimiento de fábrica")
    def t17():
        res, _ = engine("reset", "--instance", "pruebas", "--level", "4",
                        params={"credentials": CREDS, "confirmation": "RESETEAR BK-LABSTOCK  x"}, check=False)
        assert not res["ok"]
        engine("reset", "--instance", "pruebas", "--level", "4",
               params={"credentials": CREDS, "confirmation": "RESETEAR BK-LABSTOCK"})
        assert public_info(8101)["needs_setup"] is True
        assert public_info(8080)["needs_setup"] is False  # la otra instancia no se tocó
        safety = list(Path("/srv/bklab-personalizado/safety-backups/pruebas").glob("*fabrica*"))
        assert safety
        return f"Instancia «pruebas» como nueva (asistente inicial pendiente); «produccion» intacta; respaldo {safety[0].name}"

    @scenario("T18", "Desinstalación conservando datos y reinstalación con recuperación",
              "20 y 31: desinstalación conservando datos; reinstalación y recuperación de datos")
    def t18():
        before = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        engine("uninstall", "--instance", "produccion", "--mode", "keep_data", params={})
        assert not sh("docker ps -aq --filter label=com.docker.compose.project=bklabstock-produccion", check=False)
        vols = sh("docker volume ls -q --filter label=com.docker.compose.project=bklabstock-produccion")
        assert "bklabstock-produccion_db_data" in vols
        engine("reinstall", "--instance", "produccion")
        after = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        assert before == after
        return f"Contenedores eliminados, volúmenes y configuración conservados; reinstalado con {after} productos."

    @scenario("T20", "Instalación con HTTPS interno y exportación del certificado raíz",
              "10: HTTPS; 12: verificación por HTTPS; certificado para los clientes")
    def t20():
        cfg = install_cfg(install_type="custom", instance_id="segura", name="BK-LabStock HTTPS", https="internal",
                          autostart=False, ports={"http": 8280, "https": 8643}, server_name="")
        res, _ = engine("install", params=cfg)
        assert all(c["ok"] for c in res["data"]["checks"]), res["data"]["checks"]
        ca, _ = engine("ca", "--instance", "segura")
        pem = ca["data"]["pem"]
        assert pem.startswith("-----BEGIN CERTIFICATE-----")
        import ssl
        ctx = ssl.create_default_context(cadata=pem)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))
        with opener.open("https://localhost:8643/api/public-info/", timeout=15) as r:
            assert json.loads(r.read())["needs_setup"] is False
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open("https://localhost:8643/", timeout=10)
            raise AssertionError("se aceptó el certificado sin instalar la autoridad interna")
        except urllib.error.URLError:
            pass
        engine("uninstall", "--instance", "segura", "--mode", "full", "--delete-data",
               params={"confirmation": "ELIMINAR TODOS LOS DATOS"})
        return ("Instalado con HTTPS interno; verificación por HTTPS correcta; el certificado raíz exportado valida "
                "https://localhost:8643 y sin él la conexión se rechaza; instancia eliminada.")

    @scenario("T19", "Desinstalación completa con respaldo y protección de otras aplicaciones",
              "20 y 31: desinstalación completa; protección de otras aplicaciones")
    def t19():
        before = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        Path("/srv/bklab-respaldo-externo").mkdir(parents=True, exist_ok=True)
        no, _ = engine("uninstall", "--instance", "produccion", "--mode", "with_backup", "--delete-data",
                       "--backup-dir", "/srv/bklab-respaldo-externo", params={"confirmation": "eliminar"}, check=False)
        assert not no["ok"]
        res, _ = engine("uninstall", "--instance", "produccion", "--mode", "with_backup", "--delete-data",
                        "--backup-dir", "/srv/bklab-respaldo-externo", params={"confirmation": "ELIMINAR TODOS LOS DATOS"})
        left = Path("/var/opt/bk-labstock/instances/produccion")
        assert not left.exists(), f"quedó {left}: {[str(p) for p in left.rglob('*')][:20]}"
        assert not sh("docker volume ls -q --filter label=com.docker.compose.project=bklabstock-produccion", check=False)
        assert "otra-app" in sh("docker ps -a --format '{{.Names}}'"), "se eliminó el contenedor de otra aplicación"
        assert "otra-app-datos" in sh("docker volume ls -q")
        assert public_info(8101)  # la instancia «pruebas» sigue funcionando
        backup_file = res["data"]["backup"]
        # Reinstalación limpia y recuperación desde el respaldo externo (migración a otro equipo)
        engine("install", params=install_cfg(admin={**ADMIN, "username": "temporal"}))
        engine("restore", "--instance", "produccion", "--file", backup_file, params={})
        after = manage_shell("produccion", "from apps.catalog.models import Product; print(Product.objects.count())")
        assert before == after
        return (f"Respaldo en carpeta externa, volúmenes propios eliminados; «otra-app» y su volumen intactos; "
                f"instancia «pruebas» intacta; reinstalado y recuperado ({after} productos).")

    tests = [t01, t02, t03, t04, t05, t06, t07, t08, t09, t10, t11, t12, t13, t14, t15, t16, t17, t18, t19, t20]
    only = set(filter(None, args.only.split(",")))
    for t in tests:
        if not only or t.sid in only:
            t()
    summary = {"ejecutadas": len(RESULTS), "exitosas": sum(r["status"] == "exitosa" for r in RESULTS),
               "fallidas": sum(r["status"] == "fallida" for r in RESULTS),
               "omitidas": sum(r["status"] == "omitida" for r in RESULTS)}
    host = {"os": sh("grep PRETTY_NAME /etc/os-release | cut -d= -f2 | tr -d '\"'"),
            "kernel": sh("uname -r"), "docker": sh("docker version --format '{{.Server.Version}}'"),
            "compose": sh("docker compose version --short"), "date": datetime.datetime.now().isoformat(timespec="seconds"),
            "version": BASE}
    Path(args.out).write_text(json.dumps({"host": host, "summary": summary, "results": RESULTS}, indent=2,
                                         ensure_ascii=False))
    print(json.dumps(summary, ensure_ascii=False))
    sh("docker rm -f otra-app; docker volume rm otra-app-datos", check=False)
    if not args.keep:
        cleanup_all()
        for image in sh("docker images --format '{{.Repository}}:{{.Tag}}'", check=False).split():
            if image.startswith(("bk-labstock-backend:", "bk-labstock-web:")) and not image.endswith(f":{BASE}"):
                sh(f"docker rmi {image}", check=False)
    return 0 if summary["fallidas"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

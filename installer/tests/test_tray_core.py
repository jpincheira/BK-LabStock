"""Pruebas de la lógica de la bandeja (sin Docker ni interfaz). Ejecutar:
python -m pytest installer/tests/test_tray_core.py"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bklab_installer.tray import core  # noqa: E402

P = "bk-labstock"


# ---- VAL-24/25: la bandeja nunca afecta a otras aplicaciones ni borra datos -----------------------------------

@pytest.mark.parametrize("args", [
    ["compose", "-p", P, "ps", "--format", "json"],
    ["compose", "-p", P, "--project-directory", r"C:\BK-LabStock", "-f", r"C:\BK-LabStock\docker-compose.yml", "restart"],
    ["compose", "-p", P, "up", "-d"],
    ["compose", "-p", P, "stop"],
    ["ps", "-a", "--filter", f"label=com.docker.compose.project={P}", "--format", "{{json .}}"],
    ["info", "--format", "{{.ServerVersion}}"],
    ["volume", "inspect", f"{P}_db_data"],
])
def test_allowed_commands(args):
    core.assert_safe(["docker", *args], P)


@pytest.mark.parametrize("args", [
    ["compose", "-p", P, "down"],
    ["compose", "-p", P, "down", "--volumes"],
    ["compose", "-p", P, "down", "-v"],
    ["compose", "-p", P, "rm", "-f"],
    ["compose", "-p", "inventree", "stop"],          # otro proyecto
    ["compose", "stop"],                            # sin proyecto explícito
    ["system", "prune", "-af"],
    ["volume", "prune"],
    ["image", "prune"],
    ["network", "rm", "inventree_default"],
    ["stop", "inventree-server-1"],
    ["ps", "-a"],                                   # consulta sin filtro de proyecto
    ["volume", "inspect", "inventree_data"],
    ["kill", "x"],
])
def test_forbidden_commands(args):
    with pytest.raises(core.UnsafeCommand):
        core.assert_safe(["docker", *args], P)


def test_foreign_project_name_rejected():
    with pytest.raises(core.UnsafeCommand):
        core.assert_safe(["docker", "compose", "-p", "inventree", "ps"], "inventree")


def test_non_docker_command_rejected():
    with pytest.raises(core.UnsafeCommand):
        core.assert_safe(["powershell", "-c", "Stop-Process Docker"], P)


# ---- VAL-26: identificación del proyecto existente (no crear una segunda instancia) -------------------------

def make_install(tmp_path, name="BK-LabStock", env=""):
    d = tmp_path / name
    (d / "scripts").mkdir(parents=True)
    (d / "docker-compose.yml").write_text("# LabStock Manager\nservices:\n  backend:\n", encoding="utf-8")
    (d / ".env").write_text(env, encoding="utf-8")
    return d


def test_project_from_env_file(tmp_path):
    d = make_install(tmp_path, env="POSTGRES_PASSWORD=x\nCOMPOSE_PROJECT_NAME=labstock_prod\n")
    assert core.detect_project(str(d), ps_rows=[]) == ("labstock_prod", ".env")


def test_project_from_existing_containers_of_this_folder(tmp_path):
    d = make_install(tmp_path)
    rows = [{"com.docker.compose.project": "inventree", "com.docker.compose.project.working_dir": r"C:\BKLab\inventree"},
            {"com.docker.compose.project": "labstock-viejo", "com.docker.compose.project.working_dir": str(d)}]
    assert core.detect_project(str(d), ps_rows=rows)[0] == "labstock-viejo"


def test_project_defaults_to_normalized_folder_name(tmp_path):
    d = make_install(tmp_path, name="BK-LabStock")
    assert core.detect_project(str(d), ps_rows=[]) == ("bk-labstock", "nombre de la carpeta")


def test_inventree_folder_is_never_a_labstock_install(tmp_path):
    d = make_install(tmp_path, name="inventree")
    assert not core.is_labstock_dir(d)


def test_install_dir_is_configurable(tmp_path):
    d = make_install(tmp_path, name="OtraCarpeta")
    cfg = core.Config(install_dir=str(d))
    assert core.find_install_dir(cfg) == str(d)
    t = core.resolve_target(cfg, registry_loader=lambda: (_ for _ in ()).throw(RuntimeError()))
    assert t.kind == "scripts" and t.project == "otracarpeta" and t.url == "http://localhost:8080"


def test_configured_project_is_kept(tmp_path):
    d = make_install(tmp_path, env="LABSTOCK_PORT=8090\n")
    t = core.resolve_target(core.Config(install_dir=str(d), project="bk-labstock"))
    assert t.project == "bk-labstock" and t.url == "http://localhost:8090"


# ---- VAL-23: estado y colores -----------------------------------------------------------------------------

def ps_line(service, state="running", status="Up 5 minutes"):
    return json.dumps({"Names": f"{P}-{service}-1", "State": state, "Status": status, "Ports": "",
                       "Labels": f"com.docker.compose.project={P},com.docker.compose.service={service}"})


def test_parse_ps_and_colors():
    out = "\n".join([ps_line("db", status="Up (healthy)"), ps_line("redis"), ps_line("backend", status="Up (healthy)"),
                     ps_line("worker"), ps_line("web")])
    rows = core.parse_ps(out)
    assert [r["service"] for r in rows] == list(core.SERVICES)
    assert core.compute_color(True, rows, True) == core.GREEN               # verde: operativo
    assert core.compute_color(True, rows, False) == core.RED                # contenedores arriba pero backend no responde
    assert core.compute_color(False, rows, True) == core.RED                # Docker Desktop caído: no disponible
    assert core.compute_color(True, [], False) == core.GREY                 # gris: detenido
    assert core.compute_color(True, rows, True, busy=True) == core.YELLOW    # amarillo: operación en curso
    partial = core.parse_ps("\n".join([ps_line("db"), ps_line("redis"), ps_line("backend", status="Up (health: starting)")]))
    assert core.compute_color(True, partial, False) == core.YELLOW          # iniciando
    stopped = core.parse_ps("\n".join([ps_line(s, state="exited", status="Exited (0)") for s in core.SERVICES]))
    assert core.compute_color(True, stopped, False) == core.GREY
    no_web = core.parse_ps("\n".join([ps_line(s, status="Up (healthy)") for s in core.SERVICES if s != "web"]))
    assert core.compute_color(True, no_web, False) == core.RED


def test_tooltip_is_short_and_complete():
    st = core.Status(color=core.GREEN, docker="en ejecución", version="1.5.0", last_backup="09-12-2026 02:00")
    t = core.Target("scripts", P, r"C:\BK-LabStock", "http://localhost:8080", "", "")
    tip = st.tooltip(t)
    assert len(tip) <= 127 and "1.5.0" in tip and "localhost:8080" in tip and "Docker" in tip


# ---- operaciones: solo scripts y comandos del proyecto ----------------------------------------------------

def test_operations_use_existing_scripts_and_project(tmp_path):
    d = make_install(tmp_path)
    t = core.resolve_target(core.Config(install_dir=str(d), project="bk-labstock"))
    for action, script in (("start", "start.ps1"), ("stop", "stop.ps1"), ("backup", "backup.ps1"),
                           ("healthcheck", "healthcheck.ps1")):
        op = core.operation(t, action)
        assert op["cmd"][-1].endswith(script) and op["env"]["COMPOSE_PROJECT_NAME"] == "bk-labstock"
    restart = core.operation(t, "restart")["docker"]
    core.assert_safe(["docker", *restart], t.project)
    assert core.operation(t, "update")["interactive"] is True  # la persona confirma en la consola


def test_config_roundtrip(tmp_path):
    path = tmp_path / "c.json"
    cfg = core.Config(install_dir="X", autostart_services=True)
    cfg.remember("Respaldo: completado")
    cfg.save(path)
    loaded = core.Config.load(path)
    assert loaded.install_dir == "X" and loaded.autostart_services and loaded.history


def test_last_backup(tmp_path):
    assert core.last_backup(str(tmp_path)) == ""
    (tmp_path / "labstock-1.dump").write_bytes(b"x")
    assert core.last_backup(str(tmp_path))

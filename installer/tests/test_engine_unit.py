"""Pruebas unitarias del motor (sin Docker). Ejecutar: python -m pytest installer/tests/test_engine_unit.py"""
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bklab_installer.engine import backup, log  # noqa: E402
from bklab_installer.engine.errors import CATALOG, EngineError  # noqa: E402
from bklab_installer.engine.install import normalize  # noqa: E402
from bklab_installer.engine.instance import EnvFile  # noqa: E402
from bklab_installer.engine.paths import validate_dir, validate_instance_id  # noqa: E402


def test_redact_hides_registered_and_assigned_secrets():
    log.add_secret("s3cr3t-valor-largo")
    text = log.redact('x s3cr3t-valor-largo POSTGRES_PASSWORD=abc123 {"password": "zzz"} DJANGO_SECRET_KEY: k')
    assert "s3cr3t-valor-largo" not in text
    assert "abc123" not in text and '"zzz"' not in text and " k" not in text.split("DJANGO_SECRET_KEY:")[1][:2]


@pytest.mark.parametrize("value", ["produccion", "pruebas-2", "demo"])
def test_instance_id_valid(value):
    assert validate_instance_id(value) == value


@pytest.mark.parametrize("value", ["", "Produccion", "1abc", "a b", "../x", "x" * 21])
def test_instance_id_invalid(value):
    with pytest.raises(EngineError) as exc:
        validate_instance_id(value)
    assert exc.value.code == "BKL-131"


@pytest.mark.parametrize("value", ["relativa/carpeta", "/", "/etc", "/usr", "/tmp"])
def test_validate_dir_rejects(value):
    with pytest.raises(EngineError) as exc:
        validate_dir(value)
    assert exc.value.code == "BKL-130"


def test_validate_dir_accepts_subfolder(tmp_path):
    assert validate_dir(tmp_path / "bk") == tmp_path / "bk"


def test_envfile_keeps_comments_and_rejects_newlines(tmp_path):
    p = tmp_path / ".env"
    p.write_text("# comentario\nA=1\n")
    env = EnvFile(p)
    env.set("A", "2")
    env.set("B", "x")
    env.save()
    assert p.read_text() == "# comentario\nA=2\nB=x\n"
    if os.name != "nt":
        assert (p.stat().st_mode & 0o777) == 0o600
    with pytest.raises(EngineError):
        env.set("C", "a\nD=b")


def test_backup_encryption_roundtrip_and_wrong_passphrase(tmp_path):
    src, enc, dec = tmp_path / "a.bin", tmp_path / "a.enc", tmp_path / "a.out"
    src.write_bytes(os.urandom(300_000))
    backup.encrypt_file(src, enc, "frase-de-prueba-larga")
    assert enc.read_bytes()[:5] == backup.MAGIC[:5]
    backup.decrypt_file(enc, dec, "frase-de-prueba-larga")
    assert dec.read_bytes() == src.read_bytes()
    with pytest.raises(EngineError) as exc:
        backup.decrypt_file(enc, tmp_path / "b.out", "otra-frase-incorrecta")
    assert exc.value.code == "BKL-302"


def test_normalize_defaults_and_validation(tmp_path):
    cfg = normalize({"install_type": "demo", "install_dir": str(tmp_path / "app"), "data_dir": str(tmp_path / "d"),
                     "lab": {"lab_name": "Lab"}, "admin": {"username": "jefe", "email": "a@b.cl",
                                                          "password": "Clave-Segura-123"}})
    assert cfg["instance_id"] == "demo" and cfg["ports"] == {"http": 8090, "https": 8453}
    with pytest.raises(EngineError):
        normalize({"ports": {"http": 8080, "https": 8080}, "install_dir": str(tmp_path / "a"),
                   "data_dir": str(tmp_path / "b")})


def test_error_catalog_documented():
    doc = (Path(__file__).resolve().parents[2] / "docs" / "instalador" / "02_MANUAL_TECNICO.md").read_text()
    for code in CATALOG:
        assert f"| {code} |" in doc, code


# --------------------------------------------------------------------------- WSL2 y reanudación tras reinicio
class _Progress:
    def __init__(self):
        self.lines = []

    def line(self, text):
        self.lines.append(text)


def test_decode_console_utf16_and_utf8():
    from bklab_installer.engine import proc

    assert proc.decode_console("Versión predeterminada: 2\r\n".encode("utf-16-le")) == "Versión predeterminada: 2\r\n"
    assert proc.decode_console("mínimo".encode("utf-8")) == "mínimo"
    assert proc.decode_console(b"") == ""


def _fake_wsl(monkeypatch, *, features, status_rc, status_text):
    from bklab_installer.engine import system

    monkeypatch.setattr(system, "IS_WINDOWS", True)
    monkeypatch.setattr(system, "wsl_features", lambda: dict(features))
    monkeypatch.setattr(system, "run_wsl", lambda args, timeout=0: (status_rc, status_text))
    return system


def test_wsl_status_not_installed_message_is_not_ready(monkeypatch):
    system = _fake_wsl(monkeypatch, features={"VirtualMachinePlatform": "Disabled"}, status_rc=0,
                       status_text="El Subsistema de Windows para Linux no está instalado. Para instalarlo, ejecute "
                                   "\"wsl.exe --install\".\nPara obtener más información, visite https://aka.ms/wslinstall")
    st = system.wsl_status()
    assert st["installed"] is False and st["reboot_pending"] is False


def test_wsl_status_pending_and_ready(monkeypatch):
    system = _fake_wsl(monkeypatch, features={"VirtualMachinePlatform": "EnablePending"}, status_rc=0,
                       status_text="Versión predeterminada: 2")
    assert system.wsl_status()["reboot_pending"] is True and system.wsl_status()["installed"] is False
    system = _fake_wsl(monkeypatch, features={"VirtualMachinePlatform": "Enabled",
                                              "Microsoft-Windows-Subsystem-Linux": "Enabled"},
                       status_rc=0, status_text="Versión predeterminada: 2")
    st = system.wsl_status()
    assert st["installed"] is True and st["default_v2"] is True


def _deps_env(monkeypatch, tmp_path, states):
    """Simula Windows: `states` es la lista de respuestas sucesivas de wsl_status()."""
    from bklab_installer.engine import deps, system

    calls = {"dism": [], "wsl": [], "resume": 0}
    seq = iter(states)
    last = {}

    def status():
        nonlocal last
        last = next(seq, last)
        return last

    monkeypatch.setattr(deps, "IS_WINDOWS", True)
    monkeypatch.setattr(system, "wsl_status", status)
    monkeypatch.setattr(system, "run_wsl", lambda args, timeout=0: (calls["wsl"].append(args) or (0, "ok")))
    monkeypatch.setattr(deps.proc, "run", lambda cmd, **kw: (calls["dism"].append(cmd) or (3010, "")))
    monkeypatch.setattr(deps, "register_resume", lambda: calls.__setitem__("resume", calls["resume"] + 1))
    monkeypatch.setattr(deps, "_reboot_marker", lambda: tmp_path / "reinicio.txt")
    return deps, system, calls


def test_install_wsl_enables_features_then_asks_reboot_once(monkeypatch, tmp_path):
    off = {"installed": False, "features": {"VirtualMachinePlatform": "Disabled",
                                            "Microsoft-Windows-Subsystem-Linux": "Disabled"}}
    deps, system, calls = _deps_env(monkeypatch, tmp_path, [off])
    with pytest.raises(deps.RebootRequired):
        deps.install_wsl(_Progress())
    assert [c[3] for c in calls["dism"]] == ["/FeatureName:VirtualMachinePlatform",
                                             "/FeatureName:Microsoft-Windows-Subsystem-Linux"]
    assert calls["resume"] == 1 and calls["wsl"] == []


def test_install_wsl_after_reboot_installs_package_without_new_reboot(monkeypatch, tmp_path):
    on = {"VirtualMachinePlatform": "Enabled", "Microsoft-Windows-Subsystem-Linux": "Enabled"}
    deps, system, calls = _deps_env(monkeypatch, tmp_path, [{"installed": False, "features": on},
                                                           {"installed": True, "features": on}])
    deps.install_wsl(_Progress())  # no lanza: no pide otro reinicio
    assert calls["dism"] == [] and calls["wsl"][0] == ["--update", "--web-download"] and calls["resume"] == 0


def test_install_wsl_never_loops_after_reboot(monkeypatch, tmp_path):
    on = {"VirtualMachinePlatform": "Enabled", "Microsoft-Windows-Subsystem-Linux": "Enabled"}
    bad = {"installed": False, "features": on, "status_code": 1, "text": "no instalado"}
    deps, system, calls = _deps_env(monkeypatch, tmp_path, [bad])
    monkeypatch.setattr(system, "boot_id", lambda: 100)
    with pytest.raises(deps.RebootRequired):  # primera vez: se pide reiniciar
        deps.install_wsl(_Progress())
    monkeypatch.setattr(system, "boot_id", lambda: 200)  # el equipo se reinició
    with pytest.raises(EngineError) as exc:
        deps.install_wsl(_Progress())
    assert exc.value.code == "BKL-112" and "wsl --update" in exc.value.solution


def test_pending_install_keeps_options_without_secrets(monkeypatch, tmp_path):
    from bklab_installer.engine import install

    monkeypatch.setattr(install, "_pending_path", lambda: tmp_path / "pendiente.json")
    cfg = {"instance_id": "produccion", "lab": {"lab_name": "Laboratorio Clínico"},
           "admin": {"username": "jefatura", "password": "Secreta-123456"},
           "backups": {"enabled": True, "passphrase": "frase-muy-larga-secreta"}}
    install.save_pending(cfg)
    text = (tmp_path / "pendiente.json").read_text(encoding="utf-8")
    assert "Secreta-123456" not in text and "frase-muy-larga-secreta" not in text
    got = install.load_pending()
    assert got["lab"]["lab_name"] == "Laboratorio Clínico" and got["admin"] == {"username": "jefatura"}
    assert cfg["admin"]["password"] == "Secreta-123456"  # no altera la configuración en uso


def test_docker_config_without_credential_store(monkeypatch, tmp_path):
    from bklab_installer.engine import system

    user = tmp_path / "usuario" / ".docker"
    (user / "contexts" / "meta" / "abc").mkdir(parents=True)
    (user / "contexts" / "meta" / "abc" / "meta.json").write_text('{"Name":"desktop-linux"}')
    (user / "cli-plugins").mkdir()
    original = {"auths": {"https://index.docker.io/v1/": {}}, "credsStore": "desktop",
                "credHelpers": {"x": "wincred"}, "currentContext": "desktop-linux"}
    (user / "config.json").write_text(json.dumps(original))
    monkeypatch.setenv("BKLAB_REGISTRY_DIR", str(tmp_path / "reg"))
    monkeypatch.setenv("BKLAB_DOCKER_CONFIG_ORIG", str(user))
    monkeypatch.setenv("DOCKER_CONFIG", "x")
    dst = system.isolate_docker_credentials(force=True)
    cfg = json.loads((dst / "config.json").read_text())
    assert "credsStore" not in cfg and "credHelpers" not in cfg and cfg["auths"] == {}
    assert cfg["currentContext"] == "desktop-linux" and str(user / "cli-plugins") in cfg["cliPluginsExtraDirs"]
    assert (dst / "contexts" / "meta" / "abc" / "meta.json").is_file()
    assert os.environ["DOCKER_CONFIG"] == str(dst)
    assert json.loads((user / "config.json").read_text()) == original  # la configuración del usuario no se toca

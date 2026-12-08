"""Pruebas unitarias del motor (sin Docker). Ejecutar: python -m pytest installer/tests/test_engine_unit.py"""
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

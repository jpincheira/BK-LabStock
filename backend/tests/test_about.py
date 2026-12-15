"""«Acerca de» (sección 34): versión instalada, autoría, repositorio e información de compilación."""
import json

import pytest
from django.conf import settings

from apps.core.models import SystemSetting
from apps.organization import about

from rest_framework.test import APIClient

from .conftest import World


@pytest.fixture
def w(db):
    return World()


def test_about_is_available_to_any_authenticated_user_and_matches_installed_version(w):
    assert APIClient().get("/api/about/").status_code in (401, 403)  # exige sesión
    for user in (w.operator, w.auditor, w.admin):  # sin permisos administrativos
        r = w.client(user).get("/api/about/")
        assert r.status_code == 200
    data = r.json()
    assert data["version"] == settings.APP_VERSION == data["technical"]["version"] == data["technical"]["backend_version"]
    assert data["software"] == "BK-LabStock" and data["subtitle"] == "Gestión de inventario y muestras"
    assert data["author"] == {"role": "Conceptualización y dirección del proyecto por",
                              "name": "TM. Jorge Pincheira Torres", "country": "Chile"}
    # Solo los nombres de las herramientas: sin presentar a sus fabricantes como responsables del software.
    assert data["ai"] == [{"name": "ChatGPT"}, {"name": "Claude"}]
    assert data["copyright"] == {"holder": "Jorge Pincheira Torres", "since": 2026}
    assert data["links"]["repository"] == "https://github.com/jpincheira/BK-LabStock"
    # 1.7.1: la ventana es solo informativa; sin eslogan, descripción ni enlaces adicionales.
    assert set(data) == {"software", "subtitle", "author", "ai", "copyright", "version", "app_name", "customized_name",
                         "links", "technical"}
    assert set(data["links"]) <= {"repository", "license"}
    assert "openai" not in r.content.decode().lower() and "anthropic" not in r.content.decode().lower()


def test_about_version_is_consistent_across_backend_frontend_and_installer():
    root = settings.BASE_DIR.parent
    package = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert package["version"] == settings.APP_VERSION


def test_about_license_link_only_when_a_real_license_file_exists(w, tmp_path, monkeypatch):
    root = settings.BASE_DIR.parent
    real = any((root / n).is_file() for n in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCIA", "LICENCIA.md", "COPYING"))
    links = w.client(w.operator).get("/api/about/").json()["links"]
    assert ("license" in links) == real
    monkeypatch.setattr(about, "build_info", lambda: {"license": "LICENSE"})
    assert about.about_payload()["links"]["license"].endswith("/blob/main/LICENSE")


def test_about_credits_survive_institutional_personalization(w):
    SystemSetting.put("app_name", "Inventario Hospital Regional")
    data = w.client(w.operator).get("/api/about/").json()
    assert data["app_name"] == "Inventario Hospital Regional" and data["customized_name"] is True
    assert data["software"] == "BK-LabStock" and data["author"]["name"] == "TM. Jorge Pincheira Torres"
    assert data["links"]["repository"] == about.REPOSITORY


def test_about_technical_info_omits_unknown_and_never_exposes_sensitive_data(w, monkeypatch):
    monkeypatch.setattr(about, "build_info", lambda: {})
    monkeypatch.delenv("BKLAB_INSTALL_TYPE", raising=False)
    tech = w.client(w.operator).get("/api/about/").json()["technical"]
    assert "commit" not in tech and "build_date" not in tech and "build_number" not in tech  # sin valores ficticios
    monkeypatch.setattr(about, "build_info", lambda: {"commit": "abc1234", "build_date": "2026-12-14", "packaged": True})
    r = w.client(w.operator).get("/api/about/")
    tech = r.json()["technical"]
    assert tech["commit"] == "abc1234" and tech["build_date"] == "2026-12-14" and "Instalador" in tech["install_type"]
    assert set(tech) <= {"software", "version", "backend_version", "build_number", "build_date", "commit", "install_type"}
    text = r.content.decode().lower()
    for secret in (settings.SECRET_KEY.lower(), settings.DATABASES["default"]["PASSWORD"].lower(), "password", "token",
                   "secret", "database", w.operator.username, "127.0.0.1", "localhost"):
        assert not secret or secret not in text


def test_build_info_reads_file_and_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(about, "BACKEND_DIR", tmp_path)
    for env in ("BKLAB_GIT_COMMIT", "BKLAB_BUILD_DATE", "BKLAB_BUILD_NUMBER"):
        monkeypatch.delenv(env, raising=False)
    assert about.build_info() == {}
    (tmp_path / "build_info.json").write_text(json.dumps({"commit": "0123456789abcdef", "build_date": "2026-12-01",
                                                           "build_number": "", "packaged": True}))
    assert about.build_info() == {"commit": "0123456", "build_date": "2026-12-01", "packaged": True}
    monkeypatch.setenv("BKLAB_GIT_COMMIT", "fedcba9876543210")
    assert about.build_info()["commit"] == "fedcba9"
    (tmp_path / "build_info.json").write_text("no es json")
    assert about.build_info() == {"commit": "fedcba9"}


def test_about_has_no_update_check(w, monkeypatch):
    """1.7.1: la comprobación de actualizaciones es de BK-LabStock Manager. La aplicación web no la ofrece ni hace
    conexiones salientes al consultar «Acerca de»."""
    import urllib.request

    def no_network(*args, **kwargs):
        raise AssertionError("«Acerca de» no debe abrir conexiones salientes")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    c = w.client(w.operator)
    assert c.get("/api/about/").status_code == 200
    assert c.post("/api/about/check-updates/").status_code == 404
    assert not hasattr(about, "CheckUpdatesView") and not hasattr(about, "fetch_latest_release")

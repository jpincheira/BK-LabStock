"""«Acerca de» (sección 34): versión instalada, autoría, enlaces, información técnica y comprobación manual."""
import json
import urllib.error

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
    assert data["software"] == "BK-LabStock" and data["subtitle"] == "Laboratory Inventory & Sample Management"
    assert data["tagline"] == "Sistema integral de gestión de laboratorios"
    assert data["author"] == {"role": "Conceptualización, diseño y dirección del proyecto",
                              "name": "TM. Jorge Pincheira Torres", "country": "Chile"}
    assert data["ai"] == [{"name": "ChatGPT", "by": "OpenAI"}, {"name": "Claude", "by": "Anthropic"}]
    assert data["copyright"] == {"holder": "Jorge Pincheira Torres", "since": 2026}
    assert data["links"]["repository"] == "https://github.com/jpincheira/BK-LabStock"
    assert data["links"]["releases"].endswith("/releases") and data["links"]["issues"].endswith("/issues")
    assert data["links"]["documentation"].endswith("#readme")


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


def _release(tag, **extra):
    return lambda timeout=6: {"tag": tag, "url": f"https://github.com/jpincheira/BK-LabStock/releases/tag/{tag}",
                              "published_at": "2027-01-01T00:00:00Z", "prerelease": False, "draft": False, **extra}


def test_check_updates_states(w, monkeypatch):
    c = w.client(w.operator)
    assert APIClient().post("/api/about/check-updates/").status_code in (401, 403)
    monkeypatch.setattr(about, "fetch_latest_release", _release(f"v{settings.APP_VERSION}"))
    assert c.post("/api/about/check-updates/").json() == {"status": "up_to_date", "installed": settings.APP_VERSION,
                                                          "latest": settings.APP_VERSION}
    monkeypatch.setattr(about, "fetch_latest_release", _release("v1.6.0"))
    assert c.post("/api/about/check-updates/").json()["status"] == "up_to_date"
    monkeypatch.setattr(about, "fetch_latest_release", _release("v99.0.0"))
    data = c.post("/api/about/check-updates/").json()
    assert data["status"] == "update_available" and data["latest"] == "99.0.0" and data["url"].endswith("/releases/tag/v99.0.0")
    # No se anuncian versiones preliminares ni etiquetas no reconocidas.
    monkeypatch.setattr(about, "fetch_latest_release", _release("v99.0.0", prerelease=True))
    assert c.post("/api/about/check-updates/").json()["status"] == "unavailable"
    monkeypatch.setattr(about, "fetch_latest_release", _release("nightly"))
    assert c.post("/api/about/check-updates/").json()["status"] == "unavailable"


@pytest.mark.parametrize("error", [urllib.error.URLError("sin red"), TimeoutError(), OSError("dns"), ValueError("json")])
def test_check_updates_handles_missing_connectivity(w, monkeypatch, error):
    def offline(timeout=6):
        raise error
    monkeypatch.setattr(about, "fetch_latest_release", offline)
    r = w.client(w.operator).post("/api/about/check-updates/")
    assert r.status_code == 200 and r.json() == {"status": "unavailable", "installed": settings.APP_VERSION}


def test_update_check_sends_no_local_data(w, monkeypatch):
    """La consulta es un GET a la API pública de versiones: sin cuerpo, sin credenciales y sin datos de la instalación."""
    seen = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return json.dumps({"tag_name": "v1.7.0", "html_url": "https://example.invalid/r"}).encode()

    def fake_urlopen(req, timeout=None):
        seen.update(url=req.full_url, method=req.get_method(), data=req.data, headers=dict(req.header_items()), timeout=timeout)
        return FakeResponse()

    SystemSetting.put("app_name", "Hospital Secreto")
    monkeypatch.setattr(about.urllib.request, "urlopen", fake_urlopen)
    assert w.client(w.operator).post("/api/about/check-updates/").json()["status"] == "up_to_date"
    assert seen["url"] == "https://api.github.com/repos/jpincheira/BK-LabStock/releases/latest"
    assert seen["method"] == "GET" and seen["data"] is None and seen["timeout"] and seen["timeout"] <= 10
    assert set(seen["headers"]) == {"Accept", "User-agent"}
    sent = json.dumps(seen).lower()
    for private in ("hospital", w.operator.username, settings.APP_VERSION, "authorization", "cookie"):
        assert private not in sent


def test_parse_version():
    assert about.parse_version("v1.7.0") == (1, 7, 0) and about.parse_version("1.7") == (1, 7, 0)
    assert about.parse_version("v1.10.0") > about.parse_version("v1.9.9")
    assert about.parse_version("1.7.0-rc1") is None and about.parse_version("") is None and about.parse_version(None) is None

"""Genera el «payload»: el programa BK-LabStock que instala el instalador (sin el instalador mismo).

    python installer/tools/build_payload.py --out dist/payload [--tar dist/BK-LabStock-Payload-vX.Y.Z.tar.gz]

Incluye docker-compose.yml, .env.example, backend, frontend, scripts y docs. Excluye dependencias locales
(node_modules, .venv), datos y secretos."""
import argparse
import re
import shutil
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INCLUDE = ["docker-compose.yml", ".env.example", "README.md", "backend", "frontend", "scripts", "docs"]
IGNORE = shutil.ignore_patterns(".git", "node_modules", ".venv", "__pycache__", "*.pyc", ".env", "dist", "build",
                                "staticfiles", "media", ".pytest_cache", "*.log")


def version():
    text = (REPO / "backend" / "config" / "settings.py").read_text(encoding="utf-8")
    return re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M).group(1)


def build_info():
    """Datos de compilación para «Acerca de». Solo se incluye lo que realmente se conoce; nada se inventa."""
    import datetime
    import os
    import subprocess

    info = {"version": version(), "packaged": True,
            "build_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    commit = os.environ.get("GITHUB_SHA")
    if not commit:
        try:
            commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                                    check=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            commit = ""
    if commit:
        info["commit"] = commit[:7]
    if os.environ.get("GITHUB_RUN_NUMBER"):
        info["build_number"] = os.environ["GITHUB_RUN_NUMBER"]
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCIA", "LICENCIA.md", "COPYING"):
        if (REPO / name).is_file():
            info["license"] = name
            break
    return info


def write_build_info(out):
    import json

    (Path(out) / "backend" / "build_info.json").write_text(json.dumps(build_info(), ensure_ascii=False, indent=2),
                                                         encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--tar")
    ap.add_argument("--print-version", action="store_true", help="solo imprime la versión de la aplicación")
    a = ap.parse_args()
    if a.print_version or not a.out:
        print(version())
        return
    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for item in INCLUDE:
        src = REPO / item
        if src.is_dir():
            shutil.copytree(src, out / item, ignore=IGNORE)
        else:
            shutil.copy2(src, out / item)
    for secret in out.rglob(".env"):
        secret.unlink()
    write_build_info(out)
    if a.tar:
        with tarfile.open(a.tar, "w:gz") as tar:
            tar.add(out, arcname=f"bk-labstock-{version()}")
    print(version())


if __name__ == "__main__":
    main()

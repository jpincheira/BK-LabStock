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
    if a.tar:
        with tarfile.open(a.tar, "w:gz") as tar:
            tar.add(out, arcname=f"bk-labstock-{version()}")
    print(version())


if __name__ == "__main__":
    main()

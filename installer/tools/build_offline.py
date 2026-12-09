"""Genera el paquete sin conexión: las imágenes Docker de una versión en un solo archivo, con su SHA-256.

    sudo python installer/tools/build_offline.py --version 1.4.0 --out dist/BK-LabStock-Offline-v1.4.0-x86_64.tar

Las imágenes de la aplicación se construyen con los Dockerfile oficiales del repositorio (si no existen ya
con esa etiqueta); las de PostgreSQL y Redis se descargan de Docker Hub. El instalador detecta el archivo
junto a sí, verifica el SHA-256 y lo carga con «docker load» sin acceder a Internet."""
import argparse
import hashlib
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
THIRD_PARTY = ["postgres:17-alpine", "redis:7-alpine"]


def run(*cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def exists(tag):
    return subprocess.run(["docker", "image", "inspect", tag], capture_output=True).returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rebuild", action="store_true")
    a = ap.parse_args()
    backend, web = f"bk-labstock-backend:{a.version}", f"bk-labstock-web:{a.version}"
    if a.rebuild or not exists(backend):
        run("docker", "build", "--pull", "-t", backend, str(REPO / "backend"))
    if a.rebuild or not exists(web):
        run("docker", "build", "--pull", "-t", web, str(REPO / "frontend"))
    for img in THIRD_PARTY:
        if a.rebuild or not exists(img):
            run("docker", "pull", img)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    run("docker", "save", "-o", str(out), backend, web, *THIRD_PARTY)
    h = hashlib.sha256()
    with open(out, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    out.chmod(0o644)
    Path(str(out) + ".sha256").write_text(f"{h.hexdigest()}  {out.name}\n")
    print(f"{out} ({out.stat().st_size // (1 << 20)} MB) sha256={h.hexdigest()}")


if __name__ == "__main__":
    main()

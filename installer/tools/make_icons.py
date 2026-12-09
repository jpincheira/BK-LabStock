"""Genera los íconos (PNG y ICO) a partir del logotipo SVG de BK-LabStock."""
import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
SVG = ROOT / "bklab_installer" / "gui" / "logo.svg"


def render(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    QSvgRenderer(QByteArray(SVG.read_bytes())).render(p)
    p.end()
    return img


def main():
    QGuiApplication(sys.argv[:1])
    out = ROOT / "packaging"
    render(256).save(str(out / "linux" / "bk-labstock.png"))
    render(256).save(str(out / "windows" / "bk-labstock.ico"))
    render(512).save(str(out / "macos" / "bk-labstock.png"))
    print("íconos generados")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Genera los formatos de la documentación a partir de los archivos Markdown de docs/.

  - docs/18_VALIDACION_FUNCIONAL.md: tabla de pruebas (desde docs/validacion/pruebas.json)
  - docs/validacion/protocolo_validacion.xlsx: lista de verificación descargable
  - frontend/public/manuales/: HTML de cada documento, PDF, índice para el centro de ayuda y el Excel

Uso (desde la carpeta del programa, con el entorno de desarrollo del backend):
  backend/.venv/bin/python scripts/build-docs.py           # todo, incluidos los PDF (requiere Chrome/Chromium)
  backend/.venv/bin/python scripts/build-docs.py --no-pdf
Requiere los paquetes «markdown» y «openpyxl» (backend/requirements-dev.txt).
"""
import html
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import markdown
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = ROOT / "frontend" / "public" / "manuales"

ORDER = [
    "00_INICIO_RAPIDO", "01_REQUISITOS", "02_INSTALACION_WINDOWS", "03_INSTALACION_LINUX",
    "04_CONFIGURACION_INICIAL", "05_CONFIGURACION_RED", "06_USUARIOS_Y_PERMISOS", "07_CONFIGURACION_INVENTARIO",
    "08_CODIGOS_DE_BARRAS", "09_IMPRESION_ETIQUETAS", "10_CONFIGURACION_EMAIL", "11_PERSONALIZACION",
    "12_MANUAL_USUARIO", "13_MANUAL_ADMINISTRADOR", "14_RESPALDOS_Y_RESTAURACION", "15_ACTUALIZACIONES",
    "16_RESOLUCION_DE_PROBLEMAS", "17_MANTENIMIENTO", "18_VALIDACION_FUNCIONAL", "19_DOCUMENTACION_API",
    "20_SEGURIDAD", "21_RECEPCION_POR_ESCANEO", "22_MARCAS_PROVEEDORES_Y_MIGRACION", "23_SOLICITUDES_Y_APROBACION_DE_COMPRAS",
    "24_RECEPCION_CONTRA_ORDEN_DE_COMPRA", "25_INVENTARIO_FISICO_POR_ESCANEO", "26_APLICACION_DE_BANDEJA",
    "27_ACTUALIZACION_A_1.5.0", "28_ALMACENAMIENTO_DE_MUESTRAS",
    "29_ORGANIZACION_DEL_LABORATORIO", "30_ACTUALIZACION_A_1.7.0", "CAMBIOS", "ESTADO",
]
XLSX_NAME = "protocolo_validacion.xlsx"


def version():
    m = re.search(r'APP_VERSION = "([^"]+)"', (ROOT / "backend/config/settings.py").read_text())
    return m.group(1) if m else "?"


def slugify(value, separator="-"):
    """Anclas al estilo de GitHub: minúsculas, sin puntuación, espacios → guiones (conserva tildes)."""
    value = unicodedata.normalize("NFC", value).strip().lower()
    value = "".join(ch for ch in value if ch.isalnum() or ch in " -_")
    return value.replace(" ", separator)


# --- 1. Protocolo de validación ---------------------------------------------------------------
def build_validation():
    tests = json.loads((DOCS / "validacion/pruebas.json").read_text(encoding="utf-8"))
    cell = lambda s: str(s).replace("|", "\\|")
    rows = ["| ID | Área | Crítica | Descripción | Procedimiento | Resultado esperado |", "|---|---|---|---|---|---|"]
    rows += [f"| {t['id']} | {cell(t['area'])} | {'**Sí**' if t['critica'] else 'No'} | {cell(t['descripcion'])} | "
             f"{cell(t['procedimiento'])} | {cell(t['esperado'])} |" for t in tests]
    doc = DOCS / "18_VALIDACION_FUNCIONAL.md"
    text = doc.read_text(encoding="utf-8")
    start, end = "<!-- PRUEBAS:INICIO", "<!-- PRUEBAS:FIN -->"
    head, rest = text.split(start, 1)
    first_line, _ = rest.split("\n", 1)
    _, tail = rest.split(end, 1)
    total, critical = len(tests), sum(t["critica"] for t in tests)
    summary = f"{total} pruebas, {critical} críticas.\n\n"
    doc.write_text(f"{head}{start}{first_line}\n{summary}" + "\n".join(rows) + f"\n{end}{tail}", encoding="utf-8")

    wb = Workbook()
    ws = wb.active
    ws.title = "Pruebas"
    headers = ["Identificador", "Área", "Crítica", "Descripción", "Procedimiento", "Resultado esperado",
               "Resultado obtenido", "Estado", "Observaciones", "Fecha", "Responsable", "Supervisor"]
    widths = [12, 16, 8, 30, 55, 45, 35, 13, 30, 12, 18, 18]
    thin = Side(style="thin", color="BBBBBB")
    ws.append(headers)
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(row=1, column=i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F766E")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[c.column_letter].width = w
    for t in tests:
        ws.append([t["id"], t["area"], "Sí" if t["critica"] else "No", t["descripcion"], t["procedimiento"],
                   t["esperado"], "", "", "", "", "", ""])
    for row in ws.iter_rows(min_row=1, max_row=len(tests) + 1):
        for c in row:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            if c.row > 1:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"Aprobado,Rechazado,No aplica"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"H2:H{len(tests) + 1}")
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:L{len(tests) + 1}"

    s = wb.create_sheet("Resumen", 0)
    s.column_dimensions["A"].width, s.column_dimensions["B"].width = 42, 40
    n = len(tests) + 1
    lines = [
        ("Protocolo de validación — LabStock Manager", None),
        ("Versión del software", version()),
        ("Laboratorio", ""), ("Dirección de acceso validada", ""), ("Servidor (equipo y sistema operativo)", ""),
        ("Fecha de inicio", ""), ("Fecha de término", ""), (None, None),
        ("Pruebas totales", f"=COUNTA(Pruebas!A2:A{n})"),
        ("Pruebas críticas", f'=COUNTIF(Pruebas!C2:C{n},"Sí")'),
        ("Aprobadas", f'=COUNTIF(Pruebas!H2:H{n},"Aprobado")'),
        ("Rechazadas", f'=COUNTIF(Pruebas!H2:H{n},"Rechazado")'),
        ("No aplica", f'=COUNTIF(Pruebas!H2:H{n},"No aplica")'),
        ("Críticas aprobadas", f'=COUNTIFS(Pruebas!C2:C{n},"Sí",Pruebas!H2:H{n},"Aprobado")'),
        ("¿Apto para producción? (todas las críticas aprobadas)",
         f'=IF(COUNTIFS(Pruebas!C2:C{n},"Sí",Pruebas!H2:H{n},"Aprobado")=COUNTIF(Pruebas!C2:C{n},"Sí"),"SÍ","NO")'),
        (None, None), ("Responsable (nombre y firma)", ""), ("Supervisor (nombre y firma)", ""), ("Fecha de aprobación", ""),
    ]
    for label, value in lines:
        s.append([label, value])
    s["A1"].font = Font(bold=True, size=14)
    for r in range(2, len(lines) + 1):
        s.cell(row=r, column=1).font = Font(bold=True)
        if s.cell(row=r, column=1).value:
            s.cell(row=r, column=2).border = Border(bottom=thin)
    path = DOCS / "validacion" / XLSX_NAME
    wb.save(path)
    return path


# --- 2. HTML, índice y PDF --------------------------------------------------------------------
CSS = """
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;max-width:900px;margin:2rem auto;padding:0 1.2rem;color:#1e293b;line-height:1.55}
h1{color:#0f766e;border-bottom:2px solid #0f766e;padding-bottom:.3rem}h2{margin-top:2rem;border-bottom:1px solid #e2e8f0}
code{background:#f1f5f9;padding:.1rem .3rem;border-radius:4px;font-size:.92em}pre{background:#0f172a;color:#e2e8f0;padding:.8rem;border-radius:6px;overflow-x:auto}
pre code{background:none;color:inherit;padding:0}table{border-collapse:collapse;width:100%;margin:1rem 0;font-size:.92em}
th,td{border:1px solid #cbd5e1;padding:.35rem .5rem;text-align:left;vertical-align:top}th{background:#f1f5f9}
blockquote{border-left:4px solid #f59e0b;background:#fffbeb;margin:1rem 0;padding:.5rem 1rem}a{color:#0f766e}
.pie{margin-top:3rem;font-size:.8em;color:#64748b;border-top:1px solid #e2e8f0;padding-top:.5rem}
@media print{body{max-width:none;margin:0}pre{white-space:pre-wrap}a{color:inherit}h2{break-after:avoid}tr{break-inside:avoid}}
"""


def convert(md_text, link):
    md = markdown.Markdown(extensions=["tables", "pymdownx.superfences", "toc", "sane_lists"],
                           extension_configs={"toc": {"slugify": slugify}})
    body = md.convert(md_text)

    def fix(m):
        target = m.group(1)
        if re.match(r"^(https?:|mailto:|#)", target):
            return m.group(0)
        name, _, anchor = target.partition("#")
        stem = Path(name).stem
        if name.endswith(".md") and stem in ORDER:
            return f'href="{link(stem, anchor)}"'
        if name.endswith(XLSX_NAME):
            return f'href="/manuales/{XLSX_NAME}"'
        return m.group(0)

    body = re.sub(r'href="([^"]+)"', fix, body)
    sections = []
    for tok in md.toc_tokens:
        stack = [tok]
        while stack:
            t = stack.pop(0)
            sections.append({"id": t["id"], "title": html.unescape(t["name"]), "level": t["level"]})
            stack[0:0] = t["children"]
    return body, sections


def plain_text(body):
    text = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def section_texts(body):
    """Texto de cada sección (h2/h3) para el buscador."""
    parts = re.split(r'(<h[23] id="[^"]+">)', body)
    out, current = {}, None
    for p in parts:
        m = re.match(r'<h[23] id="([^"]+)">', p)
        if m:
            current = m.group(1)
            out[current] = ""
        elif current:
            out[current] += plain_text(p) + " "
    return out


def build_html(pdf=True):
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "html").mkdir(parents=True)
    (OUT / "pdf").mkdir()
    v = version()
    index = {"version": v, "docs": []}
    for stem in ORDER:
        src = DOCS / f"{stem}.md"
        text = src.read_text(encoding="utf-8")
        title = re.search(r"^# (.+)$", text, re.M).group(1).strip()
        standalone, sections = convert(text, lambda s, a: f"{s}.html" + (f"#{a}" if a else ""))
        in_app, _ = convert(text, lambda s, a: f"/ayuda/{s}" + (f"#{a}" if a else ""))
        page = (f'<!DOCTYPE html><html lang="es-CL"><head><meta charset="utf-8"><title>{html.escape(title)} — LabStock Manager</title>'
                f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>{standalone}'
                f'<p class="pie">LabStock Manager {v} · {html.escape(title)}</p></body></html>')
        (OUT / "html" / f"{stem}.html").write_text(page, encoding="utf-8")
        texts = section_texts(in_app)
        index["docs"].append({
            "slug": stem, "title": title, "html": in_app, "pdf": f"/manuales/pdf/{stem}.pdf",
            "sections": [{**s, "text": texts.get(s["id"], "")[:4000]} for s in sections],
        })
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    shutil.copy(DOCS / "validacion" / XLSX_NAME, OUT / XLSX_NAME)
    if pdf:
        chrome = next((c for c in ("google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
        if not chrome:
            sys.exit("No se encontró Chrome/Chromium para generar los PDF (use --no-pdf).")
        for stem in ORDER:
            subprocess.run([chrome, "--headless", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={OUT / 'pdf' / f'{stem}.pdf'}", (OUT / "html" / f"{stem}.html").as_uri()],
                           check=True, capture_output=True, timeout=120)
    return index


if __name__ == "__main__":
    xlsx = build_validation()
    idx = build_html(pdf="--no-pdf" not in sys.argv)
    print(f"Protocolo: {xlsx.relative_to(ROOT)}")
    print(f"{len(idx['docs'])} documentos en {OUT.relative_to(ROOT)} (versión {idx['version']})")

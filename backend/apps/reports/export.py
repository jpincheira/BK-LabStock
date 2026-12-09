import csv
import datetime
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm

from apps.core import pdf


def _text(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value.normalize():f}".replace(".", ",")
    return str(value)


def _safe(value):
    """Evita la inyección de fórmulas al abrir el archivo en una planilla."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def to_csv(columns, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_safe(_text(c)) for c in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(title, columns, rows, meta):
    wb = Workbook()
    ws = wb.active
    ws.title = "Informe"
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=13)
    for label, value in meta:
        ws.append([label, value])
    ws.append([])
    ws.append(columns)
    header_row = ws.max_row
    for cell in ws[header_row]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([float(c) if isinstance(c, Decimal) else _safe(c) if isinstance(c, str) else c for c in row])
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    for i, col in enumerate(columns, 1):
        width = max([len(str(col))] + [len(_text(r[i - 1])) for r in rows[:200]])
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), 50)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf(title, columns, rows, meta, *, user, signatures=False):
    width = 261 * mm
    weights = [max(len(str(c)), *(min(len(_text(r[i])), 40) for r in rows[:300])) if rows else len(str(c))
               for i, c in enumerate(columns)]
    total = sum(weights) or 1
    story = [pdf.field_grid(meta, columns=2)] if meta else []
    story.append(pdf.Spacer(1, 6))
    if rows:
        story.append(pdf.data_table(columns, [[_text(c) for c in r] for r in rows],
                                    col_widths=[width * w / total for w in weights]))
    else:
        story.append(pdf.p("No hay registros que coincidan con los filtros."))
    story.append(pdf.Spacer(1, 6))
    story.append(pdf.p(f"{len(rows)} registro(s).", pdf.LABEL))
    if signatures:
        story.append(pdf.signatures("Revisado por", "Aprobado por"))
    return pdf.build(title, story, user=user, pagesize=landscape(A4))

"""Informes PDF con encabezado institucional, numeración de páginas y espacio de firmas."""
import io

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import SystemSetting

styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=12)
LABEL = ParagraphStyle("label", parent=BODY, textColor=colors.HexColor("#555555"), fontSize=8)
H2 = ParagraphStyle("h2", parent=styles["Heading3"], fontSize=10, spaceBefore=8, spaceAfter=3)


def p(text, style=BODY):
    text = "" if text is None else str(text)
    return Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace("\n", "<br/>") or "—", style)


def field_grid(pairs, columns=2):
    """Tabla de pares etiqueta/valor."""
    cells = [[p(label, LABEL), p(value)] for label, value in pairs]
    rows = []
    for i in range(0, len(cells), columns):
        row = []
        for cell in cells[i:i + columns]:
            row += cell
        row += [""] * (columns * 2 - len(row))
        rows.append(row)
    width = 174 * mm / columns
    t = Table(rows, colWidths=[width * 0.32, width * 0.68] * columns)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    return t


def data_table(header, rows, col_widths=None, align_right=()):
    t = Table([[p(h, LABEL) for h in header]] + [[p(c) for c in row] for row in rows], colWidths=col_widths,
              repeatRows=1)
    style = [("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#333333")),
             ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#cccccc")),
             ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for col in align_right:
        style.append(("ALIGN", (col, 0), (col, -1), "RIGHT"))
    t.setStyle(TableStyle(style))
    return t


def signatures(*labels):
    line = "_" * 30
    t = Table([[line] * len(labels), [p(x, LABEL) for x in labels]], colWidths=[174 * mm / len(labels)] * len(labels))
    t.setStyle(TableStyle([("ALIGN", (0, 0), (-1, -1), "CENTER"), ("TOPPADDING", (0, 0), (-1, 0), 28)]))
    return t


def build(title, story, *, user=None, subtitle=""):
    lab = SystemSetting.get("lab_name") or SystemSetting.get("app_name")
    issued = timezone.localtime().strftime("%d-%m-%Y %H:%M")
    who = (user.get_full_name() or user.get_username()) if user else ""

    def frame(canvas, doc):
        canvas.saveState()
        w, h = A4
        canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(18 * mm, h - 15 * mm, lab)
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 18 * mm, h - 15 * mm, f"Emitido: {issued}" + (f" · {who}" if who else ""))
        canvas.setStrokeColor(colors.HexColor("#999999"))
        canvas.line(18 * mm, h - 17 * mm, w - 18 * mm, h - 17 * mm)
        canvas.drawString(18 * mm, 10 * mm, title)
        canvas.drawRightString(w - 18 * mm, 10 * mm, f"Página {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=24 * mm,
                            bottomMargin=18 * mm, title=title)
    head = [Paragraph(title, styles["Title"])]
    if subtitle:
        head.append(p(subtitle, LABEL))
    head.append(Spacer(1, 6))
    doc.build(head + story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

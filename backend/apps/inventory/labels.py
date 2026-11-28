"""Etiquetas en PDF: una etiqueta por página (impresora térmica) u hoja Carta/A4 en cuadrícula."""
import io

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128, qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas


def _fit(c, text, font, size, max_width):
    while c.stringWidth(text, font, size) > max_width and len(text) > 4:
        text = text[:-2].rstrip() + "…"
    return text


def _draw_label(c, x, y, w, h, data):
    """Dibuja una etiqueta con su esquina inferior izquierda en (x, y)."""
    pad = 1.5 * mm
    qr_size = min(h - 2 * pad, w * 0.38)
    widget = qr.QrCodeWidget(data["code"], barLevel="M")
    b = widget.getBounds()
    scale = qr_size / (b[2] - b[0])
    d = Drawing(qr_size, qr_size, transform=[scale, 0, 0, scale, 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, x + pad, y + h - pad - qr_size)

    tx = x + pad + qr_size + pad
    tw = w - (tx - x) - pad
    size = max(5.5, min(8, h / mm / 4.2))
    line = size * 1.2
    ty = y + h - pad - size
    c.setFont("Helvetica-Bold", size)
    c.drawString(tx, ty, _fit(c, data["name"], "Helvetica-Bold", size, tw))
    c.setFont("Helvetica", size)
    for text in data["lines"]:
        ty -= line
        if ty < y + pad:
            break
        c.drawString(tx, ty, _fit(c, text, "Helvetica", size, tw))
    # Código de barras lineal bajo el texto cuando hay espacio suficiente.
    bar_h = ty - (y + pad) - size - 1 * mm
    if bar_h >= 4 * mm and tw >= 22 * mm:
        bar = code128.Code128(data["code"], barHeight=min(bar_h, 9 * mm), barWidth=0.25 * mm, quiet=False)
        if bar.width <= tw:
            bar.drawOn(c, tx, y + pad + size)
            c.setFont("Helvetica", size - 1)
            c.drawString(tx, y + pad, data["code"])


def lot_label_data(lot, fields=None):
    exp = lot.effective_expiry
    lines = [f"Lote: {lot.lot_number}", f"Vence: {exp:%d-%m-%Y}" if exp else "Sin vencimiento"]
    if lot.product.catalog_number:
        lines.append(f"Ref.: {lot.product.catalog_number}")
    if lot.opened_at:
        lines.append(f"Abierto: {lot.opened_at:%d-%m-%Y}")
    return {"code": lot.internal_code, "name": lot.product.name, "lines": lines}


def location_label_data(location):
    return {"code": location.code, "name": location.name, "lines": [location.section.name, location.get_type_display()]}


def render(labels, *, width_mm=50, height_mm=25, copies=1, sheet=False):
    """Devuelve los bytes del PDF. `sheet=True` distribuye las etiquetas en una hoja A4."""
    w, h = width_mm * mm, height_mm * mm
    buf = io.BytesIO()
    items = [d for d in labels for _ in range(copies)]
    if sheet:
        c = canvas.Canvas(buf, pagesize=A4)
        pw, ph = A4
        margin, gap = 8 * mm, 2 * mm
        cols = max(1, int((pw - 2 * margin + gap) // (w + gap)))
        rows = max(1, int((ph - 2 * margin + gap) // (h + gap)))
        for i, data in enumerate(items):
            pos = i % (cols * rows)
            if i and pos == 0:
                c.showPage()
            col, row = pos % cols, pos // cols
            _draw_label(c, margin + col * (w + gap), ph - margin - (row + 1) * h - row * gap, w, h, data)
    else:
        c = canvas.Canvas(buf, pagesize=(w, h))
        for i, data in enumerate(items):
            if i:
                c.showPage()
            _draw_label(c, 0, 0, w, h, data)
    c.setTitle("Etiquetas LabStock")
    c.save()
    return buf.getvalue()

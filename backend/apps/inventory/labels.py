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


def _draw_label(c, x, y, w, h, data, style=None):
    """Dibuja una etiqueta con su esquina inferior izquierda en (x, y)."""
    style = style or {}
    pad = 1.5 * mm
    tx = x + pad
    if style.get("show_qr", True):
        qr_size = min(h - 2 * pad, w * 0.38)
        widget = qr.QrCodeWidget(data["code"], barLevel="M")
        b = widget.getBounds()
        scale = qr_size / (b[2] - b[0])
        d = Drawing(qr_size, qr_size, transform=[scale, 0, 0, scale, 0, 0])
        d.add(widget)
        renderPDF.draw(d, c, x + pad, y + h - pad - qr_size)
        tx += qr_size + pad
    tw = w - (tx - x) - pad
    size = float(style.get("font_size") or max(5.5, min(8, h / mm / 4.2)))
    line = size * 1.2
    ty = y + h - pad - size
    if style.get("header"):
        c.setFont("Helvetica", size - 1)
        c.drawString(tx, ty, _fit(c, style["header"], "Helvetica", size - 1, tw))
        ty -= line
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
    if style.get("show_barcode", True) and bar_h >= 4 * mm and tw >= 22 * mm:
        bar = code128.Code128(data["code"], barHeight=min(bar_h, 9 * mm), barWidth=0.25 * mm, quiet=False)
        if bar.width <= tw:
            bar.drawOn(c, tx, y + pad + size)
            c.setFont("Helvetica", size - 1)
            c.drawString(tx, y + pad, data["code"])


DEFAULT_LOT_FIELDS = ["lot_number", "expiry", "catalog_number", "opened"]
DEFAULT_LOCATION_FIELDS = ["section", "type"]


def _d(v):
    return f"{v:%d-%m-%Y}" if v else ""


def _custom_values(entity, data, prefix):
    """Campos personalizados marcados «en etiquetas» como líneas «Nombre: valor»."""
    from apps.custom.fields import definitions, display_value
    out = {}
    for d in definitions(entity):
        if d.in_labels:
            v = display_value(d, (data or {}).get(d.key))
            out[f"{prefix}{d.key}"] = f"{d.label}: {v}" if v else ""
    return out


def label_custom_options(kind):
    from apps.custom.fields import definitions
    if kind == "lot":
        return [(f"cf.{d.key}", f"Lote: {d.label}") for d in definitions("lot") if d.in_labels] + \
               [(f"pcf.{d.key}", f"Producto: {d.label}") for d in definitions("product") if d.in_labels]
    return [(f"cf.{d.key}", d.label) for d in definitions("location") if d.in_labels]


def lot_label_data(lot, fields=None):
    p = lot.product
    exp = lot.effective_expiry
    temp = ""
    if p.temp_min is not None or p.temp_max is not None:
        temp = f"{p.temp_min if p.temp_min is not None else '…'} a {p.temp_max if p.temp_max is not None else '…'} °C"
    values = {
        "lot_number": f"Lote: {lot.lot_number}",
        "expiry": f"Vence: {exp:%d-%m-%Y}" if exp else "Sin vencimiento",
        "catalog_number": f"Ref.: {p.catalog_number}" if p.catalog_number else "",
        "internal_code": f"Cód.: {p.internal_code}",
        "manufacturer": p.manufacturer or p.brand,
        "received": f"Recibido: {_d(lot.received_at)}" if getattr(lot, "received_at", None) else "",
        "opened": f"Abierto: {_d(lot.opened_at)}" if lot.opened_at else "",
        "quality": lot.get_quality_status_display(),
        "storage": p.storage_conditions or temp,
        "supplier": str(lot.supplier) if getattr(lot, "supplier_id", None) else "",
        "regulatory": p.regulatory_class if p.regulatory_class != "NA" else "",
    }
    values.update(_custom_values("lot", lot.custom, "cf.") | _custom_values("product", p.custom, "pcf."))
    lines = [values.get(f, "") for f in (fields or DEFAULT_LOT_FIELDS)]
    return {"code": lot.internal_code, "name": p.name, "lines": [t for t in lines if t]}


def location_label_data(location, fields=None):
    values = {
        "section": location.section.name, "type": location.get_type_display(),
        "temperature": (f"{location.temp_min} a {location.temp_max} °C"
                        if location.temp_min is not None and location.temp_max is not None else ""),
        "parent": f"En: {location.parent.code}" if location.parent_id else "",
    }
    values.update(_custom_values("location", location.custom, "cf."))
    lines = [values.get(f, "") for f in (fields or DEFAULT_LOCATION_FIELDS)]
    return {"code": location.code, "name": location.name, "lines": [t for t in lines if t]}


def render(labels, *, width_mm=50, height_mm=25, copies=1, sheet=False, style=None):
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
            _draw_label(c, margin + col * (w + gap), ph - margin - (row + 1) * h - row * gap, w, h, data, style)
    else:
        c = canvas.Canvas(buf, pagesize=(w, h))
        for i, data in enumerate(items):
            if i:
                c.showPage()
            _draw_label(c, 0, 0, w, h, data, style)
    c.setTitle("Etiquetas LabStock")
    c.save()
    return buf.getvalue()

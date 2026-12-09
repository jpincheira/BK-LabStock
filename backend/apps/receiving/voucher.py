"""Comprobante de recepción (PDF) de un borrador confirmado."""
from django.utils import timezone
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from apps.core.pdf import H2, build, data_table, field_grid, p, signatures

from .models import ScanEvent
from .services import summary


def _d(v):
    return v.strftime("%d-%m-%Y") if v else "—"


def build_voucher(draft, user):
    s = summary(draft)
    receipts = ", ".join(r.number for r in draft.receipts.all())
    story = [field_grid([
        ("Recepción", draft.number), ("Ingresos generados", receipts),
        ("Fecha de recepción", _d(draft.received_at)),
        ("Confirmado", timezone.localtime(draft.confirmed_at).strftime("%d-%m-%Y %H:%M") if draft.confirmed_at else "—"),
        ("Responsable", s["responsible"]),
        ("Confirmó", (draft.confirmed_by.get_full_name() or draft.confirmed_by.username) if draft.confirmed_by else "—"),
        ("Proveedor", s["supplier"] or "—"), ("Orden de compra", s["purchase_order"] or "—"),
        ("Factura o guía", draft.document_number or "—"),
        ("Sección(es) de destino", ", ".join(s["sections"]) or "—"),
        ("Temperatura de recepción", f"{draft.reception_temperature} °C" if draft.reception_temperature is not None else "—"),
        ("Embalaje", "Íntegro" if draft.packaging_ok else "Con daños"),
    ], columns=2, total_width=261 * mm)]
    story += [Spacer(1, 4), field_grid([
        ("Escaneos", s["scans"]), ("Productos distintos", s["products"]), ("Lotes distintos", s["lots"]),
        ("Unidades recibidas", s["units"]), ("Filas con advertencias", s["with_warnings"]),
        ("Ubicaciones", ", ".join(s["locations"]) or "—"),
    ], columns=3, total_width=261 * mm)]
    rows = []
    for ln in draft.lines.select_related("product", "location", "unit", "receipt_item__receipt").order_by("line_no"):
        rows.append([ln.line_no, ln.product.name if ln.product else "—", ln.product.catalog_number if ln.product else "",
                     ln.gtin or "—", ln.lot_number, _d(ln.manufacture_date), _d(ln.expiry_date),
                     ln.serial_number or "—", f"{ln.quantity.normalize():f} {ln.unit.name if ln.unit else ''}".strip(),
                     ln.location.code if ln.location else "—",
                     ln.receipt_item.receipt.number if ln.receipt_item_id else "—", ln.get_state_display()])
    story += [p("Productos recibidos", H2), data_table(
        ["N.º", "Producto", "Referencia", "GTIN", "Lote", "Fabricación", "Vencimiento", "Serie", "Cantidad",
         "Ubicación", "Ingreso", "Validación"], rows,
        col_widths=[9 * mm, 48 * mm, 22 * mm, 26 * mm, 22 * mm, 18 * mm, 18 * mm, 18 * mm, 18 * mm, 20 * mm, 20 * mm,
                    22 * mm])]
    if draft.warnings:
        story += [p("Advertencias", H2)] + [p(f"• {w}") for w in draft.warnings]
    scans = draft.scans.filter(status=ScanEvent.Status.COUNTED).select_related("line").order_by("seq")
    story += [p("Códigos originales escaneados", H2), data_table(
        ["#", "Fila", "Código leído", "Formato"],
        [[ev.seq, ev.line.line_no if ev.line else "—", ev.raw_code.replace("\x1d", "<GS>"), ev.symbology]
         for ev in scans], col_widths=[10 * mm, 12 * mm, 175 * mm, 64 * mm])]
    story += [Spacer(1, 10), signatures("Recibió", "Revisó")]
    return build(f"Comprobante de recepción {draft.number}", story, user=user, pagesize=landscape(A4),
                 subtitle="Generado por la recepción por escaneo de códigos de barras.")

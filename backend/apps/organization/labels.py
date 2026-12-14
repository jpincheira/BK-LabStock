"""Etiquetas identificativas de unidades de almacenamiento y compartimentos (reutiliza el generador de inventario).

El código impreso es el código de barras/QR del registro; si no tiene, se le asigna uno estable al imprimir."""
from apps.inventory.labels import render as render_labels

from . import rules as R
from . import services

SIZES = {"62x29": (62, 29), "50x25": (50, 25), "100x50": (100, 50)}


def ensure_barcode(obj, prefix):
    if not obj.barcode:
        obj.barcode = f"{prefix}{obj.pk:06d}"
        obj.save(update_fields=["barcode"])
    return obj.barcode


def unit_label(u):
    r = R.effective(u)
    temp = r.temp_label or services._temp_text(r.temp_min, r.temp_max)
    lines = [u.get_equipment_type_display() if not (u.equipment_type == "other" and u.type_detail) else u.type_detail,
             f"Temperatura nominal: {temp}" if temp else "", r.mode.label, u.get_purpose_display(),
             " → ".join(n.name for n in services.node_chain(u))]
    return {"code": ensure_barcode(u, "UA"), "name": f"{u.code} · {u.name}", "lines": [x for x in lines if x]}


def compartment_label(c):
    r = R.effective(c.equipment, c)
    temp = r.temp_label or services._temp_text(r.temp_min, r.temp_max)
    lines = [c.kind_detail or c.get_kind_display(), services.physical_path(c.equipment, c)["text"],
             f"Temperatura nominal: {temp}" if temp else "", r.mode.label]
    return {"code": ensure_barcode(c, "UC"), "name": f"{c.code} · {c.name}", "lines": [x for x in lines if x]}


def render(units, compartments, size="62x29", sheet=False):
    w, h = SIZES.get(size, SIZES["62x29"])
    data = [unit_label(u) for u in units] + [compartment_label(c) for c in compartments]
    return render_labels(data, width_mm=w, height_mm=h, sheet=sheet)

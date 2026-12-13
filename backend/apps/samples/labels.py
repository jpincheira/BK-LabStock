"""Etiquetas del módulo de muestras. Reutiliza el generador de etiquetas del inventario (QR + Code 128)."""
from apps.inventory.labels import render  # noqa: F401  (se reexporta para las vistas)

from . import services


def rack_label(rack, include_location=False):
    ct = rack.container_type.name if rack.container_type_id else (rack.geometry or {}).get("rack_type") or ""
    lines = [ct, f"{rack.rows} filas × {rack.cols} columnas", f"Creado: {rack.created_date:%d-%m-%Y}", rack.section.name, rack.barcode]
    if include_location and rack.equipment_id:
        lines.append(services.rack_location(rack)["text"])
    return {"code": rack.barcode, "name": rack.display_name, "lines": [x for x in lines if x]}


def sample_label(sample, include_location=False):
    lines = [sample.sample_type.name if sample.sample_type_id else "",
             f"LIS: {sample.external_code}" if sample.external_code else "",
             f"Alícuota de {sample.parent.barcode}" if sample.parent_id else "",
             sample.container_type.name if sample.container_type_id else "",
             f"Almacenada: {sample.stored_at:%d-%m-%Y}" if sample.stored_at else "",
             sample.section.name]
    if include_location and sample.position_id:
        lines.append(f"{sample.position.rack.display_name} · {sample.position.label}")
    return {"code": sample.barcode, "name": sample.barcode, "lines": [x for x in lines if x]}


def equipment_label(e):
    return {"code": e.code, "name": e.name,
            "lines": [x for x in (e.get_equipment_type_display(), e.temperature_label and f"Temperatura nominal: {e.temperature_label}",
                                  services.place_info(e)["text"]) if x]}


def compartment_label(c):
    return {"code": f"{c.equipment.code}-{c.code}", "name": c.name,
            "lines": [c.get_kind_display(), f"En: {c.equipment.name}"] + ([c.temperature_label] if c.temperature_label else [])}


def node_label(n):
    return {"code": n.code, "name": n.name, "lines": [n.get_kind_display(), " / ".join(x.name for x in n.chain()[:-1])]}

"""Catálogos base que el sistema necesita para operar. Son idempotentes y no sobrescriben cambios del usuario."""
from .models import OptionItem, OptionList

EXIT_REASONS = [
    ("consumo_rutinario", "Consumo rutinario", {}),
    ("control_calidad", "Control de calidad", {}),
    ("calibracion", "Calibración", {}),
    ("validacion", "Validación de metodología", {}),
    ("evaluacion_reactivo", "Evaluación de reactivo", {"allow_unreleased": True}),
    ("investigacion", "Investigación", {}),
    ("vencimiento", "Vencimiento", {"disposal": True}),
    ("deterioro", "Deterioro", {"disposal": True}),
    ("derrame", "Derrame", {"disposal": True}),
    ("perdida", "Pérdida", {"disposal": True}),
    ("devolucion_proveedor", "Devolución al proveedor", {"disposal": True}),
]


REJECTION_REASONS = [
    ("stock_suficiente", "Stock suficiente", {}),
    ("falta_presupuesto", "Falta de presupuesto", {}),
    ("no_justificada", "Compra no justificada", {}),
    ("cantidad_excesiva", "Cantidad excesiva", {}),
    ("informacion_incompleta", "Información incompleta", {}),
    ("producto_incorrecto", "Producto incorrecto", {}),
    ("duplicada", "Solicitud duplicada", {}),
    ("otro", "Otro motivo", {"requires_notes": True}),
]


def ensure_purchase_catalogs(OptionList=OptionList, OptionItem=OptionItem, Template=None):
    """Motivos de rechazo de solicitudes de compra y plantillas de notificación iniciales (1.3.0)."""
    from .notification_templates import ensure_templates

    lst, _ = OptionList.objects.get_or_create(
        code="motivos_rechazo_compra", defaults={"name": "Motivos de rechazo de solicitudes de compra",
                                                 "is_system": True})
    for pos, (code, label, behavior) in enumerate(REJECTION_REASONS):
        OptionItem.objects.get_or_create(option_list=lst, code=code,
                                         defaults={"label": label, "position": pos, "behavior": behavior})
    ensure_templates(Template)


def ensure_base_catalogs():
    from apps.catalog.models import UnitOfMeasure

    lst, _ = OptionList.objects.get_or_create(
        code="motivos_egreso", defaults={"name": "Motivos de egreso", "is_system": True}
    )
    for pos, (code, label, behavior) in enumerate(EXIT_REASONS):
        OptionItem.objects.get_or_create(
            option_list=lst, code=code,
            defaults={"label": label, "position": pos, "behavior": behavior, "is_default": pos == 0},
        )
    from apps.catalog.legacy import ensure_lists

    ensure_lists(OptionList, OptionItem)  # temperaturas, equipos, metodologías y motivos de ingreso
    ensure_purchase_catalogs()
    for code, name in [("un", "Unidad"), ("caja", "Caja"), ("kit", "Kit"), ("frasco", "Frasco"), ("ml", "Mililitro"),
                       ("ul", "Microlitro"), ("g", "Gramo"), ("rx", "Reacción"), ("det", "Determinación")]:
        UnitOfMeasure.objects.get_or_create(code=code, defaults={"name": name})

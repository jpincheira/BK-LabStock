"""1.7.0 — Centraliza las ubicaciones en la estructura física compartida (Organización del laboratorio).

Conserva TODOS los registros y sus identificadores. No fusiona nada por nombre:

- Cada equipo de muestras de 1.6.0 queda como unidad de almacenamiento con finalidad «muestras»; si tenía sección,
  uso exclusivo de esa sección; si no, uso general.
- Cada ubicación de inventario raíz de 1.6.0 genera UNA unidad de almacenamiento propia (finalidad «reactivos», uso
  exclusivo de su sección, como en 1.6.0). Si su código ya lo usa un equipo de muestras, recibe el sufijo «-INV»: el
  par aparecerá en la revisión de duplicados para que un administrador decida si son el mismo lugar físico.
- Cada ubicación hija genera un compartimento dentro de la unidad de su raíz, respetando la jerarquía.
- La ubicación de inventario queda enlazada (storage_unit / compartment) y sigue siendo la referencia de saldos,
  movimientos, recepciones, transferencias e inventarios: ninguna de esas tablas se modifica.
- Los saldos conservan su sección (ahora «reserva»). Los movimientos no se tocan (libro inmutable): su sección
  consumidora queda vacía = «no determinada».

Es idempotente (omite lo ya enlazado) y se ejecuta dentro de la transacción de la migración.
"""
from django.db import migrations

MARK = "[migración 1.7.0]"
UNIT_TYPE = {"warehouse": "warehouse", "fridge": "fridge", "freezer": "freezer", "ult_freezer": "ult_freezer",
             "shelf": "shelving", "cabinet": "gabinete"}
TYPE_LABEL = {"drawer": "Cajón", "tray": "Bandeja", "equipment": "Equipo", "quarantine": "Área de cuarentena",
              "other": "Otra"}
COMP_KIND = {"shelf": "shelf", "drawer": "drawer", "tray": "tray"}


def _unique(base, taken, limit=40):
    code, i = base[:limit], 2
    while code in taken:
        suffix = f"-{i}"
        code, i = base[: limit - len(suffix)] + suffix, i + 1
    taken.add(code)
    return code


def forward(apps, schema_editor):
    Location = apps.get_model("inventory", "Location")
    Unit = apps.get_model("samples", "StorageEquipment")
    Comp = apps.get_model("samples", "StorageCompartment")

    # 1) Equipos de muestras existentes.
    for unit in Unit.objects.all():
        if unit.notes.startswith(MARK):
            continue
        unit.purpose = "samples"
        unit.usage_mode = "exclusive" if unit.section_id else "general"
        unit.save(update_fields=["purpose", "usage_mode"])
        if unit.section_id:
            unit.sections.add(unit.section_id)

    # 2) Ubicaciones de inventario → unidades (raíces) y compartimentos (hijas).
    locations = {loc.pk: loc for loc in Location.objects.all().order_by("id")}
    unit_codes = set(Unit.objects.values_list("code", flat=True))

    def root_of(loc):
        seen = set()
        while loc.parent_id and loc.parent_id in locations and loc.pk not in seen:
            seen.add(loc.pk)
            loc = locations[loc.parent_id]
        return loc

    roots = {}
    for loc in locations.values():
        root = root_of(loc)
        roots[loc.pk] = root.pk
        if root.storage_unit_id:
            continue
        code = _unique(root.code if root.code not in unit_codes else f"{root.code[:36]}-INV", unit_codes)
        unit = Unit.objects.create(
            code=code, name=root.name, equipment_type=UNIT_TYPE.get(root.type, "other"),
            type_detail="" if root.type in UNIT_TYPE else TYPE_LABEL.get(root.type, ""),
            temp_min=root.temp_min, temp_max=root.temp_max, is_active=root.is_active, section_id=root.section_id,
            usage_mode="exclusive" if root.section_id else "general", purpose="reagents",
            description=(f"Capacidad: {root.capacity}" if root.capacity else ""),
            notes=f"{MARK} Creada a partir de la ubicación de inventario {root.code}.")
        if root.section_id:
            unit.sections.add(root.section_id)
        if root.responsible_id:
            unit.responsibles.add(root.responsible_id)
        root.storage_unit_id = unit.pk
        root.save(update_fields=["storage_unit"])

    comp_codes = {}
    pending = [loc for loc in locations.values() if roots[loc.pk] != loc.pk and not loc.compartment_id]
    done = {pk for pk, loc in locations.items() if roots[pk] == pk or loc.compartment_id}
    while pending:
        progressed = False
        for loc in list(pending):
            if loc.parent_id not in done:
                continue
            root = locations[roots[loc.pk]]
            parent = locations[loc.parent_id]
            taken = comp_codes.setdefault(root.storage_unit_id, set(
                Comp.objects.filter(equipment_id=root.storage_unit_id).values_list("code", flat=True)))
            own_temp = (loc.temp_min, loc.temp_max) != (root.temp_min, root.temp_max)
            narrower = bool(loc.section_id and loc.section_id != root.section_id and not root.section_id)
            comp = Comp.objects.create(
                equipment_id=root.storage_unit_id, parent_id=parent.compartment_id, code=_unique(loc.code, taken),
                name=loc.name, kind=COMP_KIND.get(loc.type, "compartment"),
                kind_detail="" if loc.type in COMP_KIND else TYPE_LABEL.get(loc.type, ""),
                temp_min=loc.temp_min if own_temp else None, temp_max=loc.temp_max if own_temp else None,
                is_active=loc.is_active, usage_mode="exclusive" if narrower else "inherit", purpose="inherit",
                description=(f"Capacidad: {loc.capacity}" if loc.capacity else ""),
                notes=f"{MARK} Creado a partir de la ubicación de inventario {loc.code}.")
            if narrower:
                comp.sections.add(loc.section_id)
            loc.storage_unit_id, loc.compartment_id = root.storage_unit_id, comp.pk
            loc.save(update_fields=["storage_unit", "compartment"])
            done.add(loc.pk)
            pending.remove(loc)
            progressed = True
        if not progressed:  # jerarquía dañada: no se inventa nada; quedan sin enlazar y conservan su comportamiento
            break


def backward(apps, schema_editor):
    """Desenlaza las ubicaciones y elimina solo las unidades y compartimentos que creó esta migración y que no
    contienen racks. Los datos de inventario no se modifican."""
    Location = apps.get_model("inventory", "Location")
    Unit = apps.get_model("samples", "StorageEquipment")
    Comp = apps.get_model("samples", "StorageCompartment")
    Rack = apps.get_model("samples", "Rack")

    Location.objects.update(storage_unit=None, compartment=None)
    for comp in Comp.objects.filter(notes__startswith=MARK).order_by("-id"):
        if not Rack.objects.filter(compartment=comp).exists() and not Comp.objects.filter(parent=comp).exists():
            comp.delete()
    for unit in Unit.objects.filter(notes__startswith=MARK):
        if not Rack.objects.filter(equipment=unit).exists() and not Comp.objects.filter(equipment=unit).exists():
            unit.delete()


class Migration(migrations.Migration):
    dependencies = [("inventory", "0013_v170_organization"), ("samples", "0003_v170_organization"),
                    ("organization", "0001_v170_organization")]
    operations = [migrations.RunPython(forward, backward)]

"""Servicios de la organización del laboratorio (1.7.0): sincronización con las direcciones de stock, rutas físicas,
árbol, contenido de una ubicación, localización, desactivación, revisión de duplicados y liberación de reservas."""
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, Q

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.samples.models import INHERIT, PURPOSE_KINDS, StorageCompartment, StorageEquipment, StorageNode, UsageMode

from . import rules as R

# Tipo de la unidad o del compartimento → tipo de la dirección de stock (catálogo heredado de 1.6.0).
UNIT_TO_LOCATION_TYPE = {"fridge": "fridge", "freezer": "freezer", "ult_freezer": "ult_freezer", "cold_room": "fridge",
                         "warehouse": "warehouse", "cabinet": "cabinet", "shelving": "shelf", "gabinete": "cabinet",
                         "container": "other", "other": "other"}
COMPARTMENT_TO_LOCATION_TYPE = {"shelf": "shelf", "drawer": "drawer", "tray": "tray", "compartment": "other",
                                "door": "other", "box": "other", "position": "other", "other": "other"}


# ------------------------------------------------------------------ sincronización con inventario

def _unique_location_code(base, exclude_pk=None):
    from apps.inventory.models import Location

    base = (base or "UBI")[:40]
    code, i = base, 2
    while Location.objects.filter(code=code).exclude(pk=exclude_pk).exists():
        suffix = f"-{i}"
        code, i = base[: 40 - len(suffix)] + suffix, i + 1
    return code


def unit_location(unit, create=True):
    """Dirección de stock de la unidad completa (se crea si la unidad admite reactivos)."""
    from apps.inventory.models import Location

    loc = Location.objects.filter(storage_unit=unit, compartment__isnull=True).first()
    if loc is None and create and "reagents" in R.effective(unit).kinds:
        loc = sync_unit(unit, cascade=False)
    return loc


def sync_unit(unit, cascade=True):
    """Crea o actualiza la dirección de stock de una unidad y, con `cascade`, la de sus compartimentos."""
    from apps.inventory.models import Location

    rules = R.effective(unit)
    wants = "reagents" in rules.kinds
    loc = Location.objects.filter(storage_unit=unit, compartment__isnull=True).first()
    if loc is None and wants:
        loc = Location(storage_unit=unit, code=_unique_location_code(unit.code))
    if loc is not None:
        loc.name = unit.name[:120]
        loc.type = UNIT_TO_LOCATION_TYPE.get(unit.equipment_type, "other")
        loc.parent = None
        loc.temp_min, loc.temp_max = rules.temp_min, rules.temp_max
        loc.is_active = rules.active and wants
        loc.save()
    if cascade:
        for comp in StorageCompartment.objects.filter(equipment=unit, parent__isnull=True):
            sync_compartment(comp, cascade=True)
    return loc


def sync_compartment(comp, cascade=True):
    from apps.inventory.models import Location

    unit = comp.equipment
    rules = R.effective(unit, comp)
    wants = "reagents" in rules.kinds
    try:
        loc = Location.objects.get(compartment=comp)
    except Location.DoesNotExist:
        loc = None
    if loc is None and wants:
        loc = Location(storage_unit=unit, compartment=comp, code=_unique_location_code(f"{unit.code}-{comp.code}"))
    if loc is not None:
        parent = (Location.objects.filter(compartment=comp.parent).first() if comp.parent_id
                  else unit_location(unit))
        if parent is None and comp.parent_id:
            parent = sync_compartment(comp.parent, cascade=False)
        loc.storage_unit = unit
        loc.name = comp.name[:120]
        loc.type = COMPARTMENT_TO_LOCATION_TYPE.get(comp.kind, "other")
        loc.parent = parent
        loc.temp_min, loc.temp_max = rules.temp_min, rules.temp_max
        loc.is_active = rules.active and wants
        loc.save()
    if cascade:
        for child in StorageCompartment.objects.filter(parent=comp):
            sync_compartment(child, cascade=True)
    return loc


# ------------------------------------------------------------------ rutas físicas

def node_chain(unit):
    return unit.node.chain() if unit is not None and unit.node_id else []


def physical_path(unit, compartment=None):
    """Ruta física estructurada: sede, edificio, piso… → unidad → compartimentos."""
    levels = [{"kind": n.kind, "kind_label": n.get_kind_display(), "name": n.name, "id": n.id} for n in node_chain(unit)]
    comps = compartment.chain() if compartment is not None else []
    rules = R.effective(unit, compartment) if unit is not None else None
    out = {
        "levels": levels,
        "site": next((x["name"] for x in levels if x["kind"] == "site"), ""),
        "building": next((x["name"] for x in levels if x["kind"] == "building"), ""),
        "floor": next((x["name"] for x in levels if x["kind"] == "floor"), ""),
        "unit": {"id": unit.id, "code": unit.code, "name": unit.name, "type": unit.equipment_type,
                 "type_label": unit.get_equipment_type_display()} if unit is not None else None,
        "compartments": [{"id": c.id, "code": c.code, "name": c.name, "kind": c.kind} for c in comps],
        "temperature": (rules.temp_label or _temp_text(rules.temp_min, rules.temp_max)) if rules else "",
        "usage_mode": rules.mode.value if rules else None,
        "usage_label": rules.mode.label if rules else "",
    }
    parts = [x["name"] for x in levels] + ([unit.name] if unit is not None else []) + [c.name for c in comps]
    out["text"] = " → ".join(parts)
    return out


def _temp_text(lo, hi):
    if lo is None and hi is None:
        return ""
    if lo is not None and hi is not None:
        return f"{_n(lo)} a {_n(hi)} °C" if lo != hi else f"{_n(lo)} °C"
    return f"≥ {_n(lo)} °C" if lo is not None else f"≤ {_n(hi)} °C"


def _n(v):
    v = Decimal(v).normalize()
    return f"{v:f}".replace("-", "−")


def location_path(location):
    """Ruta física completa de una dirección de stock (o su ruta heredada si no está anclada)."""
    if location.storage_unit_id:
        return physical_path(location.storage_unit, location.compartment)
    return {"levels": [], "site": "", "building": "", "floor": "", "unit": None, "compartments": [],
            "temperature": _temp_text(location.temp_min, location.temp_max), "text": location.path,
            "usage_mode": R.location_rules(location).mode.value, "usage_label": R.location_rules(location).mode.label}


# ------------------------------------------------------------------ alcance de una unidad o compartimento

def descendant_compartment_ids(unit=None, compartment=None):
    if compartment is None:
        return list(StorageCompartment.objects.filter(equipment=unit).values_list("id", flat=True))
    ids, frontier = [compartment.id], [compartment.id]
    while frontier:
        frontier = list(StorageCompartment.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        ids += frontier
    return ids


def scope_locations(unit, compartment=None):
    """Direcciones de stock de una unidad completa (incluidos sus compartimentos) o de un compartimento y sus hijos."""
    from apps.inventory.models import Location

    if compartment is None:
        return Location.objects.filter(storage_unit=unit)
    return Location.objects.filter(compartment_id__in=descendant_compartment_ids(compartment=compartment))


def scope_racks(unit, compartment=None):
    from apps.samples.models import Rack

    if compartment is None:
        return Rack.objects.filter(equipment=unit)
    return Rack.objects.filter(compartment_id__in=descendant_compartment_ids(compartment=compartment))


def active_contents(unit, compartment=None):
    """Existencias y racks activos que impiden desactivar."""
    from apps.inventory.models import StockBalance
    from apps.samples.models import Rack

    stock = StockBalance.objects.filter(location__in=scope_locations(unit, compartment), quantity__gt=0).count()
    racks = scope_racks(unit, compartment).exclude(state=Rack.State.ARCHIVED).count()
    return stock, racks


def check_can_deactivate(unit, compartment=None):
    stock, racks = active_contents(unit, compartment)
    if stock or racks:
        what = []
        if stock:
            what.append(f"{stock} existencia(s) de reactivos o insumos")
        if racks:
            what.append(f"{racks} rack(s) activo(s)")
        target = f"el compartimento {compartment.name}" if compartment else f"la unidad {unit.name}"
        raise BusinessError(f"No se puede desactivar {target}: contiene {' y '.join(what)}. Trasládelos o gestiónelos "
                            "primero; las ubicaciones desactivadas no admiten nuevos almacenamientos.",
                            reason="has_contents", stock=stock, racks=racks)


def check_node_can_deactivate(node):
    ids, frontier = [node.id], [node.id]
    while frontier:
        frontier = list(StorageNode.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        ids += frontier
    n = StorageEquipment.objects.filter(node_id__in=ids, is_active=True).count()
    if n:
        raise BusinessError(f"No se puede desactivar {node.name}: contiene {n} unidad(es) de almacenamiento activa(s). "
                            "Desactívelas o reubíquelas primero.", reason="has_units")


def check_purpose_change(unit, compartment, new_kinds):
    """No se puede quitar una finalidad mientras la ubicación contenga ese tipo de elemento."""
    stock, racks = active_contents(unit, compartment)
    if stock and "reagents" not in new_kinds:
        raise BusinessError("La ubicación contiene reactivos o insumos: no puede dejar de admitirlos hasta trasladarlos.")
    if racks and "samples" not in new_kinds:
        raise BusinessError("La ubicación contiene racks de muestras: no puede dejar de admitirlas hasta trasladarlos.")


# ------------------------------------------------------------------ árbol

def tree(user):
    """Infraestructura completa (niveles → unidades → compartimentos) con ocupación. Los conteos se limitan a lo que
    el usuario puede ver: compartir una ubicación no muestra registros de otras secciones."""
    from apps.inventory.models import Location, StockBalance
    from apps.samples.models import Rack, Sample
    from apps.samples.services import visible_racks, visible_samples

    nodes = list(StorageNode.objects.all())
    units = list(StorageEquipment.objects.select_related("node").prefetch_related("sections"))
    comps = list(StorageCompartment.objects.prefetch_related("sections"))
    loc_by_comp, loc_by_unit = {}, {}
    for loc in Location.objects.filter(storage_unit__isnull=False).values("id", "storage_unit_id", "compartment_id"):
        if loc["compartment_id"]:
            loc_by_comp[loc["compartment_id"]] = loc["id"]
        else:
            loc_by_unit[loc["storage_unit_id"]] = loc["id"]
    stock_lines = dict(StockBalance.objects.filter(R.stock_scope_q(user), quantity__gt=0)
                       .values("location_id").annotate(n=Count("id")).values_list("location_id", "n"))
    rack_rows = list(visible_racks(user).exclude(state=Rack.State.ARCHIVED).values_list("id", "equipment_id",
                                                                                          "compartment_id"))
    sample_rows = (visible_samples(user).filter(status=Sample.Status.STORED)
                   .values_list("position__rack__equipment_id", "position__rack__compartment_id"))
    samples_by = defaultdict(int)
    for eq, comp in sample_rows:
        samples_by[("c", comp) if comp else ("u", eq)] += 1
    racks_by = defaultdict(int)
    for _, eq, comp in rack_rows:
        racks_by[("c", comp) if comp else ("u", eq)] += 1

    def rules_payload(r):
        return {"usage_mode": r.mode.value, "usage_label": r.mode.label,
                "sections": sorted(r.sections) if r.sections is not None else None,
                "kinds": sorted(r.kinds), "temp_min": r.temp_min, "temp_max": r.temp_max,
                "temperature": r.temp_label or _temp_text(r.temp_min, r.temp_max), "active": r.active}

    def comp_node(c, unit):
        r = R.effective(unit, c)
        children = [comp_node(x, unit) for x in comps if x.parent_id == c.id]
        own = {"stock": stock_lines.get(loc_by_comp.get(c.id), 0), "racks": racks_by[("c", c.id)],
               "samples": samples_by[("c", c.id)]}
        total = {k: own[k] + sum(ch["total"][k] for ch in children) for k in own}
        return {"type": "compartment", "id": c.id, "code": c.code, "name": c.name, "kind": c.kind,
                "kind_label": c.kind_detail or c.get_kind_display(), "unit_id": unit.id, "parent_id": c.parent_id,
                "is_active": c.is_active, "barcode": c.barcode, "capacity": c.capacity, "capacity_unit": c.capacity_unit,
                "location_id": loc_by_comp.get(c.id), "own": own, "total": total, "occupied": any(total.values()),
                **rules_payload(r), "children": children}

    def unit_node(u):
        r = R.effective(u)
        children = [comp_node(c, u) for c in comps if c.equipment_id == u.id and c.parent_id is None]
        own = {"stock": stock_lines.get(loc_by_unit.get(u.id), 0), "racks": racks_by[("u", u.id)],
               "samples": samples_by[("u", u.id)]}
        total = {k: own[k] + sum(ch["total"][k] for ch in children) for k in own}
        return {"type": "unit", "id": u.id, "code": u.code, "name": u.name, "unit_type": u.equipment_type,
                "type_label": u.type_detail if u.equipment_type == "other" and u.type_detail else u.get_equipment_type_display(),
                "status": u.status, "status_label": u.get_status_display(), "is_active": u.is_active,
                "barcode": u.barcode, "node_id": u.node_id, "purpose": u.purpose, "purpose_label": u.get_purpose_display(),
                "location_id": loc_by_unit.get(u.id), "own": own, "total": total, "occupied": any(total.values()),
                **rules_payload(r), "children": children}

    def node_payload(n):
        children = [node_payload(x) for x in nodes if x.parent_id == n.id] + [unit_node(u) for u in units if u.node_id == n.id]
        total = {k: sum(ch["total"][k] for ch in children) for k in ("stock", "racks", "samples")}
        return {"type": "node", "id": n.id, "code": n.code, "name": n.name, "kind": n.kind, "kind_label": n.get_kind_display(),
                "parent_id": n.parent_id, "is_active": n.is_active, "total": total, "occupied": any(total.values()),
                "children": children}

    out = [node_payload(n) for n in nodes if n.parent_id is None]
    loose = [unit_node(u) for u in units if u.node_id is None]
    if loose:
        total = {k: sum(ch["total"][k] for ch in loose) for k in ("stock", "racks", "samples")}
        out.append({"type": "node", "id": 0, "code": "", "name": "Sin infraestructura asignada", "kind": "none",
                    "kind_label": "", "parent_id": None, "is_active": True, "total": total,
                    "occupied": any(total.values()), "children": loose})
    return out


# ------------------------------------------------------------------ contenido de una unidad o compartimento

def contents(user, unit, compartment=None):
    """Contenido visible para el usuario. Las cantidades se agrupan por producto (cada producto con su unidad de
    medida); nunca se suman cantidades de productos distintos."""
    from apps.inventory.models import StockBalance, StockMovement, StockRelocation
    from apps.samples.models import Rack, RackMovement, Sample
    from apps.samples.services import rack_counts, rack_location, visible_racks, visible_samples

    r = R.effective(unit, compartment)
    locs = scope_locations(unit, compartment)
    loc_ids = list(locs.values_list("id", flat=True))
    balances = (StockBalance.objects.filter(R.stock_scope_q(user), location_id__in=loc_ids, quantity__gt=0)
                .select_related("product__unit", "lot", "location", "section").order_by("product__name", "lot__expiry_date"))
    by_product = {}
    lots = []
    for b in balances:
        p = by_product.setdefault(b.product_id, {"product_id": b.product_id, "product": b.product.name,
                                                  "internal_code": b.product.internal_code,
                                                  "unit": b.product.unit.name, "quantity": Decimal(0), "lots": 0})
        p["quantity"] += b.quantity
        p["lots"] += 1
        lots.append({"balance_id": b.id, "product_id": b.product_id, "product": b.product.name,
                     "lot_id": b.lot_id, "lot_number": b.lot.lot_number, "expiry_date": b.lot.expiry_date,
                     "quality_status": b.lot.quality_status, "quantity": b.quantity, "unit": b.product.unit.name,
                     "location_id": b.location_id, "location": b.location.path,
                     "reserved_section": b.section.name if b.section_id else None})
    racks = list(visible_racks(user).filter(id__in=scope_racks(unit, compartment).values("id"))
                 .exclude(state=Rack.State.ARCHIVED).select_related("section", "equipment", "compartment"))
    counts = rack_counts([x.id for x in racks])
    rack_rows = [{"id": x.id, "display_name": x.display_name, "barcode": x.barcode, "section": x.section.name,
                  "state": x.state, "capacity": counts[x.id]["enabled"], "occupied": counts[x.id]["occupied"],
                  "available": counts[x.id]["free"], "location": rack_location(x)["text"]} for x in racks]
    samples = list(visible_samples(user).filter(status=Sample.Status.STORED, position__rack__in=racks)
                   .select_related("position__rack", "section", "sample_type")[:500])
    sample_rows = [{"id": s.id, "barcode": s.barcode, "section": s.section.name,
                    "sample_type": s.sample_type.name if s.sample_type_id else "", "rack": s.position.rack.display_name,
                    "position": s.position.label} for s in samples]
    child_comps = StorageCompartment.objects.filter(equipment=unit, parent=compartment).order_by("position", "name")
    history = []
    for mv in (StockMovement.objects.filter(R.stock_scope_q(user, movements=True), location_id__in=loc_ids)
               .select_related("product", "lot", "user", "consumer_section", "location")[:100]):
        history.append({"kind": "stock", "at": mv.created_at, "type": mv.get_type_display(), "product": mv.product.name,
                        "lot": mv.lot.lot_number, "quantity": mv.quantity, "user": mv.user.username,
                        "consumer_section": mv.consumer_section.name if mv.consumer_section_id else None,
                        "location": mv.location.path})
    rack_ids = scope_racks(unit, compartment).values("id")
    for mv in (RackMovement.objects.filter(rack_id__in=visible_racks(user).values("id"))
               .filter(Q(rack_id__in=rack_ids) | Q(to_equipment=unit) | Q(from_equipment=unit))
               .select_related("rack", "user")[:100]):
        history.append({"kind": "rack", "at": mv.created_at, "type": mv.get_action_display(), "product": mv.rack.display_name,
                        "lot": "", "quantity": mv.sample_count, "user": mv.user.username if mv.user_id else "",
                        "consumer_section": None, "location": f"{mv.from_location} → {mv.to_location}"})
    history.sort(key=lambda h: h["at"], reverse=True)
    show_reagents = "reagents" in r.kinds or bool(lots)
    show_samples = "samples" in r.kinds or bool(rack_rows)
    cap = None
    if compartment is not None and compartment.capacity:
        used = len(rack_rows) if (compartment.capacity_unit or "").lower().startswith("rack") else None
        cap = {"capacity": compartment.capacity, "unit": compartment.capacity_unit, "used": used}
    return {
        "path": physical_path(unit, compartment),
        "rules": {"usage_mode": r.mode.value, "usage_label": r.mode.label,
                  "sections": sorted(r.sections) if r.sections is not None else None, "kinds": sorted(r.kinds),
                  "temperature": r.temp_label or _temp_text(r.temp_min, r.temp_max), "conditions": r.conditions,
                  "active": r.active, "inactive_reason": r.inactive_reason},
        "tabs": {"reagents": show_reagents, "samples": show_samples},
        "summary": {"products": len(by_product), "lots": len(lots), "racks": len(rack_rows),
                    "samples": sum(x["occupied"] for x in rack_rows), "compartments": child_comps.count(),
                    "rack_capacity": sum(x["capacity"] for x in rack_rows),
                    "rack_occupied": sum(x["occupied"] for x in rack_rows), "capacity": cap},
        "products": list(by_product.values()),
        "lots": lots,
        "racks": rack_rows,
        "samples": sample_rows,
        "compartments": [{"id": c.id, "code": c.code, "name": c.name, "kind_label": c.kind_detail or c.get_kind_display(),
                          "is_active": c.is_active} for c in child_comps],
        "history": history[:150],
        "relocations": [{"at": x.created_at, "product": x.product.name, "lot": x.lot.lot_number, "quantity": x.quantity,
                         "from": x.from_path, "to": x.to_path, "reason": x.reason, "user": x.user.username}
                        for x in StockRelocation.objects.filter(Q(from_location_id__in=loc_ids) | Q(to_location_id__in=loc_ids))
                        .filter(R.stock_scope_q(user)).select_related("product", "lot", "user")[:100]],
    }


# ------------------------------------------------------------------ localización (búsqueda con ruta física)

def locate(user, q, limit=30):
    from apps.inventory.models import StockBalance
    from apps.samples.models import Sample
    from apps.samples.services import sample_location, visible_samples

    q = (q or "").strip()
    if len(q) < 2:
        return {"reagents": [], "samples": [], "places": []}
    balances = (StockBalance.objects.filter(R.stock_scope_q(user), quantity__gt=0)
                .filter(Q(product__name__icontains=q) | Q(product__internal_code__iexact=q) |
                        Q(product__catalog_number__iexact=q) | Q(product__manufacturer_barcode=q) |
                        Q(lot__lot_number__iexact=q) | Q(lot__internal_code__iexact=q))
                .select_related("product__unit", "lot", "location__storage_unit__node", "location__compartment", "section")
                .prefetch_related("product__sections")[:limit])
    reagents = []
    for b in balances:
        secs = [s.name for s in b.product.sections.all()]
        reagents.append({"product_id": b.product_id, "product": b.product.name, "lot": b.lot.lot_number,
                         "expiry_date": b.lot.expiry_date, "quantity": b.quantity, "unit": b.product.unit.name,
                         "authorized_sections": secs or ["Todas las secciones"],
                         "reserved_section": b.section.name if b.section_id else None,
                         "location_id": b.location_id, "unit_id": b.location.storage_unit_id,
                         "compartment_id": b.location.compartment_id, "path": location_path(b.location)})
    samples = []
    for s in (visible_samples(user).filter(Q(barcode__iexact=q) | Q(external_code__iexact=q))
              .select_related("section", "position__rack__equipment__node", "position__rack__compartment")[:limit]):
        loc = sample_location(s)
        rack = s.position.rack if s.position_id else None
        samples.append({"id": s.id, "barcode": s.barcode, "section": s.section.name, "status": s.get_status_display(),
                        "rack": rack.display_name if rack else None, "position": s.position.label if s.position_id else None,
                        "unit_id": rack.equipment_id if rack else None, "compartment_id": rack.compartment_id if rack else None,
                        "path": physical_path(rack.equipment, rack.compartment) if rack and rack.equipment_id else None,
                        "text": loc["text"] if loc else ""})
    places = [{"type": "unit", "id": u.id, "name": u.name, "code": u.code, "path": physical_path(u)}
              for u in StorageEquipment.objects.filter(Q(name__icontains=q) | Q(code__iexact=q) | Q(barcode=q))[:limit]]
    places += [{"type": "compartment", "id": c.id, "unit_id": c.equipment_id, "name": c.name, "code": c.code,
                "path": physical_path(c.equipment, c)}
               for c in StorageCompartment.objects.filter(Q(barcode=q) | Q(code__iexact=q)).select_related("equipment")[:limit]]
    return {"reagents": reagents, "samples": samples, "places": places}


def resolve_place_code(code):
    """Unidad o compartimento por su código de barras/QR (para escanear la ubicación de destino)."""
    code = (code or "").strip()
    comp = StorageCompartment.objects.select_related("equipment").filter(barcode=code).first()
    if comp:
        return comp.equipment, comp
    unit = StorageEquipment.objects.filter(Q(barcode=code) | Q(code=code)).first()
    return (unit, None) if unit else (None, None)


# ------------------------------------------------------------------ revisión de duplicados

def _norm(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def duplicate_candidates():
    """Pares de unidades que podrían representar el mismo lugar físico. NUNCA se fusionan automáticamente."""
    from .models import DuplicateReview

    reviewed = {(a, b) for a, b in DuplicateReview.objects.values_list("unit_a_id", "unit_b_id")}
    units = list(StorageEquipment.objects.filter(is_active=True).select_related("node").order_by("id"))
    groups = defaultdict(list)
    for u in units:
        groups[("name", _norm(u.name))].append(u)
        code = _norm(re.sub(r"-INV$", "", u.code, flags=re.I))
        groups[("code", code)].append(u)
    pairs = {}
    for (why, key), members in groups.items():
        if not key or len(members) < 2:
            continue
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                k = (a.id, b.id)
                if k in reviewed:
                    continue
                pairs.setdefault(k, {"a": a, "b": b, "reasons": set()})["reasons"].add(
                    "Mismo nombre" if why == "name" else "Código equivalente")
    out = []
    for p in pairs.values():
        row = {"reasons": sorted(p["reasons"])}
        for side in ("a", "b"):
            u = p[side]
            stock, racks = active_contents(u)
            row[side] = {"id": u.id, "code": u.code, "name": u.name, "type_label": u.get_equipment_type_display(),
                         "path": physical_path(u)["text"], "purpose_label": u.get_purpose_display(),
                         "usage_label": R.effective(u).mode.label, "stock_lines": stock, "racks": racks}
        out.append(row)
    return out


@transaction.atomic
def mark_distinct(unit_a, unit_b, *, user, notes="", request=None):
    from .models import DuplicateReview

    a, b = sorted([unit_a, unit_b], key=lambda u: u.id)
    review, _ = DuplicateReview.objects.update_or_create(
        unit_a=a, unit_b=b, defaults={"decision": DuplicateReview.Decision.DISTINCT, "notes": notes, "user": user})
    audit("organization_duplicate_distinct", user=user, request=request, obj=a, entity="storage_unit",
          detail=f"{a.code} y {b.code} se marcaron como unidades distintas. {notes}".strip())
    return review


def _unique_comp_code(unit, base, exclude_pk=None):
    base = (base or "C")[:40]
    code, i = base, 2
    while StorageCompartment.objects.filter(equipment=unit, code=code).exclude(pk=exclude_pk).exists():
        suffix = f"-{i}"
        code, i = base[: 40 - len(suffix)] + suffix, i + 1
    return code


@transaction.atomic
def consolidate(source, target, *, user, notes="", request=None):
    """Integra explícitamente la unidad `source` en `target`: `source` pasa a ser un compartimento de `target`.

    No se suman saldos ni se tocan movimientos: cada existencia conserva su dirección de stock (ahora dentro de la
    unidad destino), cada rack conserva su identificador, sección y posiciones. `source` queda desactivada y se
    conserva para el historial."""
    from apps.inventory.models import Location
    from apps.samples.models import Rack, RackMovement
    from apps.samples.services import rack_location

    from .models import DuplicateReview

    if source.pk == target.pk:
        raise BusinessError("Seleccione dos unidades distintas.")
    source = StorageEquipment.objects.select_for_update().get(pk=source.pk)
    target = StorageEquipment.objects.select_for_update().get(pk=target.pk)
    if not target.is_active:
        raise BusinessError("La unidad de destino está desactivada.")
    src_rules, tgt_rules = R.effective(source), R.effective(target)
    if tgt_rules.sections is not None and (src_rules.sections is None or not src_rules.sections <= tgt_rules.sections):
        raise BusinessError("La unidad de destino no autoriza todas las secciones de la unidad integrada. Amplíe primero "
                            "las secciones autorizadas de la unidad de destino.")
    if not src_rules.kinds <= tgt_rules.kinds:
        raise BusinessError("La finalidad de la unidad de destino no admite todo lo que almacena la unidad integrada. "
                            "Ajuste primero la finalidad de la unidad de destino.")
    old_texts = {r.id: rack_location(r)["text"] for r in Rack.objects.filter(equipment=source)}
    new_comp = StorageCompartment.objects.create(
        equipment=target, code=_unique_comp_code(target, source.code), name=source.name[:120],
        kind=StorageCompartment.Kind.COMPARTMENT, kind_detail=source.get_equipment_type_display(),
        description=f"Integrado desde la unidad {source.code} ({source.name}). {notes}".strip(),
        usage_mode=(INHERIT if src_rules.sections == tgt_rules.sections else src_rules.mode.value),
        purpose=(INHERIT if src_rules.kinds == tgt_rules.kinds else source.purpose),
        temperature_label=source.temperature_label if source.temperature_label != target.temperature_label else "",
        temp_min=source.temp_min if (source.temp_min, source.temp_max) != (target.temp_min, target.temp_max) else None,
        temp_max=source.temp_max if (source.temp_min, source.temp_max) != (target.temp_min, target.temp_max) else None,
        conditions=source.conditions if source.conditions != target.conditions else "")
    if new_comp.usage_mode not in (INHERIT, UsageMode.GENERAL):
        new_comp.sections.set(src_rules.sections)
    # Compartimentos: cambian de unidad (su identificador y su dirección de stock se conservan).
    for comp in StorageCompartment.objects.filter(equipment=source).order_by("id"):
        comp.code = _unique_comp_code(target, comp.code, exclude_pk=comp.pk)
        comp.equipment = target
        if comp.parent_id is None:
            comp.parent = new_comp
        comp.save(update_fields=["code", "equipment", "parent"])
    whole = Location.objects.filter(storage_unit=source, compartment__isnull=True).first()
    if whole is not None:  # primero la dirección «unidad completa»: pasa a ser la del nuevo compartimento
        whole.compartment, whole.storage_unit = new_comp, target
        whole.save(update_fields=["compartment", "storage_unit"])
    Location.objects.filter(storage_unit=source).update(storage_unit=target)
    if whole is None and R.KIND_REAGENTS in src_rules.kinds:
        sync_compartment(new_comp)
    racks = list(Rack.objects.filter(equipment=source))
    for rack in racks:
        rack.equipment = target
        if rack.compartment_id is None:
            rack.compartment = new_comp
        rack.save(update_fields=["equipment", "compartment"])
        RackMovement.objects.create(rack=rack, action=RackMovement.Action.LOCATION_ASSIGNED, user=user,
                                    from_equipment=source, to_equipment=target, to_compartment=rack.compartment,
                                    from_location=old_texts.get(rack.id, ""), to_location=rack_location(rack)["text"],
                                    reason=f"Integración de la unidad {source.code} en {target.code} (mismo lugar físico)",
                                    data={"consolidation": True})
    source.is_active = False
    source.notes = (source.notes + "\n" if source.notes else "") + f"Integrada en {target.code} el {_today()} por {user.username}."
    source.save(update_fields=["is_active", "notes"])
    a, b = sorted([source, target], key=lambda u: u.id)
    DuplicateReview.objects.update_or_create(unit_a=a, unit_b=b, defaults={
        "decision": DuplicateReview.Decision.CONSOLIDATED, "notes": notes, "user": user})
    sync_unit(target)
    audit("organization_consolidate", user=user, request=request, obj=target, entity="storage_unit",
          changes={"unidad integrada": [source.code, f"{target.code} → {new_comp.code}"]},
          detail=f"{source.name} integrada en {target.name} como compartimento {new_comp.name}; {len(racks)} rack(s). {notes}".strip())
    return new_comp


def _today():
    from django.utils import timezone

    return timezone.localdate().strftime("%d-%m-%Y")


# ------------------------------------------------------------------ reservas de stock

@transaction.atomic
def release_reservations(unit, compartment=None, *, user, reason, request=None):
    """Convierte en stock compartido las existencias reservadas a una sección dentro de una unidad o compartimento.
    La autorización de consumo pasa a depender del producto. Acción explícita y auditada."""
    from apps.inventory.models import StockBalance

    if not (reason or "").strip():
        raise BusinessError("Indique el motivo.")
    rows = list(StockBalance.objects.select_for_update().filter(location__in=scope_locations(unit, compartment),
                                                                section__isnull=False, quantity__gt=0)
                .select_related("product", "lot", "section", "location"))
    detail = [f"{b.product.name} · lote {b.lot.lot_number} · {b.location.code} · {b.section.name}" for b in rows]
    StockBalance.objects.filter(pk__in=[b.pk for b in rows]).update(section=None)
    target = compartment or unit
    audit("organization_release_reservations", user=user, request=request, obj=target,
          entity="storage_compartment" if compartment else "storage_unit",
          changes={"reservas liberadas": detail[:500]}, detail=f"{len(rows)} existencia(s). {reason.strip()}")
    return len(rows)


def adopt_location(loc, note=""):
    """Ancla una dirección de stock creada al estilo de 1.6.0 (API /locations/, importaciones, datos de demostración)
    a la estructura central: una ubicación raíz registra su unidad de almacenamiento; una hija, su compartimento.
    Devuelve la unidad o el compartimento creado, o None si no correspondía (ya anclada o superior sin anclar)."""
    from apps.inventory.models import Location

    if loc.storage_unit_id:
        return None
    parent = loc.parent
    if parent is None:
        code, i = loc.code, 2
        while StorageEquipment.objects.filter(code=code).exists():
            code, i = f"{loc.code[:36]}-{i}", i + 1
        unit = StorageEquipment.objects.create(
            code=code, name=loc.name, equipment_type=LOCATION_TO_UNIT_TYPE.get(loc.type, "other"), temp_min=loc.temp_min,
            temp_max=loc.temp_max, purpose="reagents", section=loc.section,
            usage_mode=UsageMode.EXCLUSIVE if loc.section_id else UsageMode.GENERAL, is_active=loc.is_active, notes=note)
        if loc.section_id:
            unit.sections.add(loc.section_id)
        Location.objects.filter(pk=loc.pk).update(storage_unit=unit)
        loc.storage_unit = unit
        return unit
    if parent.storage_unit_id is None:
        return None  # ubicación heredada sin anclar: conserva el comportamiento de 1.6.0
    unit = parent.storage_unit
    comp = StorageCompartment.objects.create(
        equipment=unit, parent=parent.compartment, code=_unique_comp_code(unit, loc.code), name=loc.name,
        kind=loc.type if loc.type in ("shelf", "drawer", "tray") else "compartment", is_active=loc.is_active, notes=note)
    Location.objects.filter(pk=loc.pk).update(storage_unit=unit, compartment=comp)
    loc.storage_unit, loc.compartment = unit, comp
    return comp


LOCATION_TO_UNIT_TYPE = {"warehouse": "warehouse", "fridge": "fridge", "freezer": "freezer", "ult_freezer": "ult_freezer",
                         "shelf": "shelving", "cabinet": "gabinete"}

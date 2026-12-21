"""Servicio de recepción por escaneo.

Flujo: borrador → escaneos (cada uno suma 1 a una fila agrupada) → revisión y correcciones →
confirmación atómica que reutiliza `apps.inventory.services.register_receipt` (lotes, cuarentena,
movimientos, órdenes de compra). Nada de lo que ocurre antes de confirmar modifica existencias.
"""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.catalog.models import Product, ProductUnit, to_base_quantity
from apps.core.audit import audit
from apps.core.exceptions import BusinessError, ConfirmationRequired
from apps.core.models import SystemSetting
from apps.inventory.models import Location, Lot, ReceiptItem
from apps.organization import rules as R

from .barcode import gtin as gtin_mod
from .barcode.interpret import interpret
from .models import (BarcodeFormatRule, BarcodeInterpretation, ProductCode, ReceptionDraft, ReceptionLine,
                     ReceptionLog, ScanEvent)

State = ReceptionLine.State


class Forbidden(BusinessError):
    code = "forbidden"
    http_status = 403


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _date(value):
    if not value:
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


# --------------------------------------------------------------------------- interpretación + catálogo

def active_rules():
    return [r.as_dict() for r in BarcodeFormatRule.objects.filter(is_active=True).order_by("priority", "id")]


def gs_substitutes():
    sub = SystemSetting.get("reception_gs_substitute") or ""
    return [sub] if sub else []


def find_products(data, normalized_text):
    """Busca el producto en el catálogo maestro. Orden: GTIN, códigos alternativos, código interno,
    referencia de catálogo y códigos propietarios asociados. Devuelve (productos, método, ProductCode|None, lote)."""
    active = Product.objects.select_related("unit", "category")
    g = data.get("gtin")
    if g:
        g14 = gtin_mod.normalize(g) or g
        codes = list(ProductCode.objects.filter(is_active=True, normalized=g14).select_related("product", "unit"))
        products = {c.product_id: c.product for c in codes}
        for p in active.filter(manufacturer_barcode__in=gtin_mod.variants(g14)):
            products.setdefault(p.pk, p)
        if products:
            code = codes[0] if len(codes) == 1 else None
            return list(products.values()), "gtin", code, None
    text = (normalized_text or "").strip()
    if text:
        upper = text.upper()
        codes = list(ProductCode.objects.filter(is_active=True, normalized=upper).select_related("product", "unit"))
        if codes:
            return [c.product for c in codes], ("proprietary" if codes[0].kind == "proprietary" else "barcode"), \
                (codes[0] if len(codes) == 1 else None), None
        lot = Lot.objects.select_related("product__unit").filter(internal_code__iexact=text).first()
        if lot is not None:
            return [lot.product], "lot_label", None, lot
        products = list(active.filter(Q(internal_barcode=text) | Q(internal_code__iexact=text)))
        if not products:
            products = list(active.filter(manufacturer_barcode=text))
        if products:
            return products, "internal", None, None
    ref = data.get("reference")
    if ref:
        products = list(active.filter(catalog_number__iexact=ref))
        codes = list(ProductCode.objects.filter(is_active=True, kind="reference", normalized=ref.upper())
                     .select_related("product"))
        found = {p.pk: p for p in products} | {c.product_id: c.product for c in codes}
        if found:
            return list(found.values()), "reference", None, None
    return [], "", None, None


def analyze(code):
    """Interpretación del código + producto del catálogo (sin efectos). Usado por el simulador y el escaneo."""
    result = interpret(code, rules=active_rules(), gs_substitutes=gs_substitutes())
    remembered = None
    if result["ambiguous"]:
        remembered = BarcodeInterpretation.objects.filter(normalized=result["normalized"], is_active=True).first()
        if remembered:
            data = dict(remembered.data)
            data.setdefault("extra", [])
            result["data"] = data
            result["remembered"] = {"by": remembered.confirmed_by.username if remembered.confirmed_by else "",
                                    "at": remembered.confirmed_at.isoformat()}
            result["messages"].append({"level": "info", "code": "remembered", "text": (
                "Interpretación confirmada previamente por "
                f"{result['remembered']['by'] or 'un usuario'} el {remembered.confirmed_at:%d-%m-%Y}.")})
    lookup_data = result["data"]
    if result["ambiguous"] and not remembered and result["candidates"]:
        lookup_data = {**result["candidates"][0]["data"], **lookup_data}
    products, method, pcode, lot = find_products(lookup_data, result["normalized"])
    if lot is not None:
        result["data"].update(lot=lot.lot_number, expiry_date=_iso(lot.expiry_date),
                              manufacture_date=_iso(lot.manufacture_date))
        if lot.serial_number:
            result["data"]["serial"] = lot.serial_number
        result["messages"].append({"level": "info", "code": "lot_label",
                                   "text": f"Etiqueta interna del lote {lot.internal_code}."})
    result["match"] = {
        "method": method,
        "products": [{"id": p.pk, "name": p.name, "internal_code": p.internal_code} for p in products],
        "product_code": pcode.pk if pcode else None,
    }
    result["_products"] = products
    result["_product_code"] = pcode
    return result


def public_interpretation(result):
    return {k: v for k, v in result.items() if not k.startswith("_")}


# --------------------------------------------------------------------------- permisos y bloqueo

def _loc_usable(user, loc):
    """1.7.0: una ubicación es utilizable si es de uso general o está autorizada para alguna sección del usuario."""
    return R.location_rules(loc).usable_by_user(user)


def _loc_allows(loc, section_id):
    return R.location_rules(loc).allows_section(section_id)


def receipt_section(loc, draft, user):
    """Sección administrativa de la recepción de una fila: la exclusiva de la ubicación; si la ubicación es general o
    compartida, la sección del borrador, la predeterminada del responsable o la primera que ambos admiten."""
    from apps.core.models import Section

    rules = R.location_rules(loc)
    if rules.sections is not None and len(rules.sections) == 1:
        return Section.objects.get(pk=next(iter(rules.sections)))
    if draft.section_id and rules.allows_section(draft.section_id):
        return draft.section
    if user.default_section_id and rules.allows_section(user.default_section_id):
        return user.default_section
    qs = Section.objects.filter(is_active=True)
    if rules.sections is not None:
        qs = qs.filter(pk__in=rules.sections)
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(pk__in=ids)
    section = qs.order_by("name").first()
    if section is None:
        raise Forbidden(f"No tiene acceso a ninguna sección autorizada para la ubicación {loc.code}.")
    return section


def _check_draft(draft, user, write=True):
    if draft.user_id != user.id and not user.has_code("receipts.manage_drafts"):
        raise Forbidden("Este borrador pertenece a otro usuario.")
    if draft.section_id and not user.can_access_section(draft.section_id):
        raise Forbidden("No tiene acceso a la sección del borrador.")
    if write and draft.status != ReceptionDraft.Status.OPEN:
        raise BusinessError(f"El borrador {draft.number} está «{draft.get_status_display()}» y ya no admite cambios.")


def lock(draft_id, user, write=True):
    draft = ReceptionDraft.objects.select_for_update().get(pk=draft_id)
    _check_draft(draft, user, write)
    return draft


def log(draft, user, action, line=None, scan=None, changes=None, detail=""):
    return ReceptionLog.objects.create(draft=draft, line=line, line_no=line.line_no if line else None, scan=scan,
                                       action=action, changes=changes or {}, detail=detail, user=user)


def create_draft(user, **header):
    draft = ReceptionDraft.objects.create(user=user, section=header.pop("section", None) or user.default_section,
                                          **header)
    draft.number = f"REC-{draft.pk:06d}"
    draft.save(update_fields=["number"])
    log(draft, user, "created")
    return draft


def is_purchase_reason(reason):
    """El motivo «Compra»: opción con comportamiento {"purchase": true} (o código «compra» en instalaciones
    anteriores). Solo con este motivo se habilita la orden de compra."""
    if reason is None:
        return False
    return bool((reason.behavior or {}).get("purchase")) or reason.code == "compra"


def purchase_without_order_policy():
    """allow | permission | deny: ingresos por compra sin orden de compra (Configuración › Recepción)."""
    value = SystemSetting.get("reception_purchase_without_order") or "permission"
    return value if value in ("allow", "permission", "deny") else "permission"


HEADER_FIELDS = ["section", "default_location", "supplier", "reason", "purchase_order", "purchase_order_number",
                 "document_number", "received_at", "transport_conditions", "reception_temperature", "packaging_ok",
                 "discrepancies", "notes", "over_receipt_justification"]


@transaction.atomic
def update_header(draft_id, user, changes):
    draft = lock(draft_id, user)
    diff = {}
    for key, value in changes.items():
        if key not in HEADER_FIELDS:
            continue
        old = getattr(draft, key)
        if old != value:
            diff[key] = [str(old) if old is not None else None, str(value) if value is not None else None]
            setattr(draft, key, value)
    if "section" in diff and draft.section_id and not user.can_access_section(draft.section_id):
        raise Forbidden("No tiene acceso a la sección indicada.")
    if draft.default_location_id and draft.section_id and not _loc_allows(draft.default_location, draft.section_id):
        draft.default_location = None
    if "reason" in diff and draft.purchase_order_id and not is_purchase_reason(draft.reason):
        # El motivo dejó de ser «Compra»: se quita la orden asociada (la interfaz pide confirmación si ya hay
        # productos registrados) y las filas fuera de la orden dejan de ser excepciones.
        diff["purchase_order"] = [draft.purchase_order.number, None]
        draft.purchase_order = None
        draft.purchase_order_number = ""
        draft.lines.exclude(exception_kind="").update(exception_kind="", exception_reason="",
                                                      exception_authorized_by=None, exception_authorized_at=None)
    if "purchase_order" in diff and draft.purchase_order_id:
        if not is_purchase_reason(draft.reason):
            raise BusinessError("La orden de compra solo se asocia a ingresos con el motivo «Compra».")
        po = draft.purchase_order
        from apps.purchasing.models import PurchaseOrder

        if po.status not in PurchaseOrder.RECEIVABLE:
            raise BusinessError(f"La orden {po.number} está «{po.get_status_display()}» y no admite recepciones.")
        draft.supplier_id = po.supplier_id
        draft.purchase_order_number = po.number
    elif "purchase_order" in diff and not draft.purchase_order_id:
        draft.purchase_order_number = ""
        draft.lines.exclude(exception_kind="").update(exception_kind="", exception_reason="",
                                                      exception_authorized_by=None, exception_authorized_at=None)
    draft.save()
    if diff:
        log(draft, user, "header", changes=diff)
        if {"default_location", "purchase_order", "section", "reason"} & set(diff):
            for line in draft.lines.all():
                if line.location_id is None and draft.default_location_id:
                    line.location = draft.default_location
                validate_line(line, draft)
                line.save()
    return draft


# --------------------------------------------------------------------------- validación de filas

def _msg(level, code, text):
    return {"level": level, "code": code, "text": text}


def _default_location(draft, product):
    from apps.inventory.supply import has_central, role
    if is_purchase_reason(draft.reason) and has_central():
        if draft.default_location_id and role(draft.default_location) == "central":
            return draft.default_location
        if product and product.default_location_id and role(product.default_location) == "central":
            return product.default_location
        if product:
            choices = location_choices(draft.user, draft.section_id).filter(storage_unit__supply_role="central")
            for place in choices.select_related("storage_unit", "compartment"):
                if not place.storage_conflict(product) and _loc_usable(draft.user, place):
                    return place
        return None
    if draft.default_location_id:
        return draft.default_location
    if product is None:
        return None
    # Ubicación predeterminada del reactivo (catálogo), si pertenece a la sección de destino.
    loc = product.default_location if product.default_location_id else None
    if loc is not None and loc.is_active and (not draft.section_id or _loc_allows(loc, draft.section_id)):
        return loc
    qs = ReceiptItem.objects.filter(product=product, location__is_active=True).select_related("location__section")
    for ri in qs.order_by("-id")[:20]:
        if not draft.section_id or _loc_allows(ri.location, draft.section_id):
            return ri.location
    return None


def serial_conflicts(product_id, gtin, serial, exclude_line=None, draft=None):
    """Número de serie ya contado en este borrador o recibido antes."""
    if not serial:
        return []
    found = []
    same = Q(product_id=product_id) if product_id else Q(gtin=gtin)
    lines = ReceptionLine.objects.filter(same, serial_number=serial).exclude(
        draft__status=ReceptionDraft.Status.DISCARDED)
    if exclude_line is not None and exclude_line.pk:
        lines = lines.exclude(pk=exclude_line.pk)
    for ln in lines.select_related("draft"):
        if ln.draft.status == ReceptionDraft.Status.CONFIRMED:
            found.append(f"ya ingresado en la recepción {ln.draft.number}")
        elif draft is not None and ln.draft_id == draft.pk:
            found.append(f"ya escaneado en la fila {ln.line_no} de esta recepción")
        else:
            found.append(f"escaneado en el borrador {ln.draft.number} de {ln.draft.user.username}")
    if product_id and Lot.objects.filter(product_id=product_id, serial_number=serial).exists():
        found.append("registrado en un lote existente")
    return found


def validate_line(line, draft=None):
    """Recalcula mensajes y estado de la fila. No guarda."""
    draft = draft or line.draft
    msgs = []
    interp = line.interpretation or {}
    for m in interp.get("messages", []):
        if m.get("code") in ("ambiguous",):
            continue
        msgs.append({**m, "source": "interpretation"})
    needs_review = False
    if interp.get("ambiguous") and line.candidate_index is None and not interp.get("remembered"):
        needs_review = True
        msgs.append(_msg("review", "ambiguous", f"El código admite {interp.get('candidates_total') or len(interp.get('candidates', []))} "
                                                "interpretaciones. Elija la correcta."))
    elif interp and not line.reviewed and (interp.get("content") in ("gs1_partial",) or any(
            m.get("level") in ("error", "warning") and m.get("code") != "ambiguous" for m in interp.get("messages", []))):
        needs_review = True
        msgs.append(_msg("review", "check_interpretation", "Revise los datos interpretados y márquelos como revisados."))
    if len(interp.get("match", {}).get("products", [])) > 1 and line.product_id is None:
        needs_review = True
        msgs.append(_msg("review", "product_ambiguous", "El código está asociado a varios productos. Elija el correcto."))

    product = line.product
    errors = warnings = 0
    if product is None:
        if line.pending_identification:
            msgs.append(_msg("error", "pending_identification", "Producto pendiente de identificación: no se puede "
                                                               "confirmar el ingreso hasta identificarlo."))
        known_code = bool(line.gtin or line.lot_number or interp.get("content") in ("gs1", "gs1_partial", "rule", "gtin"))
        if line.source == "manual":
            msgs.append(_msg("error", "product_required", "Seleccione el producto."))
            line.state = State.ERROR
        else:
            msgs.append(_msg("error", "unknown_product" if known_code else "unknown_code",
                             "Producto no encontrado en el catálogo." if known_code else
                             "Código no reconocido: no corresponde a ningún formato ni producto registrado."))
            line.state = State.UNKNOWN_PRODUCT if known_code else State.UNKNOWN_CODE
        line.messages = msgs
        return line

    if not product.is_active:
        msgs.append(_msg("error", "product_inactive", f"El producto {product.name} está inactivo."))
    if line.gtin:
        g, err = gtin_mod.validate(line.gtin)
        if err:
            # Un GTIN escaneado inválido bloquea; uno tomado del catálogo en una fila manual solo advierte.
            level = "warning" if line.source == "manual" else "error"
            msgs.append(_msg(level, "gtin_invalid", f"GTIN {line.gtin}: {err}"))
        else:
            known = ProductCode.objects.filter(product=product, normalized=g, is_active=True).exists() or \
                (product.manufacturer_barcode and product.manufacturer_barcode in gtin_mod.variants(g))
            if not known:
                msgs.append(_msg("warning", "gtin_not_in_product", f"El GTIN {g} no está asociado a {product.name} "
                                                                    "en el catálogo."))
    if not line.lot_number.strip():
        msgs.append(_msg("error", "lot_required", "Falta el número de lote."))
    today = timezone.localdate()
    if product.has_expiry and not line.expiry_date:
        msgs.append(_msg("error", "expiry_required", "Falta la fecha de vencimiento."))
    if line.expiry_date:
        if line.expiry_date < today:
            msgs.append(_msg("warning", "expired", f"Producto vencido ({line.expiry_date:%d-%m-%Y}): ingresará bloqueado "
                                                   "para el consumo rutinario."))
        else:
            alert = product.expiry_alert_days or SystemSetting.get("expiry_alert_days") or 30
            if (line.expiry_date - today).days <= int(alert):
                msgs.append(_msg("warning", "expiring", f"Próximo a vencer: vence el {line.expiry_date:%d-%m-%Y} "
                                                        f"({(line.expiry_date - today).days} días)."))
    if line.manufacture_date:
        if line.expiry_date and line.manufacture_date > line.expiry_date:
            msgs.append(_msg("error", "dates_incoherent", "La fecha de fabricación es posterior al vencimiento."))
        elif line.manufacture_date > today:
            msgs.append(_msg("warning", "mfg_future", "La fecha de fabricación es posterior a hoy."))
    if line.lot_number.strip():
        lot = Lot.objects.filter(product=product, lot_number=line.lot_number.strip()).first()
        if lot is not None:
            if line.expiry_date and lot.expiry_date and lot.expiry_date != line.expiry_date:
                msgs.append(_msg("error", "lot_expiry_mismatch", f"El lote {lot.lot_number} ya existe con vencimiento "
                                                                 f"{lot.expiry_date:%d-%m-%Y}. Corrija la fecha."))
            if lot.quality_status in (Lot.Quality.REJECTED, Lot.Quality.WITHDRAWN):
                msgs.append(_msg("warning", "lot_blocked", f"El lote {lot.lot_number} está "
                                                           f"«{lot.get_quality_status_display()}»: el stock ingresará "
                                                           "bloqueado y no estará disponible para el consumo."))
            elif lot.quality_status in Lot.UNRELEASED:
                msgs.append(_msg("info", "lot_unreleased", f"El lote {lot.lot_number} está "
                                                           f"«{lot.get_quality_status_display()}»."))
        elif product.requires_quarantine:
            msgs.append(_msg("info", "quarantine", "Lote nuevo: ingresará en cuarentena hasta su liberación."))
    if line.serial_number and not line.serial_authorized_by_id:
        conflicts = serial_conflicts(product.pk, line.gtin, line.serial_number, exclude_line=line, draft=draft)
        if conflicts:
            msgs.append(_msg("error", "serial_duplicate", f"Número de serie {line.serial_number} repetido: "
                                                          + "; ".join(conflicts) + "."))
    if line.quantity <= 0:
        msgs.append(_msg("error", "quantity", "La cantidad debe ser mayor que cero."))
    if line.unit_id and line.unit_id != product.unit_id and not ProductUnit.objects.filter(
            product=product, unit_id=line.unit_id).exists():
        msgs.append(_msg("error", "unit", "La presentación no tiene una conversión configurada en el catálogo."))
    loc = line.location
    if loc is None:
        msgs.append(_msg("error", "location_required", "Seleccione la ubicación de destino."))
    else:
        if not loc.is_active:
            msgs.append(_msg("error", "location_inactive", f"La ubicación {loc.code} está inactiva."))
        rules = R.location_rules(loc)
        if not rules.usable_by_user(draft.user):
            msgs.append(_msg("error", "location_forbidden", f"El responsable no tiene acceso a la sección de {loc.code}."))
        if not rules.allows_kind("reagents"):
            msgs.append(_msg("error", "location_purpose", f"{loc.code} no está autorizada para almacenar reactivos e insumos."))
        from apps.inventory.supply import has_central, role
        if draft and is_purchase_reason(draft.reason) and role(loc) != "central" and has_central():
            msgs.append(_msg("error", "central", "Seleccione una bodega central para la compra."))
        conflict = R.temperature_conflict(rules, *product.temperature_limits(), product.name)
        if conflict:
            blocking = R.temperature_policy() == "block"
            msgs.append(_msg("error" if blocking else "warning", "storage", conflict))
        allowed = set(product.sections.values_list("pk", flat=True))
        if allowed and rules.sections is not None and not (allowed & set(rules.sections)):
            msgs.append(_msg("warning", "section", f"{product.name} no está autorizado para la sección de {loc.code}."))
    if draft.purchase_order_id:
        msgs += order_messages(line, draft, product)
    if line.pending_identification:
        line.pending_identification = False
    if needs_review:  # los datos faltantes se completan al elegir la interpretación
        msgs = [m for m in msgs if m["code"] not in ("lot_required", "expiry_required")]
    errors = sum(1 for m in msgs if m["level"] == "error" and m.get("source") != "interpretation")
    warnings = sum(1 for m in msgs if m["level"] == "warning" and m.get("source") != "interpretation")
    if errors:
        line.state = State.ERROR
    elif needs_review:
        line.state = State.REVIEW
    elif warnings:
        line.state = State.WARNING
    else:
        line.state = State.OK
    line.messages = msgs
    return line


def _base_qty(line):
    if line.product_id is None:
        return Decimal(0)
    try:
        return to_base_quantity(line.product, line.unit, line.quantity)[0]
    except Exception:  # noqa: BLE001 — una unidad sin conversión ya se informa como error de la fila
        return line.quantity


def order_messages(line, draft, product):
    """Discrepancias contra la orden de compra seleccionada (1.5.0)."""
    po = draft.purchase_order
    out = []
    order_item = po.items.filter(product=product).first()
    if order_item is None:
        if line.exception_kind == "not_in_order" and line.exception_authorized_by_id:
            who = line.exception_authorized_by.get_full_name() or line.exception_authorized_by.username
            out.append(_msg("warning", "not_in_order_authorized", f"{product.name} no está en la orden {po.number}: "
                            f"se ingresará fuera de la orden (autorizado por {who}: {line.exception_reason})."))
            return out
        similar = [i.product for i in po.items.select_related("product__brand", "product__category")
                   if i.product.category_id and i.product.category_id == product.category_id]
        if similar:
            exp = similar[0]
            out.append(_msg("error", "brand_mismatch", f"Producto de marca o referencia diferente a la solicitada: "
                            f"se escaneó {product.name} ({product.brand.name if product.brand_id else 'sin marca'}"
                            f"{', ref. ' + product.catalog_number if product.catalog_number else ''}) y la orden "
                            f"{po.number} pide {exp.name} ({exp.brand.name if exp.brand_id else 'sin marca'}"
                            f"{', ref. ' + exp.catalog_number if exp.catalog_number else ''})."))
        else:
            out.append(_msg("error", "not_in_order", f"{product.name} no forma parte de la orden {po.number}."))
        return out
    expected = order_item.quantity - order_item.cancelled_quantity
    previous = order_item.received_quantity
    if previous >= expected:
        out.append(_msg("warning", "order_complete", f"La orden {po.number} ya está completamente recibida para "
                        f"{product.name}: todo lo escaneado es un exceso y requerirá autorización."))
        return out
    # La fila que se valida puede tener una cantidad aún no guardada (escaneo en curso): se usa la de memoria.
    others = draft.lines.filter(product=product).exclude(exception_kind="not_in_order")
    if line.pk:
        others = others.exclude(pk=line.pk)
    in_draft = sum((_base_qty(ln) for ln in others.select_related("product", "unit")), Decimal(0))
    if line.exception_kind != "not_in_order":
        in_draft += _base_qty(line)
    if previous + in_draft > expected:
        out.append(_msg("warning", "over_quantity", f"Cantidad superior a la solicitada: {product.name} suma "
                        f"{(previous + in_draft).normalize():f} de {expected.normalize():f} en {po.number}. El "
                        "exceso requiere autorización y justificación al confirmar."))
    return out


def expected_products(draft):
    """Productos esperados de la orden de compra con su avance (1.5.0). Se recalcula en cada escaneo."""
    po = draft.purchase_order
    if po is None:
        return []
    session = {}
    discrepancy = {}
    for ln in draft.lines.select_related("product", "unit"):
        if ln.product_id is None or ln.exception_kind == "not_in_order":
            continue
        session[ln.product_id] = session.get(ln.product_id, Decimal(0)) + _base_qty(ln)
        if any(m.get("level") == "error" for m in ln.messages or []):
            discrepancy[ln.product_id] = True
    rows = []
    for oi in po.items.select_related("product__brand", "product__unit").order_by("id"):
        p = oi.product
        expected = oi.quantity - oi.cancelled_quantity
        current = session.get(p.pk, Decimal(0))
        total = oi.received_quantity + current
        pending = max(expected - total, Decimal(0))
        if total > expected:
            state, label = "over", "Excede lo solicitado"
        elif discrepancy.get(p.pk):
            state, label = "discrepancy", "Con discrepancias"
        elif total >= expected:
            state, label = "complete", "Completo"
        elif total > 0:
            state, label = "partial", "Parcial"
        else:
            state, label = "pending", "Pendiente"
        rows.append({"order_item": oi.pk, "product": p.pk, "internal_code": p.internal_code, "name": p.name,
                     "brand": p.brand.name if p.brand_id else "", "reference": p.catalog_number,
                     "unit": p.unit.name, "ordered": oi.quantity, "cancelled": oi.cancelled_quantity,
                     "previously_received": oi.received_quantity, "current": current, "total": total,
                     "pending": pending, "state": state, "state_label": label})
    # Productos escaneados que no están en la orden (para mostrarlos en la misma tabla).
    in_order = {r["product"] for r in rows}
    for ln in draft.lines.select_related("product__brand", "product__unit").filter(product__isnull=False):
        if ln.product_id in in_order:
            continue
        in_order.add(ln.product_id)
        p = ln.product
        authorized = ln.exception_kind == "not_in_order" and ln.exception_authorized_by_id
        rows.append({"order_item": None, "product": p.pk, "internal_code": p.internal_code, "name": p.name,
                     "brand": p.brand.name if p.brand_id else "", "reference": p.catalog_number,
                     "unit": p.unit.name, "ordered": Decimal(0), "cancelled": Decimal(0),
                     "previously_received": Decimal(0), "current": session.get(p.pk) or _base_qty(ln),
                     "total": _base_qty(ln), "pending": Decimal(0), "state": "not_in_order",
                     "state_label": "Fuera de la orden (autorizado)" if authorized else "No incluido en la orden"})
    return rows


@transaction.atomic
def authorize_exception(draft_id, line_id, user, reason):
    """Autoriza ingresar un producto que no está en la orden (se recibe aparte, sin asociarlo a la orden)."""
    draft = lock(draft_id, user)
    if not user.has_code("receipts.authorize_exceptions"):
        raise Forbidden("No tiene permiso para autorizar excepciones de recepción.")
    if not reason.strip():
        raise BusinessError("Indique la justificación de la excepción.")
    line = draft.lines.select_for_update().filter(pk=line_id).first()
    if line is None or line.product_id is None:
        raise BusinessError("Fila no válida.")
    if not draft.purchase_order_id or draft.purchase_order.items.filter(product_id=line.product_id).exists():
        raise BusinessError("El producto forma parte de la orden: no requiere excepción.")
    line.exception_kind, line.exception_reason = "not_in_order", reason.strip()
    line.exception_authorized_by, line.exception_authorized_at = user, timezone.now()
    validate_line(line, draft)
    line.save()
    log(draft, user, "exception_authorized", line=line, detail=f"Fuera de la orden {draft.purchase_order.number}: "
                                                               f"{reason.strip()}")
    audit("reception_exception_authorized", user=user, obj=draft, entity="receptiondraft",
          detail=f"Fila {line.line_no} · {line.product.name}: {reason.strip()}")
    return draft


def group_key(product_id, data, unit_id, location_id, raw=""):
    if product_id is None:
        return f"raw:{raw}|{location_id}"
    return "|".join(str(x or "") for x in (product_id, data.get("gtin"), (data.get("lot") or "").strip(),
                                            data.get("expiry_date"), data.get("manufacture_date"),
                                            data.get("serial"), unit_id, location_id))


def _line_data(line):
    return {"gtin": line.gtin, "lot": line.lot_number, "expiry_date": _iso(line.expiry_date),
            "manufacture_date": _iso(line.manufacture_date), "serial": line.serial_number}


def _recompute_key(line):
    if line.interpretation.get("ambiguous") and line.candidate_index is None and line.product_id is not None \
            and not line.interpretation.get("remembered"):
        line.group_key = f"amb:{line.interpretation.get('normalized', '')}|{line.location_id}"
    else:
        line.group_key = group_key(line.product_id, _line_data(line), line.unit_id, line.location_id,
                                   (line.interpretation or {}).get("normalized", line.raw_code))


def _next_line_no(draft):
    return (draft.lines.aggregate(m=Max("line_no"))["m"] or 0) + 1


def _apply_data(line, data):
    line.gtin = data.get("gtin") or ""
    line.reference = data.get("reference") or line.reference or ""
    line.lot_number = (data.get("lot") or "")[:80]
    line.expiry_date = _date(data.get("expiry_date"))
    line.manufacture_date = _date(data.get("manufacture_date"))
    line.serial_number = (data.get("serial") or "")[:80]
    line.extra = data.get("extra") or []


def serialize_scan_feedback(line):
    """Nivel de la confirmación visual y sonora."""
    if line is None:
        return "error"
    if line.state in (State.OK,):
        return "ok"
    if line.state in (State.WARNING, State.REVIEW):
        return "warning"
    return "error"


# --------------------------------------------------------------------------- escaneo

@transaction.atomic
def scan(draft_id, user, code, client_id="", force_duplicate=False, authorize_serial=False, justification=""):
    """Registra una lectura. Devuelve un dict con `status` y la fila afectada.

    status: counted | ignored_duplicate | serial_duplicate | replay
    """
    draft = lock(draft_id, user)
    code = code or ""
    if not code.strip():
        raise BusinessError("Código vacío.")
    if client_id:
        prev = draft.scans.filter(client_id=client_id).select_related("line").first()
        if prev is not None:  # misma solicitud repetida (reintento del navegador o de la red)
            return {"status": "replay", "scan": prev, "line": prev.line, "draft": draft}
    result = analyze(code)
    seq = (draft.scans.aggregate(m=Max("seq"))["m"] or 0) + 1
    base = dict(draft=draft, seq=seq, client_id=client_id or "", raw_code=code, normalized=result["normalized"],
                symbology=(result.get("symbology") or {}).get("name", "")[:40], content=result["content"][:20],
                rule_id=(result.get("rule") or {}).get("id"), rule_version=(result.get("rule") or {}).get("version"),
                gtin=(result["data"].get("gtin") or "")[:14],
                product=result["_products"][0] if len(result["_products"]) == 1 else None,
                interpretation=public_interpretation(result), user=user)

    window = int(SystemSetting.get("reception_duplicate_ms") or 0)
    if window and not force_duplicate:
        last = draft.scans.order_by("-seq").first()
        if last is not None and last.normalized == result["normalized"] and last.status == ScanEvent.Status.COUNTED \
                and (timezone.now() - last.scanned_at).total_seconds() * 1000 < window:
            ev = ScanEvent.objects.create(status=ScanEvent.Status.IGNORED, line=last.line, **base)
            log(draft, user, "scan_ignored", line=last.line, scan=ev,
                detail=f"Lectura idéntica a la anterior en menos de {window} ms: se interpretó como lectura doble del "
                       "lector y no se contó.")
            return {"status": "ignored_duplicate", "scan": ev, "line": last.line, "draft": draft,
                    "message": f"Lectura repetida en menos de {window / 1000:g} s: posible doble lectura del lector. "
                               "No se contó."}

    products = result["_products"]
    product = products[0] if len(products) == 1 else None
    pcode = result["_product_code"]
    unit_id = pcode.unit_id if pcode and product and pcode.product_id == product.pk else None
    data = result["data"]

    # Una lectura idéntica a la de una fila existente hereda sus correcciones y su interpretación.
    location = _default_location(draft, product)
    line = (draft.lines.filter(source="scan", interpretation__normalized=result["normalized"],
                               location=location).order_by("-line_no").first())
    if line is None and product is not None and not result["ambiguous"]:
        key = group_key(product.pk, data, unit_id, location.pk if location else None)
        line = draft.lines.filter(group_key=key).order_by("-line_no").first()

    serial = (line.serial_number if line else data.get("serial")) or ""
    product_id = line.product_id if line else (product.pk if product else None)
    if serial and not (line and line.serial_authorized_by_id):
        conflicts = serial_conflicts(product_id, data.get("gtin") or "", serial, draft=draft)
        if conflicts:
            if not authorize_serial:
                ev = ScanEvent.objects.create(status=ScanEvent.Status.BLOCKED, line=line, **base)
                log(draft, user, "serial_blocked", line=line, scan=ev, detail="; ".join(conflicts))
                return {"status": "serial_duplicate", "scan": ev, "line": line, "draft": draft,
                        "can_authorize": user.has_code("receipts.authorize_serial"),
                        "message": f"Número de serie {serial} repetido: " + "; ".join(conflicts)
                                   + ". No se contó para no duplicar la unidad."}
            if not user.has_code("receipts.authorize_serial"):
                raise Forbidden("No tiene permiso para autorizar números de serie repetidos.")
            if not justification.strip():
                raise BusinessError("Indique la justificación para contar el número de serie repetido.")

    created = line is None
    if created:
        line = ReceptionLine(draft=draft, line_no=_next_line_no(draft), source="scan", product=product,
                             product_code=pcode if product else None, match_method=result["match"]["method"],
                             unit_id=unit_id, location=location, raw_code=code,
                             interpretation=public_interpretation(result), quantity=0)
        if result["ambiguous"] and not result.get("remembered"):
            line.gtin = data.get("gtin") or ""
            line.extra = []
        else:
            _apply_data(line, data)
            line.reviewed = bool(result.get("remembered"))
    line.quantity += 1
    if serial and authorize_serial:
        line.serial_authorized_by = user
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    ev = ScanEvent.objects.create(status=ScanEvent.Status.COUNTED, line=line,
                                  authorized_by=user if authorize_serial else None,
                                  justification=justification if authorize_serial else "", **base)
    log(draft, user, "scan", line=line, scan=ev, changes={"quantity": [str(line.quantity - 1), str(line.quantity)]},
        detail=f"{result['content_label']}: {code}" + (f" · serie repetida autorizada: {justification}" if authorize_serial
                                                       else ""))
    draft.save(update_fields=["updated_at"])
    return {"status": "counted", "scan": ev, "line": line, "draft": draft, "created": created}


# --------------------------------------------------------------------------- correcciones

EDITABLE = {"product", "gtin", "reference", "lot_number", "expiry_date", "manufacture_date", "serial_number",
            "quantity", "location", "unit", "unit_price", "observations", "reviewed"}


def _plain(v):
    if v is None:
        return None
    if hasattr(v, "pk"):
        return str(v)
    return str(v)


@transaction.atomic
def update_line(draft_id, line_id, user, changes):
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    diff = {}
    for key, value in changes.items():
        if key not in EDITABLE:
            continue
        if key in ("expiry_date", "manufacture_date"):
            value = _date(value)
        if key == "quantity":
            value = Decimal(str(value))
            if value <= 0:
                raise BusinessError("La cantidad debe ser mayor que cero. Para quitar la fila use «Eliminar».")
        if key == "gtin" and value:
            g = gtin_mod.normalize(value)
            value = g or value
        if key == "location" and value is not None and not _loc_usable(user, value):
            raise Forbidden("No tiene acceso a la sección de esa ubicación.")
        old = getattr(line, key)
        if old != value:
            diff[key] = [_plain(old), _plain(value)]
            setattr(line, key, value)
    if "product" in diff:
        line.match_method = "manual"
        line.product_code = None
        if line.product and line.unit_id and line.unit_id != line.product.unit_id and not ProductUnit.objects.filter(
                product=line.product, unit_id=line.unit_id).exists():
            line.unit = None
        if line.location is None:
            line.location = _default_location(draft, line.product)
    if "serial_number" in diff:
        line.serial_authorized_by = None
    if {"lot_number", "expiry_date", "manufacture_date", "serial_number", "gtin"} & set(diff) and \
            line.interpretation.get("ambiguous") and line.candidate_index is None:
        line.reviewed = True  # el usuario completó los datos a mano
        line.candidate_index = -1
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    if diff:
        log(draft, user, "edit", line=line, changes=diff)
    return line


@transaction.atomic
def adjust_quantity(draft_id, line_id, user, delta):
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    delta = Decimal(str(delta))
    new = line.quantity + delta
    if new < 0:
        raise BusinessError("La cantidad no puede ser negativa.")
    old = line.quantity
    if new == 0:
        return _delete_line(draft, line, user, "quantity_zero")
    line.quantity = new
    validate_line(line, draft)
    line.save()
    log(draft, user, "quantity", line=line, changes={"quantity": [str(old), str(new)]},
        detail="Aumento manual" if delta > 0 else "Disminución manual")
    return line


def _delete_line(draft, line, user, action):
    now = timezone.now()
    line.scans.filter(status=ScanEvent.Status.COUNTED).update(status=ScanEvent.Status.DELETED, changed_at=now,
                                                               changed_by=user)
    log(draft, user, action, line=line, changes={"quantity": [str(line.quantity), "0"]},
        detail=f"Fila {line.line_no} eliminada: {line.product.name if line.product else line.raw_code} · lote "
               f"{line.lot_number or '—'}")
    line.delete()
    return None


@transaction.atomic
def delete_line(draft_id, line_id, user):
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    return _delete_line(draft, line, user, "delete_line")


def _revert_scan(draft, ev, user, status, action):
    line = ev.line
    ev.status = status
    ev.changed_at = timezone.now()
    ev.changed_by = user
    ev.save(update_fields=["status", "changed_at", "changed_by"])
    if line is None:
        log(draft, user, action, scan=ev, detail=ev.raw_code)
        return None
    line = ReceptionLine.objects.select_for_update().get(pk=line.pk)
    old = line.quantity
    line.quantity -= 1
    if line.quantity <= 0:
        log(draft, user, action, line=line, scan=ev, changes={"quantity": [str(old), "0"]},
            detail=f"Escaneo {ev.seq} revertido; la fila {line.line_no} quedó sin unidades y se quitó.")
        line.delete()
        return None
    validate_line(line, draft)
    line.save()
    log(draft, user, action, line=line, scan=ev, changes={"quantity": [str(old), str(line.quantity)]},
        detail=f"Escaneo {ev.seq} revertido.")
    return line


@transaction.atomic
def undo_last(draft_id, user):
    draft = lock(draft_id, user)
    ev = draft.scans.filter(status=ScanEvent.Status.COUNTED).order_by("-seq").first()
    if ev is None:
        raise BusinessError("No hay escaneos para deshacer.")
    line = _revert_scan(draft, ev, user, ScanEvent.Status.UNDONE, "undo")
    return ev, line


@transaction.atomic
def delete_scan(draft_id, scan_id, user, status=ScanEvent.Status.DELETED):
    draft = lock(draft_id, user)
    ev = draft.scans.select_for_update().get(pk=scan_id)
    if ev.status != ScanEvent.Status.COUNTED:
        raise BusinessError("Ese escaneo no está contabilizado.")
    return _revert_scan(draft, ev, user, status, "cancel_scan" if status == ScanEvent.Status.CANCELLED
                        else "delete_scan")


@transaction.atomic
def clear(draft_id, user):
    draft = lock(draft_id, user)
    now = timezone.now()
    n = draft.scans.filter(status=ScanEvent.Status.COUNTED).update(status=ScanEvent.Status.DELETED, changed_at=now,
                                                                   changed_by=user)
    lines = draft.lines.count()
    draft.lines.all().delete()
    log(draft, user, "clear", detail=f"Lista de recepción limpiada: {lines} fila(s), {n} escaneo(s).")
    return draft


@transaction.atomic
def discard(draft_id, user, reason=""):
    draft = lock(draft_id, user)
    draft.status = ReceptionDraft.Status.DISCARDED
    draft.save(update_fields=["status", "updated_at"])
    log(draft, user, "discard", detail=reason)
    return draft


def _candidate_data(line, index):
    cands = line.interpretation.get("candidates") or []
    if not 0 <= index < len(cands):
        raise BusinessError("Interpretación no válida.")
    return cands[index]["data"]


@transaction.atomic
def resolve(draft_id, line_id, user, index, remember=False):
    """Elige una de las interpretaciones posibles de un código ambiguo. Se aplica a todas las lecturas de la fila."""
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    data = _candidate_data(line, index)
    before = {"lot_number": line.lot_number, "expiry_date": _iso(line.expiry_date),
              "manufacture_date": _iso(line.manufacture_date), "serial_number": line.serial_number,
              "reference": line.reference}
    _apply_data(line, data)
    line.candidate_index = index
    line.reviewed = True
    if line.product_id is None:
        products, method, pcode, _ = find_products(data, line.interpretation.get("normalized"))
        if len(products) == 1:
            line.product, line.match_method, line.product_code = products[0], method, pcode
    if line.location_id is None:
        line.location = _default_location(draft, line.product)
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    after = {"lot_number": line.lot_number, "expiry_date": _iso(line.expiry_date),
             "manufacture_date": _iso(line.manufacture_date), "serial_number": line.serial_number,
             "reference": line.reference}
    log(draft, user, "resolve", line=line, changes={k: [before[k], after[k]] for k in before if before[k] != after[k]},
        detail=f"Interpretación elegida: {line.interpretation['candidates'][index]['label']}")
    if remember:
        if not user.has_code("products.manage"):
            raise Forbidden("Recordar una interpretación requiere el permiso para modificar productos.")
        BarcodeInterpretation.objects.update_or_create(
            normalized=line.interpretation["normalized"],
            defaults={"data": {k: v for k, v in data.items() if k != "extra"} | {"extra": data.get("extra", [])},
                      "confirmed_by": user, "is_active": True})
        audit("barcode_interpretation_saved", user=user, entity="barcodeinterpretation",
              detail=f"{line.interpretation['normalized']} → {line.interpretation['candidates'][index]['label']}")
    return line


@transaction.atomic
def reinterpret(draft_id, line_id, user, corrected_code=None):
    """Vuelve a interpretar el código de la fila (o un código corregido). El código original se conserva."""
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    code = corrected_code if corrected_code is not None and corrected_code.strip() else line.raw_code
    result = analyze(code)
    before = {"product": _plain(line.product), "lot_number": line.lot_number, "expiry_date": _iso(line.expiry_date),
              "manufacture_date": _iso(line.manufacture_date), "serial_number": line.serial_number, "gtin": line.gtin}
    interp = public_interpretation(result)
    if corrected_code and corrected_code != line.raw_code:
        interp["corrected_from"] = line.raw_code
    line.interpretation = interp
    line.candidate_index = None
    line.reviewed = False
    products = result["_products"]
    if len(products) == 1:
        line.product, line.product_code, line.match_method = products[0], result["_product_code"], \
            result["match"]["method"]
    elif line.match_method != "manual":
        line.product, line.product_code = None, None
    if result["ambiguous"] and not result.get("remembered"):
        _apply_data(line, {"gtin": result["data"].get("gtin")})
    else:
        _apply_data(line, result["data"])
    if line.location_id is None:
        line.location = _default_location(draft, line.product)
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    after = {"product": _plain(line.product), "lot_number": line.lot_number, "expiry_date": _iso(line.expiry_date),
             "manufacture_date": _iso(line.manufacture_date), "serial_number": line.serial_number, "gtin": line.gtin}
    log(draft, user, "reinterpret" if not corrected_code else "correct_code", line=line,
        changes={k: [before[k], after[k]] for k in before if before[k] != after[k]},
        detail=(f"Código corregido: «{line.raw_code}» → «{corrected_code}»" if corrected_code else
                "Código reinterpretado con las reglas vigentes"))
    return line


@transaction.atomic
def identify(draft_id, line_id, user, product, associate=False, kind="proprietary", packaging="unit", unit=None):
    """Asigna un producto a una fila no reconocida y, opcionalmente, guarda el código en el catálogo."""
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    old = _plain(line.product)
    line.product = product
    line.match_method = "manual"
    line.pending_identification = False
    if line.location_id is None:
        line.location = _default_location(draft, product)
    pcode = None
    if associate:
        if not user.has_code("products.manage"):
            raise Forbidden("Asociar códigos al catálogo requiere el permiso para modificar productos.")
        interp = line.interpretation or {}
        code = line.gtin or interp.get("normalized") or line.raw_code
        if line.gtin:
            kind = kind if kind in ProductCode.GTIN_KINDS else "gtin_alt"
            if not ProductCode.objects.filter(product=product, kind="gtin", is_active=True).exists() and \
                    not product.manufacturer_barcode:
                kind = "gtin"
        pcode = save_product_code(user, product=product, code=code, kind=kind, packaging=packaging, unit=unit,
                                  notes=f"Asociado durante la recepción {draft.number}")
        line.product_code = pcode
        line.unit = unit
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    log(draft, user, "identify", line=line, changes={"product": [old, _plain(product)]},
        detail=(f"Código {pcode.code} asociado permanentemente a {product.name}" if pcode else
                "Producto asignado solo para esta recepción"))
    return line


@transaction.atomic
def mark_pending(draft_id, line_id, user):
    draft = lock(draft_id, user)
    line = draft.lines.select_for_update().get(pk=line_id)
    line.pending_identification = True
    validate_line(line, draft)
    line.save()
    log(draft, user, "pending_identification", line=line)
    return line


@transaction.atomic
def add_manual_line(draft_id, user, data):
    draft = lock(draft_id, user)
    product = data.get("product")
    line = ReceptionLine(draft=draft, line_no=_next_line_no(draft), source="manual", product=product,
                         match_method="manual", quantity=Decimal(str(data.get("quantity") or 1)),
                         lot_number=(data.get("lot_number") or "").strip(), expiry_date=_date(data.get("expiry_date")),
                         manufacture_date=_date(data.get("manufacture_date")),
                         serial_number=data.get("serial_number") or "", location=data.get("location"),
                         unit=data.get("unit"), unit_price=data.get("unit_price"),
                         observations=data.get("observations") or "", reviewed=True)
    if line.quantity <= 0:
        raise BusinessError("La cantidad debe ser mayor que cero.")
    if product is not None:
        g = ProductCode.objects.filter(product=product, kind="gtin", is_active=True).first()
        if g:
            line.gtin = g.normalized
        else:
            legacy, legacy_err = gtin_mod.validate(product.manufacturer_barcode or "")
            line.gtin = legacy if legacy and not legacy_err else ""
        line.reference = product.catalog_number
    if line.location is None:
        line.location = _default_location(draft, product)
    if line.location is not None and not _loc_usable(user, line.location):
        raise Forbidden("No tiene acceso a la sección de esa ubicación.")
    validate_line(line, draft)
    _recompute_key(line)
    line.save()
    log(draft, user, "manual_line", line=line, detail=f"{product.name if product else '—'} · lote {line.lot_number} · "
                                                       f"cantidad {line.quantity.normalize():f}")
    return line


# --------------------------------------------------------------------------- catálogo de códigos

def save_product_code(user, *, product, code, kind, packaging="unit", unit=None, supplier=None, notes="",
                      instance=None, is_active=True, packaging_label=""):
    """Crea o modifica un código. Impide que un código activo quede asociado a dos productos."""
    code = (code or "").strip()
    if not code:
        raise BusinessError("Indique el código.")
    normalized = ProductCode.normalize(code, kind)
    if kind in ProductCode.GTIN_KINDS:
        g, err = gtin_mod.validate(code)
        if err:
            raise BusinessError(f"GTIN {code}: {err}")
        normalized = g
    if unit is not None and unit.pk != product.unit_id and not ProductUnit.objects.filter(
            product=product, unit=unit).exists():
        raise BusinessError(f"{product.name} no tiene configurada la conversión para «{unit.name}». "
                            "Configúrela en la ficha del producto (Unidades alternativas).")
    if is_active:
        clash = ProductCode.objects.filter(normalized=normalized, is_active=True).exclude(
            pk=instance.pk if instance else None).select_related("product").first()
        if clash is not None:
            raise BusinessError(f"El código {code} ya está asociado a {clash.product.name} "
                                f"({clash.product.internal_code}). Desactívelo allí antes de asociarlo a otro producto.")
        legacy = Product.objects.exclude(pk=product.pk).filter(
            Q(manufacturer_barcode__in=gtin_mod.variants(normalized) | {code}) | Q(internal_barcode=code)).first()
        if legacy is not None:
            raise BusinessError(f"El código {code} figura como código de barras de {legacy.name} "
                                f"({legacy.internal_code}).")
        if kind == "gtin":
            other = ProductCode.objects.filter(product=product, kind="gtin", is_active=True).exclude(
                pk=instance.pk if instance else None).first()
            if other is not None:
                raise BusinessError(f"{product.name} ya tiene el GTIN principal {other.code}. Márquelo como "
                                    "alternativo o desactívelo primero.")
    fields = {"product": product, "code": code, "kind": kind, "packaging": packaging, "unit": unit,
              "supplier": supplier, "notes": notes, "is_active": is_active, "packaging_label": packaging_label}
    if instance is None:
        obj = ProductCode(created_by=user, **fields)
        action, changes = "product_code_created", {k: [None, _plain(v)] for k, v in fields.items()}
    else:
        obj = instance
        changes = {k: [_plain(getattr(obj, k)), _plain(v)] for k, v in fields.items() if getattr(obj, k) != v}
        for k, v in fields.items():
            setattr(obj, k, v)
        action = "product_code_updated"
    try:
        with transaction.atomic():
            obj.save()
    except IntegrityError:
        raise BusinessError("El código ya está asociado a otro producto, o el producto ya tiene un GTIN principal.")
    audit(action, user=user, obj=obj, entity="productcode", changes=changes,
          detail=f"{product.internal_code} · {product.name}")
    return obj


# --------------------------------------------------------------------------- confirmación

def summary(draft):
    lines = list(draft.lines.select_related("product", "location__section", "unit"))
    counted = draft.scans.filter(status=ScanEvent.Status.COUNTED).count()
    by_state = {}
    for ln in lines:
        by_state[ln.state] = by_state.get(ln.state, 0) + 1
    products = {ln.product_id or f"raw:{ln.raw_code}" for ln in lines}
    lots = {(ln.product_id, ln.lot_number) for ln in lines if ln.lot_number}
    sections = sorted({receipt_section(ln.location, draft, draft.user).name for ln in lines if ln.location})
    locations = sorted({ln.location.code for ln in lines if ln.location})
    return {
        "scans": counted,
        "lines": len(lines),
        "products": len(products),
        "lots": len(lots),
        "units": f"{sum((ln.quantity for ln in lines), Decimal(0)).normalize():f}",
        "with_warnings": by_state.get(State.WARNING, 0),
        "pending": sum(by_state.get(s, 0) for s in ReceptionLine.BLOCKING),
        "by_state": by_state,
        "sections": sections,
        "locations": locations,
        "supplier": str(draft.supplier) if draft.supplier_id else None,
        "purchase_order": draft.purchase_order_number or (draft.purchase_order.number if draft.purchase_order_id else None),
        "responsible": draft.user.get_full_name() or draft.user.username,
        "can_confirm": bool(lines) and not any(ln.state in ReceptionLine.BLOCKING for ln in lines),
    }


@transaction.atomic
def confirm(draft_id, user, confirm_key, request=None):
    """Registra definitivamente el ingreso. Todo o nada. Una segunda solicitud (doble clic o reintento) con el
    borrador ya confirmado devuelve el resultado existente sin registrar nada nuevo."""
    from apps.inventory import services as inv

    draft = ReceptionDraft.objects.select_for_update().get(pk=draft_id)
    _check_draft(draft, user, write=False)
    if not user.has_code("receipts.create"):
        raise Forbidden("No tiene permiso para registrar ingresos.")
    if draft.status == ReceptionDraft.Status.CONFIRMED:
        return draft, True
    if draft.status != ReceptionDraft.Status.OPEN:
        raise BusinessError(f"El borrador {draft.number} fue descartado.")
    if not confirm_key:
        raise BusinessError("Falta la clave de confirmación.")
    lines = list(draft.lines.select_for_update(of=("self",)).select_related("product", "location__section", "unit")
                 .order_by("line_no"))
    if not lines:
        raise BusinessError("La recepción no tiene productos.")
    blocking = []
    for ln in lines:
        validate_line(ln, draft)
        ln.save(update_fields=["state", "messages", "pending_identification"])
        if ln.state in ReceptionLine.BLOCKING:
            first = next((m["text"] for m in ln.messages if m["level"] in ("error", "review")), ln.get_state_display())
            blocking.append(f"Fila {ln.line_no}: {first}")
    if blocking:
        raise BusinessError("Corrija las filas pendientes antes de confirmar. " + " ".join(blocking[:5])
                            + (f" (y {len(blocking) - 5} más)" if len(blocking) > 5 else ""),
                            lines=[b for b in blocking])

    if is_purchase_reason(draft.reason) and not draft.purchase_order_id:
        policy = purchase_without_order_policy()
        if policy == "deny":
            raise BusinessError("Los ingresos por compra requieren una orden de compra (Configuración › Recepción).")
        if policy == "permission" and not user.has_code("receipts.without_order"):
            raise Forbidden("No tiene permiso para registrar un ingreso por compra sin orden de compra. Seleccione la "
                            "orden o solicite la autorización correspondiente.")
    # Se revalidan las discrepancias con la orden después de la revisión fila por fila (el exceso total puede
    # depender de varias filas).
    groups = {}
    for ln in lines:
        out_of_order = bool(draft.purchase_order_id and ln.exception_kind == "not_in_order")
        ln._receipt_section = receipt_section(ln.location, draft, user)
        groups.setdefault((ln._receipt_section.pk, out_of_order), []).append(ln)
    header = {"purchase_order_number": draft.purchase_order_number, "document_number": draft.document_number,
              "received_at": draft.received_at, "transport_conditions": draft.transport_conditions,
              "reception_temperature": draft.reception_temperature, "packaging_ok": draft.packaging_ok,
              "discrepancies": draft.discrepancies, "reason": draft.reason}
    all_warnings, receipts = [], []
    for (section_id, out_of_order), group in groups.items():
        items = []
        for ln in group:
            qty, factor = to_base_quantity(ln.product, ln.unit, ln.quantity)
            price = ln.unit_price
            if price is not None and factor != 1:
                price = (price / factor).quantize(Decimal("0.01"))
            items.append({"product": ln.product, "location": ln.location, "lot_number": ln.lot_number.strip(),
                          "expiry_date": ln.expiry_date, "manufacture_date": ln.manufacture_date,
                          "serial_number": ln.serial_number, "quantity": qty, "unit_price": price})
        extra = ""
        if out_of_order:
            extra = (f"Productos fuera de la orden {draft.purchase_order.number}, autorizados: "
                     + "; ".join(f"{ln.product.name} ({ln.exception_authorized_by.username}: {ln.exception_reason})"
                                 for ln in group))
        notes = "\n".join(x for x in (draft.notes, f"Recepción por escaneo {draft.number}.", extra) if x)
        receipt, warnings = inv.register_receipt(
            user=user, section=group[0]._receipt_section, items=items, supplier=draft.supplier,
            purchase_order=None if out_of_order else draft.purchase_order,
            over_receipt_justification=draft.over_receipt_justification,
            notes=notes, **{**header, "purchase_order_number": "" if out_of_order else header["purchase_order_number"]})
        for ln, ri in zip(group, receipt.items.order_by("id")):
            ln.receipt_item = ri
            ln.save(update_fields=["receipt_item"])
        receipts.append(receipt)
        all_warnings += warnings
        audit("receipt_created", user=user, request=request, obj=receipt, entity="receipt",
              detail=f"{receipt.number}: {len(items)} ítem(s) · recepción por escaneo {draft.number}")
    draft.status = ReceptionDraft.Status.CONFIRMED
    draft.confirmed_at = timezone.now()
    draft.confirmed_by = user
    draft.confirm_key = confirm_key
    draft.warnings = all_warnings
    draft.save()
    draft.receipts.set(receipts)
    s = summary(draft)
    log(draft, user, "confirm", detail=f"Ingreso confirmado: {', '.join(r.number for r in receipts)} · "
                                       f"{s['scans']} escaneo(s), {s['units']} unidad(es).")
    audit("reception_confirmed", user=user, request=request, obj=draft, entity="receptiondraft",
          detail=f"{draft.number} → {', '.join(r.number for r in receipts)}")
    return draft, False


def visible_drafts(user):
    qs = ReceptionDraft.objects.select_related("user", "section", "supplier")
    if not user.has_code("receipts.manage_drafts"):
        qs = qs.filter(user=user)
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(Q(section_id__in=ids) | Q(section__isnull=True))
    return qs


def location_choices(user, section_id=None):
    from apps.inventory.views import location_scope_q

    qs = Location.objects.filter(is_active=True)
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(location_scope_q(ids))
    if section_id:
        qs = qs.filter(location_scope_q([int(section_id)]))
    return qs.distinct()


__all__ = ["analyze", "scan", "confirm", "ConfirmationRequired"]

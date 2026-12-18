"""Flujo de solicitudes de compra: estados, transiciones, aprobadores, visibilidad y decisiones.

Reglas generales
- Toda transición se valida aquí (backend), con bloqueo de fila sobre la solicitud: dos aprobadores que
  deciden a la vez se serializan y el segundo recibe un error claro en lugar de una decisión contradictoria.
- Las notificaciones y correos se encolan con `transaction.on_commit`: un fallo de correo nunca revierte
  una decisión ya registrada.
- Una aprobación nunca mueve stock: el inventario cambia solo al registrar la recepción.
"""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import SystemSetting
from apps.inventory.services import Forbidden

from .models import (ApprovalRule, PurchaseOrder, PurchaseOrderAllocation, PurchaseRequest, PurchaseRequestApproval,
                     PurchaseRequestEvent, PurchaseRequestItem, PurchaseRequestVersion, RequestSequence)

S = PurchaseRequest.Status
D = PurchaseRequestApproval.Decision

# Colores de cada estado (los usa también la interfaz).
STATUS_COLORS = {
    S.DRAFT: "slate", S.PENDING: "amber", S.IN_REVIEW: "blue", S.CHANGES_REQUESTED: "orange",
    S.APPROVED: "green", S.PARTIALLY_APPROVED: "lime", S.REJECTED: "red", S.IN_PURCHASING: "indigo",
    S.ORDERED: "violet", S.PARTIALLY_RECEIVED: "cyan", S.RECEIVED: "teal", S.COMPLETED: "emerald",
    S.ADMIN_CLOSED: "amber", S.CANCELLED: "zinc",
}

# Transiciones manuales permitidas: acción → (estados de origen, estado de destino o None si se calcula).
TRANSITIONS = {
    "submit": ((S.DRAFT, S.CHANGES_REQUESTED), S.PENDING),
    "review": ((S.PENDING,), S.IN_REVIEW),
    "approve": ((S.PENDING, S.IN_REVIEW), None),
    "reject": ((S.PENDING, S.IN_REVIEW), S.REJECTED),
    "request_changes": ((S.PENDING, S.IN_REVIEW), S.CHANGES_REQUESTED),
    "cancel": ((S.DRAFT, S.PENDING, S.IN_REVIEW, S.CHANGES_REQUESTED, S.APPROVED, S.PARTIALLY_APPROVED,
                S.IN_PURCHASING), S.CANCELLED),
    "start_management": ((S.APPROVED, S.PARTIALLY_APPROVED), S.IN_PURCHASING),
    # Finalizar manualmente una solicitud recibida (heredado) o cerrarla administrativamente con cantidades que
    # no se recibirán (1.5.0). La finalización normal es automática al recibirse la última unidad.
    "complete": ((S.RECEIVED, S.ORDERED, S.PARTIALLY_RECEIVED, S.IN_PURCHASING, S.APPROVED, S.PARTIALLY_APPROVED),
                 None),
    "reassign": ((S.PENDING, S.IN_REVIEW), None),
}

SETTINGS_DEFAULTS = {
    "allow_partial_approval": True,
    "allow_self_approval": False,
    # Sin regla aplicable: "section" usa los responsables de la sección con permiso de aprobar y, si no hay,
    # cualquier usuario con permiso de aprobar y acceso a la sección. "none" exige una regla configurada.
    "fallback": "section",
    "reminders": {
        "enabled": True,
        "steps": [{"hours": 24, "action": "remind"}, {"hours": 48, "action": "remind"},
                  {"hours": 72, "action": "escalate"}],
        "business_hours": False, "work_start": 8, "work_end": 18, "workdays": [0, 1, 2, 3, 4],
        "max_per_day": 3,
    },
    # Órdenes de compra (1.5.0). Las órdenes generadas desde solicitudes aprobadas se emiten sin segunda aprobación.
    "direct_order_authorization": "always",  # always | above_amount | never (órdenes sin solicitud aprobada)
    "direct_order_amount": None,  # límite para above_amount, en la moneda de la orden
    "price_tolerance_pct": 10,  # % sobre el precio estimado de la solicitud que no requiere autorización
    "dashboard": {"overdue_hours": 48, "widgets": ["pending", "urgent", "overdue", "amount", "approved_month",
                                                  "rejected_month"]},
}


def get_settings():
    stored = SystemSetting.get("purchasing") or {}
    out = {**SETTINGS_DEFAULTS, **stored}
    for key in ("reminders", "dashboard"):
        out[key] = {**SETTINGS_DEFAULTS[key], **(stored.get(key) or {})}
    return out


# --------------------------------------------------------------------------- visibilidad y permisos


def visible_requests(user, qs=None):
    """Solicitudes que el usuario puede ver: todas, las de sus secciones, las propias y las que tiene asignadas."""
    qs = PurchaseRequest.objects.all() if qs is None else qs
    if user.has_code("purchasing.view_all"):
        return qs
    cond = Q(pk__in=PurchaseRequestApproval.objects.filter(user=user).values("request_id"))
    if user.has_code("purchasing.view_own") or user.has_code("purchasing.request"):
        cond |= Q(requested_by=user)
    if user.has_code("purchasing.view_section"):
        ids = user.section_ids()
        cond |= Q() if ids is None else Q(section_id__in=ids)
        if ids is None:
            return qs
    if user.has_code("purchasing.manage_approved") or user.has_code("purchasing.manage"):
        purchasable = Q(status__in=PurchaseRequest.PURCHASABLE + (S.RECEIVED, S.COMPLETED, S.ADMIN_CLOSED))
        ids = user.section_ids()
        cond |= purchasable if ids is None else purchasable & Q(section_id__in=ids)
    return qs.filter(cond)


def can_view(user, req):
    return visible_requests(user, PurchaseRequest.objects.filter(pk=req.pk)).exists()


def can_edit(user, req):
    if req.status not in PurchaseRequest.EDITABLE:
        return False
    if req.requested_by_id == user.id and user.has_code("purchasing.edit_own"):
        return True
    return user.has_code("purchasing.edit_any") and user.can_access_section(req.section_id)


def active_assignments(req, user=None):
    qs = PurchaseRequestApproval.objects.filter(request=req, round=req.approval_round, level=req.approval_level,
                                                is_active=True)
    return qs.filter(user=user) if user is not None else qs


def pending_assignment(req, user):
    """Asignación sin decidir del usuario en el nivel en curso (None si no le corresponde decidir)."""
    if req.status not in PurchaseRequest.AWAITING:
        return None
    return active_assignments(req, user).filter(decision="").first()


def pending_for_user(user):
    """Solicitudes que el usuario tiene asignadas y aún no ha decidido (contador «Solicitudes por aprobar»).
    Leer una notificación no cambia este número: solo lo cambia una decisión, cancelación o reasignación."""
    if not user.has_code("purchasing.approve"):
        return PurchaseRequest.objects.none()
    from django.db.models import F
    assigned = PurchaseRequestApproval.objects.filter(
        user=user, is_active=True, decision="", request__status__in=PurchaseRequest.AWAITING,
        round=F("request__approval_round"), level=F("request__approval_level"))
    return PurchaseRequest.objects.filter(pk__in=assigned.values("request_id"))


def allowed_actions(user, req):
    """Acciones disponibles para el usuario sobre la solicitud (la interfaz muestra solo estas; el backend
    vuelve a verificar cada una al ejecutarla)."""
    out = []
    own = req.requested_by_id == user.id
    if can_edit(user, req):
        out.append("edit")
        if (own or user.has_code("purchasing.edit_any")) and user.has_code("purchasing.submit"):
            out.append("submit")
    if req.status == S.DRAFT and user.has_code("purchasing.delete_draft") and (
            own or user.has_code("purchasing.edit_any")):
        out.append("delete")
    if pending_assignment(req, user) is not None:
        if user.has_code("purchasing.approve"):
            out.append("approve")
            if get_settings()["allow_partial_approval"]:
                out.append("approve_partial")
        if user.has_code("purchasing.reject"):
            out.append("reject")
        if user.has_code("purchasing.request_changes"):
            out.append("request_changes")
        if req.status == S.PENDING:
            out.append("review")
    if req.status in TRANSITIONS["reassign"][0] and user.has_code("purchasing.configure_flows"):
        out.append("reassign")
    if req.status in TRANSITIONS["cancel"][0] and user.has_code("purchasing.cancel") and (
            own or user.has_code("purchasing.edit_any") or user.has_code("purchasing.manage_approved")):
        if req.status in (S.DRAFT, S.PENDING, S.IN_REVIEW, S.CHANGES_REQUESTED) or user.has_code(
                "purchasing.manage_approved"):
            out.append("cancel")
    if user.has_code("purchasing.manage_approved"):
        if req.status in TRANSITIONS["start_management"][0]:
            out.append("start_management")
        if req.status in TRANSITIONS["complete"][0] and (
                req.status == S.RECEIVED or user.has_code("purchasing.close_requests")):
            out.append("complete")
        if req.status in PurchaseRequest.PURCHASABLE and any(i.product_id is None for i in req.items.all()):
            out.append("link_product")
    if req.status == S.REJECTED and user.has_code("purchasing.request") and own:
        out.append("duplicate")
    return out


# --------------------------------------------------------------------------- utilidades


def _event(req, action, user, before="", after="", detail=""):
    PurchaseRequestEvent.objects.create(request=req, action=action, from_status=before or "", to_status=after or "",
                                        user=user, detail=detail[:2000])


def _log(action, req, user, request=None, changes=None, detail=""):
    audit(f"purchase_request_{action}", user=user, request=request, obj=req, entity="purchaserequest",
          changes=changes or {}, detail=detail)


def _notify(event, req, **extra):
    from . import notify
    notify.emit(event, req, **extra)


def next_number():
    year = timezone.localdate().year
    seq, _ = RequestSequence.objects.select_for_update().get_or_create(year=year)
    seq.last += 1
    seq.save(update_fields=["last"])
    return f"SC-{year}-{seq.last:04d}"


def _stock_by_product(product_ids, section_id=None):
    from apps.inventory import availability
    from apps.inventory.models import StockBalance
    from apps.organization.rules import section_stock_q

    qs = StockBalance.objects.filter(product_id__in=product_ids)
    if section_id:
        qs = qs.filter(section_stock_q(section_id))
    return availability.by_product(qs)


def snapshot(req):
    return {
        "number": req.number, "version": req.version, "status": req.status, "section": req.section.name,
        "cost_center": req.cost_center, "priority": req.priority, "currency": req.currency,
        "required_date": str(req.required_date) if req.required_date else None,
        "justification": req.justification, "notes": req.notes,
        "items": [{"product": i.product_id, "name": i.display_name, "catalog_number": i.catalog_number,
                   "brand": i.brand_name, "quantity": str(i.quantity),
                   "unit_price": str(i.unit_price) if i.unit_price is not None else None,
                   "supplier": i.suggested_supplier_id, "notes": i.notes} for i in req.items.all()],
        "estimated_total": str(req.estimated_total),
    }


# --------------------------------------------------------------------------- creación y edición


def _write_items(req, user, items):
    if not items:
        raise BusinessError("La solicitud debe incluir al menos un producto.")
    seen = set()
    req.items.all().delete()
    product_ids = [i["product"].pk for i in items if i.get("product")]
    stock = _stock_by_product(product_ids)
    for pos, item in enumerate(items):
        product = item.get("product")
        qty = Decimal(str(item.get("quantity") or 0))
        if qty <= 0:
            raise BusinessError("Las cantidades deben ser mayores que cero.")
        if product is None:
            name = (item.get("new_product_name") or "").strip()
            if not name:
                raise BusinessError("Seleccione un producto del catálogo o indique el nombre del producto nuevo.")
            if not user.has_code("purchasing.request_new_product"):
                raise Forbidden("No tiene permiso para solicitar productos que no están en el catálogo.")
            key = ("new", name.lower())
        else:
            key = ("p", product.pk)
        if key in seen:
            raise BusinessError(f"{product.name if product else name} está repetido en la solicitud.")
        seen.add(key)
        price = item.get("unit_price")
        if price is None and product is not None and product.reference_price is not None \
                and product.currency == req.currency:
            price = product.reference_price
        supplier = item.get("suggested_supplier")
        if supplier is None and product is not None:
            supplier = product.get_preferred_supplier()
        PurchaseRequestItem.objects.create(
            request=req, product=product, position=pos, quantity=qty,
            new_product_name="" if product else name,
            catalog_number=item.get("catalog_number") or (product.catalog_number if product else ""),
            brand_name=item.get("brand_name") or (str(product.brand) if product and product.brand_id else ""),
            stock_at_request=stock.get(product.pk, Decimal(0)) if product else None,
            min_stock_at_request=product.min_stock if product else None,
            suggested_supplier=supplier, unit_price=price, notes=item.get("notes") or "")


HEADER = ("section", "cost_center", "priority", "required_date", "justification", "currency", "notes")


class NoApproverError(BusinessError):
    code = "no_approver"


def create_request(*, user, section, items, notes="", submit=False, request=None, parent=None, **header):
    """Crea la solicitud (borrador) y, si se pide, la envía a aprobación. Si el envío falla (p. ej. sin
    aprobador configurado), el borrador queda guardado y se informa el motivo."""
    req = _create(user=user, section=section, items=items, notes=notes, request=request, parent=parent, **header)
    if submit:
        submit_request(req=req, user=user, request=request)
        req.refresh_from_db()
    return req


@transaction.atomic
def _create(*, user, section, items, notes="", request=None, parent=None, **header):
    if not user.has_code("purchasing.request"):
        raise Forbidden("No tiene permiso para crear solicitudes de compra.")
    if not user.can_access_section(section.id):
        raise Forbidden("No tiene acceso a la sección indicada.")
    if not header.get("cost_center"):
        header["cost_center"] = section.cost_center
    req = PurchaseRequest.objects.create(section=section, requested_by=user, notes=notes, parent=parent,
                                         number=next_number(), status=S.DRAFT,
                                         **{k: v for k, v in header.items() if k in HEADER and v is not None})
    _write_items(req, user, items)
    _event(req, "created", user, "", S.DRAFT, f"Basada en {parent.number}." if parent else "")
    _log("created", req, user, request, changes={"estado": [None, S.DRAFT]},
         detail=f"Basada en {parent.number}" if parent else "")
    return req


@transaction.atomic
def update_request(*, req, user, items=None, request=None, **header):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not can_edit(user, req):
        if req.status not in PurchaseRequest.EDITABLE:
            raise BusinessError(f"La solicitud está «{req.get_status_display()}» y no puede modificarse. "
                                "Para cambiar lo aprobado, cancele y cree una nueva solicitud.")
        raise Forbidden("No tiene permiso para modificar esta solicitud.")
    section = header.get("section")
    if section is not None and not user.can_access_section(section.id):
        raise Forbidden("No tiene acceso a la sección indicada.")
    before = snapshot(req)
    for key in HEADER:
        if key in header and header[key] is not None:
            setattr(req, key, header[key])
    req.save()
    if items is not None:
        _write_items(req, user, items)
    after = snapshot(req)
    changes = {k: [before[k], after[k]] for k in after if before[k] != after[k] and k != "items"}
    if before["items"] != after["items"]:
        changes["productos"] = [before["items"], after["items"]]
    if changes:
        _event(req, "updated", user, req.status, req.status)
        _log("updated", req, user, request, changes=changes)
    return req


@transaction.atomic
def delete_draft(*, req, user, request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != S.DRAFT or req.versions.exists():
        raise BusinessError("Solo se eliminan borradores que nunca se enviaron a aprobación.")
    if not user.has_code("purchasing.delete_draft") or not (
            req.requested_by_id == user.id or user.has_code("purchasing.edit_any")):
        raise Forbidden("No tiene permiso para eliminar este borrador.")
    _log("deleted", req, user, request, changes={"estado": [S.DRAFT, None]}, detail=str(snapshot(req))[:2000])
    req.delete()


@transaction.atomic
def duplicate_rejected(*, req, user, request=None):
    """Nueva solicitud (borrador) basada en una rechazada; la original no se modifica."""
    if req.status != S.REJECTED:
        raise BusinessError("Solo una solicitud rechazada puede usarse como base para una nueva.")
    if req.requested_by_id != user.id and not user.has_code("purchasing.edit_any"):
        raise Forbidden("Solo el solicitante puede crear una nueva solicitud a partir de esta.")
    items = [{"product": i.product, "new_product_name": i.new_product_name, "quantity": i.quantity,
              "unit_price": i.unit_price, "suggested_supplier": i.suggested_supplier, "notes": i.notes,
              "catalog_number": i.catalog_number, "brand_name": i.brand_name} for i in req.items.all()]
    new = create_request(user=user, section=req.section, items=items, notes=req.notes, parent=req, request=request,
                         cost_center=req.cost_center, priority=req.priority, required_date=req.required_date,
                         justification=req.justification, currency=req.currency)
    _event(req, "derived", user, req.status, req.status, f"Se creó {new.number} a partir de esta solicitud.")
    return new


# --------------------------------------------------------------------------- aprobadores


def _amount_in(req, currency):
    """Importe estimado de la solicitud en la moneda de la regla. Solo convierte con tipos de cambio
    configurados; sin ellos devuelve None (no se suman monedas distintas)."""
    total = req.estimated_total
    if req.currency == currency:
        return total
    from apps.catalog.models import Rates

    rates = Rates()
    main = rates.to_main(total, req.currency)
    if main is None:
        return None
    if currency == rates.main:
        return main
    r = rates.rate(currency)
    return None if not r else main / r


def rule_matches(rule, req):
    if rule.sections.exists() and not rule.sections.filter(pk=req.section_id).exists():
        return False
    if rule.cost_centers and (req.cost_center or "").strip().lower() not in {
            c.strip().lower() for c in rule.cost_centers}:
        return False
    if rule.priorities and req.priority not in rule.priorities:
        return False
    cats = set(rule.categories.values_list("pk", flat=True))
    if cats:
        req_cats = {i.product.category_id for i in req.items.all() if i.product_id and i.product.category_id}
        if not (req_cats & cats):
            return False
    roles = set(rule.requester_roles.values_list("pk", flat=True))
    if roles and not req.requested_by.roles.filter(pk__in=roles).exists():
        return False
    if rule.min_amount is not None or rule.max_amount is not None:
        amount = _amount_in(req, rule.amount_currency)
        if amount is None:
            # Sin tipo de cambio configurado no se puede comparar: se aplica la regla (criterio conservador).
            return True
        if rule.min_amount is not None and amount < rule.min_amount:
            return False
        if rule.max_amount is not None and amount > rule.max_amount:
            return False
    return True


def _eligible(users, req, allow_self):
    out = []
    for u in users:
        if not u.is_active or not u.has_code("purchasing.approve") or not u.can_access_section(req.section_id):
            continue
        if u.pk == req.requested_by_id and not allow_self:
            continue
        if u not in out:
            out.append(u)
    return out


def _users_of(rule_users, roles):
    from apps.accounts.models import User

    users = list(rule_users.filter(is_active=True))
    role_ids = list(roles.values_list("pk", flat=True))
    if role_ids:
        users += list(User.objects.filter(is_active=True, roles__in=role_ids, roles__is_active=True).distinct())
    return users


def resolve_levels(req):
    """Niveles de aprobación de la solicitud: [{level, mode, rule, principals, substitutes}].
    Por nivel se toma la primera regla activa que coincide. Sin reglas aplica el respaldo configurado."""
    cfg = get_settings()
    by_level = {}
    for rule in ApprovalRule.objects.filter(is_active=True).order_by("level", "position", "id"):
        if rule.level in by_level or not rule_matches(rule, req):
            continue
        allow_self = rule.allow_self_approval or cfg["allow_self_approval"]
        by_level[rule.level] = {
            "level": rule.level, "mode": rule.mode, "rule": rule,
            "principals": _eligible(_users_of(rule.approver_users, rule.approver_roles), req, allow_self),
            "substitutes": _eligible(list(rule.substitute_users.filter(is_active=True)), req, allow_self),
        }
    if not by_level and cfg["fallback"] == "section":
        allow_self = cfg["allow_self_approval"]
        principals = _eligible(list(req.section.responsibles.filter(is_active=True)), req, allow_self)
        if not principals:
            from apps.accounts.models import User
            principals = _eligible(list(User.objects.filter(is_active=True)), req, allow_self)
        by_level[1] = {"level": 1, "mode": "any", "rule": None, "principals": principals, "substitutes": []}
    levels = [by_level[k] for k in sorted(by_level)]
    # Renumeración: los niveles quedan 1..n aunque la configuración salte números.
    for n, lv in enumerate(levels, start=1):
        lv["level"] = n
    return levels


def _assign_level(req, lv):
    """Crea las asignaciones de un nivel. Si no hay principal válido, actúan los reemplazantes."""
    people = [(u, PurchaseRequestApproval.Kind.PRINCIPAL) for u in lv["principals"]]
    subs = [(u, PurchaseRequestApproval.Kind.SUBSTITUTE) for u in lv["substitutes"] if u not in lv["principals"]]
    if not people:
        people, subs = subs, []
    rule = lv["rule"]
    mode = lv["mode"]
    for u, kind in people + subs:
        PurchaseRequestApproval.objects.get_or_create(
            request=req, round=req.approval_round, level=lv["level"], user=u,
            defaults={"kind": kind, "rule": rule, "mode": mode})
    return [u for u, _ in people], [u for u, _ in subs]


def _notify_missing_approver(req, user):
    from . import notify
    notify.missing_approver(req, user)


# --------------------------------------------------------------------------- envío y decisiones


def submit_request(*, req, user, request=None):
    result = _submit(req=req, user=user, request=request)
    if result is None:
        raise NoApproverError(
            "No hay un aprobador válido configurado para esta sección o tipo de solicitud. La solicitud quedó "
            "guardada sin enviar y se avisó a los responsables de configurar los flujos de aprobación.")
    return result


@transaction.atomic
def _submit(*, req, user, request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status not in TRANSITIONS["submit"][0]:
        raise BusinessError(f"La solicitud está «{req.get_status_display()}»; no puede enviarse a aprobación.")
    if not user.has_code("purchasing.submit"):
        raise Forbidden("No tiene permiso para enviar solicitudes a aprobación.")
    if req.requested_by_id != user.id and not (user.has_code("purchasing.edit_any")
                                               and user.can_access_section(req.section_id)):
        raise Forbidden("Solo el solicitante puede enviar esta solicitud.")
    if not req.items.exists():
        raise BusinessError("La solicitud debe incluir al menos un producto.")
    if not req.justification.strip():
        raise BusinessError("Indique la justificación de la compra antes de enviarla.")
    resubmission = req.status == S.CHANGES_REQUESTED
    before = req.status
    if resubmission:
        req.version += 1
    req.approval_round += 1
    levels = resolve_levels(req)
    if not levels or not (levels[0]["principals"] or levels[0]["substitutes"]):
        req.approver_missing = True
        PurchaseRequest.objects.filter(pk=req.pk).update(approver_missing=True)
        transaction.on_commit(lambda: _notify_missing_approver(req, user))
        _event(req, "no_approver", user, before, before,
               "No hay un aprobador válido configurado para esta solicitud.")
        _log("no_approver", req, user, request, detail="Envío bloqueado: sin aprobador válido.")
        return None
    for i in req.items.all():  # una nueva ronda parte sin decisiones por ítem
        if i.approved_quantity is not None or i.modification_reason:
            i.approved_quantity, i.modification_reason, i.decided_by = None, "", None
            i.save(update_fields=["approved_quantity", "modification_reason", "decided_by"])
    req.status = S.PENDING
    req.approval_level = 1
    req.approver_missing = False
    req.last_reminder_step = 0
    req.submitted_at = timezone.now()
    req.resolved_by, req.resolved_at, req.rejection_reason = None, None, None
    req.save()
    PurchaseRequestVersion.objects.create(request=req, version=req.version, data=snapshot(req), created_by=user)
    principals, subs = _assign_level(req, levels[0])
    names = ", ".join(u.get_full_name() or u.username for u in principals)
    _event(req, "resubmitted" if resubmission else "submitted", user, before, S.PENDING,
           f"Asignada a {names}." + (f" Versión {req.version}." if resubmission else ""))
    _log("resubmitted" if resubmission else "submitted", req, user, request,
         changes={"estado": [before, S.PENDING], "aprobadores": [None, [u.username for u in principals]]})
    event = "request_corrected" if resubmission else "request_submitted"
    rid, rnd = req.pk, req.approval_round
    transaction.on_commit(lambda: _notify(event, PurchaseRequest.objects.get(pk=rid), round=rnd, level=1))
    return req


@transaction.atomic
def mark_in_review(*, req, user, request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != S.PENDING:
        return req
    if pending_assignment(req, user) is None:
        raise Forbidden("Esta solicitud no está asignada a usted.")
    req.status = S.IN_REVIEW
    req.save(update_fields=["status", "updated_at"])
    _event(req, "in_review", user, S.PENDING, S.IN_REVIEW)
    _log("in_review", req, user, request, changes={"estado": [S.PENDING, S.IN_REVIEW]})
    return req


def _lock_for_decision(req, user, perm):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status not in PurchaseRequest.AWAITING:
        raise BusinessError(f"La solicitud ya fue resuelta: está «{req.get_status_display()}».")
    if not user.has_code(perm):
        raise Forbidden("No tiene permiso para esta acción.")
    assignment = PurchaseRequestApproval.objects.select_for_update().filter(
        request=req, round=req.approval_round, level=req.approval_level, user=user, is_active=True).first()
    if assignment is None:
        raise Forbidden("Esta solicitud no está asignada a usted para aprobación.")
    if assignment.decision:
        raise BusinessError("Usted ya registró su decisión sobre esta solicitud.")
    if req.requested_by_id == user.id:
        rule = assignment.rule
        if not ((rule and rule.allow_self_approval) or get_settings()["allow_self_approval"]):
            raise Forbidden("No puede aprobar ni rechazar su propia solicitud.")
    return req, assignment


@transaction.atomic
def approve(*, req, user, notes="", items=None, request=None):
    """Aprueba (total o parcialmente). `items`: [{id, approved_quantity, reason}] para aprobación parcial.
    Una cantidad 0 rechaza ese producto dentro de la misma solicitud."""
    req, assignment = _lock_for_decision(req, user, "purchasing.approve")
    partial = False
    item_changes = {}
    if items:
        if not get_settings()["allow_partial_approval"]:
            raise BusinessError("La aprobación parcial está desactivada en la configuración de compras.")
        by_id = {i.pk: i for i in req.items.select_for_update()}
        for row in items:
            item = by_id.get(int(row.get("id") or 0))
            if item is None:
                raise BusinessError("Uno de los productos no pertenece a la solicitud.")
            qty = Decimal(str(row.get("approved_quantity")))
            if qty < 0 or qty > item.quantity:
                raise BusinessError(f"{item.display_name}: la cantidad aprobada debe estar entre 0 y "
                                    f"{item.quantity.normalize():f}.")
            # En varios niveles, cada nivel solo puede reducir lo autorizado por el anterior.
            ceiling = item.approved_quantity if item.approved_quantity is not None else item.quantity
            if qty > ceiling:
                raise BusinessError(f"{item.display_name}: no puede aprobar más de lo autorizado en el nivel "
                                    f"anterior ({ceiling.normalize():f}).")
            reason = (row.get("reason") or "").strip()
            if qty != ceiling and not reason:
                raise BusinessError(f"{item.display_name}: indique el motivo de la modificación de cantidad.")
            if qty != ceiling or item.approved_quantity is not None:
                item_changes[item.display_name] = [str(ceiling.normalize()), str(qty.normalize())]
                item.approved_quantity, item.decided_by = qty, user
                item.modification_reason = reason
                item.save(update_fields=["approved_quantity", "decided_by", "modification_reason"])
        if all((i.quantity if i.approved_quantity is None else i.approved_quantity) == 0 for i in by_id.values()):
            raise BusinessError("Aprobó cantidad cero en todos los productos: use «Rechazar solicitud».")
    partial = req.items.exclude(approved_quantity__isnull=True).filter(
        approved_quantity__lt=models_F("quantity")).exists()
    assignment.decision = D.PARTIAL if partial and item_changes else D.APPROVED
    assignment.decided_at, assignment.notes = timezone.now(), notes
    assignment.save(update_fields=["decision", "decided_at", "notes"])
    before = req.status
    level_done = assignment.mode == "any" or not active_assignments(req).filter(
        decision="", kind__in=(PurchaseRequestApproval.Kind.PRINCIPAL, PurchaseRequestApproval.Kind.REASSIGNED,
                               PurchaseRequestApproval.Kind.ESCALATION)).exclude(pk=assignment.pk).exists()
    detail = notes.strip()
    if not level_done:
        _event(req, "approval_recorded", user, before, before,
               f"Aprobación registrada (nivel {req.approval_level}); faltan otros aprobadores." + (
                   f" {detail}" if detail else ""))
        _log("approval_recorded", req, user, request, changes=item_changes, detail=detail)
        return req
    levels = resolve_levels(req)
    if req.approval_level < len(levels):
        req.approval_level += 1
        req.status = S.PENDING
        req.last_reminder_step = 0
        req.save(update_fields=["approval_level", "status", "last_reminder_step", "updated_at"])
        principals, _ = _assign_level(req, levels[req.approval_level - 1])
        _event(req, "level_approved", user, before, S.PENDING,
               f"Nivel {req.approval_level - 1} aprobado. Pasa al nivel {req.approval_level}: "
               f"{', '.join(u.username for u in principals) or 'sin aprobador'}." + (f" {detail}" if detail else ""))
        _log("level_approved", req, user, request, changes={"nivel": [req.approval_level - 1, req.approval_level],
                                                              **item_changes}, detail=detail)
        rid, rnd, lvl = req.pk, req.approval_round, req.approval_level
        transaction.on_commit(lambda: _notify("request_submitted", PurchaseRequest.objects.get(pk=rid), round=rnd,
                                              level=lvl))
        return req
    partial = req.items.exclude(approved_quantity__isnull=True).filter(
        approved_quantity__lt=models_F("quantity")).exists()
    req.status = S.PARTIALLY_APPROVED if partial else S.APPROVED
    req.resolved_by, req.resolved_at = user, timezone.now()
    req.resolution_notes = detail
    req.save()
    _event(req, "approved_partial" if partial else "approved", user, before, req.status, detail)
    _log("approved_partial" if partial else "approved", req, user, request,
         changes={"estado": [before, req.status], **item_changes}, detail=detail)
    rid = req.pk
    transaction.on_commit(lambda: _notify("request_approved", PurchaseRequest.objects.get(pk=rid)))
    return req


def models_F(name):
    from django.db.models import F
    return F(name)


@transaction.atomic
def reject(*, req, user, reason=None, notes="", request=None):
    if reason is None:
        raise BusinessError("Seleccione el motivo del rechazo.")
    if not reason.is_active or reason.option_list.code != "motivos_rechazo_compra":
        raise BusinessError("Motivo de rechazo no válido.")
    if reason.behavior.get("requires_notes") and not notes.strip():
        raise BusinessError("Para este motivo debe detallar las observaciones.")
    req, assignment = _lock_for_decision(req, user, "purchasing.reject")
    assignment.decision, assignment.decided_at, assignment.notes = D.REJECTED, timezone.now(), notes
    assignment.save(update_fields=["decision", "decided_at", "notes"])
    before = req.status
    req.status = S.REJECTED
    req.rejection_reason = reason
    req.resolution_notes = notes.strip()
    req.resolved_by, req.resolved_at = user, timezone.now()
    req.save()
    _event(req, "rejected", user, before, S.REJECTED, f"Motivo: {reason.label}." + (
        f" {notes.strip()}" if notes.strip() else ""))
    _log("rejected", req, user, request, changes={"estado": [before, S.REJECTED], "motivo": [None, reason.label]},
         detail=notes.strip())
    rid = req.pk
    transaction.on_commit(lambda: _notify("request_rejected", PurchaseRequest.objects.get(pk=rid)))
    return req


@transaction.atomic
def request_changes(*, req, user, notes, request=None):
    if not (notes or "").strip():
        raise BusinessError("Indique qué información debe corregirse.")
    req, assignment = _lock_for_decision(req, user, "purchasing.request_changes")
    assignment.decision, assignment.decided_at, assignment.notes = D.CHANGES, timezone.now(), notes
    assignment.save(update_fields=["decision", "decided_at", "notes"])
    before = req.status
    req.status = S.CHANGES_REQUESTED
    req.resolution_notes = notes.strip()
    req.save()
    _event(req, "changes_requested", user, before, S.CHANGES_REQUESTED, notes.strip())
    _log("changes_requested", req, user, request, changes={"estado": [before, S.CHANGES_REQUESTED]},
         detail=notes.strip())
    rid = req.pk
    transaction.on_commit(lambda: _notify("changes_requested", PurchaseRequest.objects.get(pk=rid)))
    return req


@transaction.atomic
def cancel(*, req, user, notes="", request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if "cancel" not in allowed_actions(user, req):
        if req.status not in TRANSITIONS["cancel"][0]:
            raise BusinessError(f"La solicitud está «{req.get_status_display()}» y no puede cancelarse.")
        raise Forbidden("No tiene permiso para cancelar esta solicitud.")
    if active_allocations(req).exists():
        raise BusinessError("La solicitud tiene productos en órdenes de compra vigentes. Cancele primero la orden.")
    if not notes.strip() and req.status not in (S.DRAFT,):
        raise BusinessError("Indique el motivo de la cancelación.")
    before = req.status
    req.status = S.CANCELLED
    req.resolution_notes = notes.strip()
    req.resolved_by, req.resolved_at = user, timezone.now()
    req.save()
    _event(req, "cancelled", user, before, S.CANCELLED, notes.strip())
    _log("cancelled", req, user, request, changes={"estado": [before, S.CANCELLED]}, detail=notes.strip())
    rid, was_pending = req.pk, before in PurchaseRequest.AWAITING
    transaction.on_commit(lambda: _notify("request_cancelled", PurchaseRequest.objects.get(pk=rid),
                                          notify_approvers=was_pending))
    return req


@transaction.atomic
def reassign(*, req, user, from_user, to_user, notes="", request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not user.has_code("purchasing.configure_flows"):
        raise Forbidden("No tiene permiso para reasignar aprobaciones.")
    if req.status not in PurchaseRequest.AWAITING:
        raise BusinessError("Solo se reasignan solicitudes pendientes de aprobación.")
    if not _eligible([to_user], req, get_settings()["allow_self_approval"]):
        raise BusinessError(f"{to_user.username} no puede aprobar esta solicitud (permiso, sección o es el "
                            "solicitante).")
    current = active_assignments(req).filter(user=from_user, decision="").first()
    if current is None:
        raise BusinessError(f"{from_user.username} no tiene esta solicitud pendiente.")
    current.is_active = False
    current.save(update_fields=["is_active"])
    obj, created = PurchaseRequestApproval.objects.get_or_create(
        request=req, round=req.approval_round, level=req.approval_level, user=to_user,
        defaults={"kind": PurchaseRequestApproval.Kind.REASSIGNED, "rule": current.rule, "mode": current.mode})
    if not created:
        obj.is_active, obj.kind = True, PurchaseRequestApproval.Kind.REASSIGNED
        obj.save(update_fields=["is_active", "kind"])
    _event(req, "reassigned", user, req.status, req.status,
           f"De {from_user.username} a {to_user.username}." + (f" {notes.strip()}" if notes.strip() else ""))
    _log("reassigned", req, user, request, changes={"aprobador": [from_user.username, to_user.username]},
         detail=notes.strip())
    rid, uid = req.pk, to_user.pk
    transaction.on_commit(lambda: _notify("request_reassigned", PurchaseRequest.objects.get(pk=rid),
                                          new_approver_id=uid))
    return req


def escalate(req, users, step):
    """Agrega responsables de escalamiento al nivel en curso (desde los recordatorios)."""
    added = []
    for u in _eligible(users, req, get_settings()["allow_self_approval"]):
        obj, created = PurchaseRequestApproval.objects.get_or_create(
            request=req, round=req.approval_round, level=req.approval_level, user=u,
            defaults={"kind": PurchaseRequestApproval.Kind.ESCALATION, "mode": "any"})
        if created:
            added.append(u)
    if added:
        _event(req, "escalated", None, req.status, req.status,
               f"Escalada a {', '.join(u.username for u in added)} por falta de respuesta.")
        audit("purchase_request_escalated", obj=req, entity="purchaserequest",
              changes={"aprobadores": [None, [u.username for u in added]]}, detail=f"Recordatorio {step}")
    return added


# --------------------------------------------------------------------------- gestión de compras


def active_allocations(req):
    return PurchaseOrderAllocation.objects.filter(request_item__request=req).exclude(
        order_item__order__status=PurchaseOrder.Status.CANCELLED)


def allocated_by_item(item_ids):
    """(asignado vigente, recibido) por ítem de solicitud. Lo cancelado formalmente en una orden no cuenta como
    asignado: vuelve a estar disponible para ordenarse."""
    rows = PurchaseOrderAllocation.objects.filter(request_item_id__in=item_ids).exclude(
        order_item__order__status=PurchaseOrder.Status.CANCELLED).values("request_item_id").annotate(
        q=Sum("quantity"), c=Sum("cancelled_quantity"), r=Sum("received_quantity"))
    return {r["request_item_id"]: ((r["q"] or Decimal(0)) - (r["c"] or Decimal(0)), r["r"] or Decimal(0))
            for r in rows}


def reception_progress(req):
    """Avance de recepción por ítem autorizado: autorizado, asignado, recibido y pendiente."""
    items = [i for i in req.items.select_related("product").all() if i.authorized_quantity > 0]
    alloc = allocated_by_item([i.pk for i in items])
    rows = []
    for i in items:
        assigned, received = alloc.get(i.pk, (Decimal(0), Decimal(0)))
        received = min(received, i.authorized_quantity)
        rows.append({"item": i.pk, "product": i.display_name, "authorized": i.authorized_quantity,
                     "assigned": assigned, "received": received,
                     "pending": max(i.authorized_quantity - received, Decimal(0))})
    return rows


@transaction.atomic
def start_management(*, req, user, request=None):
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not user.has_code("purchasing.manage_approved"):
        raise Forbidden("No tiene permiso para gestionar solicitudes aprobadas.")
    if req.status not in TRANSITIONS["start_management"][0]:
        raise BusinessError(f"La solicitud está «{req.get_status_display()}».")
    before = req.status
    req.status = S.IN_PURCHASING
    req.save(update_fields=["status", "updated_at"])
    _event(req, "in_purchasing", user, before, S.IN_PURCHASING)
    _log("in_purchasing", req, user, request, changes={"estado": [before, S.IN_PURCHASING]})
    return req


@transaction.atomic
def link_product(*, req, user, item_id, product, request=None):
    """Asocia un producto del catálogo a una línea «producto nuevo» ya autorizada, para poder ordenarla."""
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if not user.has_code("purchasing.manage_approved"):
        raise Forbidden("No tiene permiso para gestionar solicitudes aprobadas.")
    if req.status not in PurchaseRequest.PURCHASABLE:
        raise BusinessError(f"La solicitud está «{req.get_status_display()}».")
    item = req.items.filter(pk=item_id).first()
    if item is None:
        raise BusinessError("El producto no pertenece a esta solicitud.")
    if item.product_id:
        raise BusinessError("Este producto ya está asociado al catálogo.")
    if not product.is_active:
        raise BusinessError("El producto del catálogo está inactivo.")
    item.product = product
    item.save(update_fields=["product"])
    detail = f"«{item.new_product_name}» asociado a {product.internal_code} · {product.name}"
    _event(req, "product_linked", user, detail=detail)
    _log("product_linked", req, user, request, changes={"producto": [item.new_product_name, product.internal_code]},
         detail=detail)
    return req


@transaction.atomic
def complete(*, req, user, notes="", request=None):
    """Finaliza una solicitud recibida por completo (heredado) o la cierra administrativamente, con autorización y
    justificación, registrando las cantidades aprobadas que no se recibirán."""
    req = PurchaseRequest.objects.select_for_update().get(pk=req.pk)
    if req.status not in TRANSITIONS["complete"][0]:
        raise BusinessError(f"La solicitud está «{req.get_status_display()}»; no puede finalizarse.")
    before = req.status
    now = timezone.now()
    if req.status == S.RECEIVED:
        if not user.has_code("purchasing.manage_approved"):
            raise Forbidden("No tiene permiso para finalizar solicitudes.")
        req.status, req.closed_at, req.closed_by = S.COMPLETED, now, user
        req.save(update_fields=["status", "closed_at", "closed_by", "updated_at"])
        _event(req, "completed", user, before, S.COMPLETED, notes.strip())
        _log("completed", req, user, request, changes={"estado": [before, S.COMPLETED]}, detail=notes.strip())
        return req
    if not user.has_code("purchasing.close_requests"):
        raise Forbidden("No tiene permiso para el cierre administrativo de solicitudes.")
    if not notes.strip():
        raise BusinessError("Indique la justificación del cierre: qué no se recibirá y por qué.")
    open_lines = (PurchaseOrderAllocation.objects.filter(request_item__request=req)
                  .exclude(order_item__order__status__in=(PurchaseOrder.Status.CANCELLED, PurchaseOrder.Status.RECEIVED))
                  .select_related("order_item__order"))
    waiting = sorted({a.order_item.order.number for a in open_lines
                      if a.quantity - a.cancelled_quantity - a.received_quantity > 0})
    if waiting:
        raise BusinessError("Hay cantidades pendientes de recepción en " + ", ".join(waiting) + ". Cancélelas "
                            "formalmente en la orden (o espere su recepción) antes del cierre administrativo.")
    progress = reception_progress(req)
    req.unreceived = [{"item": r["item"], "producto": r["product"], "autorizado": str(r["authorized"]),
                       "recibido": str(r["received"]), "no_recibido": str(r["pending"])}
                      for r in progress if r["pending"] > 0]
    req.status, req.closed_at, req.closed_by = S.ADMIN_CLOSED, now, user
    req.closure_notes, req.completed_automatically = notes.strip(), False
    req.save(update_fields=["status", "closed_at", "closed_by", "closure_notes", "completed_automatically",
                            "unreceived", "updated_at"])
    detail = notes.strip() + (" · No recibido: " + "; ".join(
        f"{u['producto']} {Decimal(u['no_recibido']).normalize():f}" for u in req.unreceived) if req.unreceived else "")
    _event(req, "admin_closed", user, before, S.ADMIN_CLOSED, detail)
    _log("admin_closed", req, user, request, changes={"estado": [before, S.ADMIN_CLOSED],
                                                       "no_recibido": req.unreceived}, detail=notes.strip())
    return req


def sync_status(req_id, user=None):
    """Recalcula el estado de compra de la solicitud a partir de sus órdenes y recepciones.
    Se llama dentro de la transacción que crea o cambia una orden, registra o anula una recepción.

    1.5.0: cuando se recibe la última unidad aprobada (considerando todas sus órdenes, de uno o varios
    proveedores) la solicitud se FINALIZA automáticamente («Finalizada», por el sistema). Si después se anula
    una recepción, la solicitud finalizada automáticamente se reabre."""
    req = PurchaseRequest.objects.select_for_update().get(pk=req_id)
    auto_done = req.status == S.COMPLETED and req.completed_automatically
    if req.status not in PurchaseRequest.PURCHASABLE + (S.RECEIVED,) and not auto_done:
        return req
    items = [i for i in req.items.all() if i.authorized_quantity > 0]
    alloc = allocated_by_item([i.pk for i in items])
    # «Orden de compra emitida» = enviada al proveedor (o posterior). Una orden en borrador o emitida
    # internamente sigue «En gestión de compras».
    emitted = set(PurchaseOrderAllocation.objects.filter(request_item__request=req, order_item__order__status__in=(
        PurchaseOrder.Status.SENT, PurchaseOrder.Status.CONFIRMED,
        PurchaseOrder.Status.PARTIALLY_RECEIVED, PurchaseOrder.Status.RECEIVED)).values_list("request_item_id",
                                                                                           flat=True))
    authorized = sum((i.authorized_quantity for i in items), Decimal(0))
    allocated = sum((alloc.get(i.pk, (0, 0))[0] for i in items), Decimal(0))
    received = sum((min(alloc.get(i.pk, (0, 0))[1], i.authorized_quantity) for i in items), Decimal(0))
    before = req.status
    if authorized and received >= authorized:
        target = S.COMPLETED
    elif received > 0:
        target = S.PARTIALLY_RECEIVED
    elif allocated >= authorized and authorized and all(i.pk in emitted for i in items):
        target = S.ORDERED
    elif allocated > 0:
        target = S.IN_PURCHASING
    else:
        target = before if before in (S.APPROVED, S.PARTIALLY_APPROVED, S.IN_PURCHASING) else S.IN_PURCHASING
    if target == before:
        return req
    rid = req.pk
    if target == S.COMPLETED:
        req.status, req.completed_automatically = S.COMPLETED, True
        req.closed_at, req.closed_by = timezone.now(), None
        req.save(update_fields=["status", "completed_automatically", "closed_at", "closed_by", "updated_at"])
        detail = (f"Se recibió la totalidad de lo aprobado ({received.normalize():f} unidad(es)) en "
                  f"{len(order_numbers(req))} orden(es) de compra. Finalizada automáticamente por el sistema.")
        _event(req, "completed_auto", None, before, S.COMPLETED, detail)
        audit("purchase_request_auto_completed", user=None, username="sistema", obj=req, entity="purchaserequest",
              changes={"estado": [before, S.COMPLETED]}, detail=detail)
        transaction.on_commit(lambda: _notify("reception_complete", PurchaseRequest.objects.get(pk=rid)))
        return req
    reopened = auto_done
    req.status = target
    if reopened:
        req.completed_automatically, req.closed_at = False, None
    req.save(update_fields=["status", "completed_automatically", "closed_at", "updated_at"])
    if reopened:
        detail = "Reabierta: se anuló una recepción y hay cantidades aprobadas pendientes de recibir."
        _event(req, "reopened", user, before, target, detail)
        audit("purchase_request_reopened", user=user, obj=req, entity="purchaserequest",
              changes={"estado": [before, target]}, detail=detail)
    else:
        _event(req, f"status_{target}", user, before, target)
        audit("purchase_request_status_sync", user=user, obj=req, entity="purchaserequest",
              changes={"estado": [before, target]})
    if target == S.ORDERED:
        transaction.on_commit(lambda: _notify("order_issued", PurchaseRequest.objects.get(pk=rid)))
    return req


def order_numbers(req):
    return sorted(set(PurchaseOrderAllocation.objects.filter(request_item__request=req).exclude(
        order_item__order__status=PurchaseOrder.Status.CANCELLED).values_list("order_item__order__number", flat=True)))


def waiting_hours(req, now=None):
    if not req.submitted_at or req.status not in PurchaseRequest.AWAITING:
        return None
    start = PurchaseRequestEvent.objects.filter(
        request=req, action__in=("submitted", "resubmitted", "level_approved")).order_by("-created_at").values_list(
        "created_at", flat=True).first() or req.submitted_at
    return round(((now or timezone.now()) - start).total_seconds() / 3600, 1)


def business_hours_between(start, end, cfg):
    """Horas hábiles entre dos instantes según la jornada configurada (días y horario)."""
    if not cfg.get("business_hours"):
        return (end - start).total_seconds() / 3600
    tz = timezone.get_current_timezone()
    start, end = timezone.localtime(start, tz), timezone.localtime(end, tz)
    ws, we = int(cfg.get("work_start", 8)), int(cfg.get("work_end", 18))
    days = set(cfg.get("workdays") or [0, 1, 2, 3, 4])
    total = 0.0
    day = start.date()
    while day <= end.date():
        if day.weekday() in days:
            a = timezone.make_aware(datetime.datetime.combine(day, datetime.time(ws)), tz)
            b = timezone.make_aware(datetime.datetime.combine(day, datetime.time(we)), tz)
            lo, hi = max(a, start), min(b, end)
            if hi > lo:
                total += (hi - lo).total_seconds() / 3600
        day += datetime.timedelta(days=1)
    return total

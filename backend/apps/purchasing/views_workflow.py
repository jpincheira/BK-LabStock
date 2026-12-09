"""API de solicitudes de compra, flujos de aprobación, plantillas de notificación, cola de correo y
estadísticas de compras. Cada acción vuelve a verificar permisos y estado en `workflow` (ocultar un botón en la
interfaz no basta)."""
import datetime
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role, User
from apps.catalog.models import Category, Product, Supplier
from apps.core import mailer
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import AuditLog, NotificationTemplate, OptionItem, OutgoingEmail, Section, SystemSetting
from apps.core.notification_templates import EVENTS, RECIPIENT_TYPES, VARIABLES
from apps.custom.fields import CustomFieldsMixin

from . import notify, stats, workflow
from .models import (ApprovalRule, Priority, PurchaseOrderAllocation, PurchaseRequest, PurchaseRequestApproval,
                     PurchaseRequestItem)

S = PurchaseRequest.Status
MONEY = DecimalField(max_digits=18, decimal_places=2)


def with_totals(qs):
    line = PurchaseRequestItem.objects.filter(request=OuterRef("pk"), unit_price__isnull=False).values(
        "request").annotate(t=Sum(ExpressionWrapper(F("quantity") * F("unit_price"), output_field=MONEY))).values("t")
    count = PurchaseRequestItem.objects.filter(request=OuterRef("pk")).values("request").annotate(
        c=Count("pk")).values("c")
    return qs.annotate(total_estimated=Coalesce(Subquery(line, output_field=MONEY), Value(Decimal(0)),
                                                output_field=MONEY),
                       item_count=Coalesce(Subquery(count), Value(0)))


# --------------------------------------------------------------------------- serializadores


class ItemSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="display_name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True, default=None)
    unit = serializers.CharField(source="product.unit.name", read_only=True, default=None)
    category = serializers.IntegerField(source="product.category_id", read_only=True, default=None)
    supplier_name = serializers.CharField(source="suggested_supplier.__str__", read_only=True, default=None)
    decided_by_name = serializers.CharField(source="decided_by.username", read_only=True, default=None)
    authorized_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    rejected_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = PurchaseRequestItem
        fields = ["id", "product", "product_code", "name", "new_product_name", "catalog_number", "brand_name", "unit",
                  "category", "quantity", "approved_quantity", "authorized_quantity", "rejected_quantity",
                  "modification_reason", "decided_by_name", "stock_at_request", "min_stock_at_request",
                  "suggested_supplier", "supplier_name", "unit_price", "notes"]


def _user_name(u):
    return (u.get_full_name() or u.username) if u else None


class RequestListSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "purchase_request"
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    priority_label = serializers.CharField(source="get_priority_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True)
    requested_by_name = serializers.SerializerMethodField()
    resolved_by_name = serializers.SerializerMethodField()
    color = serializers.SerializerMethodField()
    total_estimated = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    item_count = serializers.IntegerField(read_only=True)
    waiting_hours = serializers.SerializerMethodField()
    approvers = serializers.SerializerMethodField()
    items = ItemSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseRequest
        fields = ["custom", "id", "number", "section", "section_name", "cost_center", "status", "status_label",
                  "color", "priority", "priority_label", "required_date", "justification", "currency", "notes",
                  "resolution_notes", "requested_by", "requested_by_name", "resolved_by_name", "created_at",
                  "submitted_at", "resolved_at", "total_estimated", "item_count", "waiting_hours", "approvers",
                  "approval_level", "version", "approver_missing", "items"]

    def get_requested_by_name(self, obj):
        return _user_name(obj.requested_by)

    def get_resolved_by_name(self, obj):
        return _user_name(obj.resolved_by)

    def get_color(self, obj):
        return workflow.STATUS_COLORS.get(obj.status, "slate")

    def get_waiting_hours(self, obj):
        return workflow.waiting_hours(obj)

    def get_approvers(self, obj):
        if obj.status not in PurchaseRequest.AWAITING:
            return []
        return [{"id": a.user_id, "name": _user_name(a.user), "kind": a.kind, "decision": a.decision}
                for a in obj.approvals.all() if a.round == obj.approval_round and a.level == obj.approval_level
                and a.is_active]


class RequestDetailSerializer(RequestListSerializer):
    allowed_actions = serializers.SerializerMethodField()
    approvals_history = serializers.SerializerMethodField()
    timeline = serializers.SerializerMethodField()
    versions = serializers.SerializerMethodField()
    current_stock = serializers.SerializerMethodField()
    purchasing = serializers.SerializerMethodField()
    rejection_reason_label = serializers.CharField(source="rejection_reason.label", read_only=True, default=None)
    parent_number = serializers.CharField(source="parent.number", read_only=True, default=None)
    derived = serializers.SerializerMethodField()
    estimated_total = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    approved_total = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    closure = serializers.SerializerMethodField()
    reception_progress = serializers.SerializerMethodField()

    class Meta(RequestListSerializer.Meta):
        fields = RequestListSerializer.Meta.fields + [
            "allowed_actions", "approvals_history", "timeline", "versions", "current_stock", "purchasing",
            "rejection_reason", "rejection_reason_label", "parent", "parent_number", "derived", "estimated_total",
            "approved_total", "closure", "reception_progress"]

    def get_allowed_actions(self, obj):
        return workflow.allowed_actions(self.context["request"].user, obj)

    def get_approvals_history(self, obj):
        return [{"round": a.round, "level": a.level, "user": _user_name(a.user), "user_id": a.user_id,
                 "kind": a.kind, "kind_label": a.get_kind_display(), "mode": a.mode, "is_active": a.is_active,
                 "decision": a.decision, "decision_label": a.get_decision_display() if a.decision else "Pendiente",
                 "decided_at": a.decided_at, "notes": a.notes, "rule": a.rule.name if a.rule_id else None}
                for a in obj.approvals.select_related("user", "rule").all()]

    def get_timeline(self, obj):
        labels = dict(S.choices)
        return [{"action": e.action, "from": e.from_status, "to": e.to_status,
                 "to_label": labels.get(e.to_status, ""), "from_label": labels.get(e.from_status, ""),
                 "user": _user_name(e.user) if e.user_id else "Sistema", "detail": e.detail, "at": e.created_at}
                for e in obj.events.select_related("user").all()]

    def get_versions(self, obj):
        return [{"version": v.version, "created_at": v.created_at, "created_by": v.created_by.username,
                 "data": v.data} for v in obj.versions.select_related("created_by").all()]

    def get_current_stock(self, obj):
        ids = [i.product_id for i in obj.items.all() if i.product_id]
        total = workflow._stock_by_product(ids)
        section = workflow._stock_by_product(ids, obj.section_id)
        return {str(pid): {"total": total.get(pid, 0), "section": section.get(pid, 0)} for pid in ids}

    def get_purchasing(self, obj):
        rows = []
        for a in PurchaseOrderAllocation.objects.filter(request_item__request=obj).select_related(
                "order_item__order__supplier", "order_item__order__issued_by", "order_item__order__sent_by",
                "request_item"):
            o = a.order_item.order
            rows.append({"item": a.request_item_id, "order": o.id, "order_number": o.number,
                         "order_status": o.status, "order_status_label": o.get_status_display(),
                         "supplier": str(o.supplier), "quantity": a.quantity, "received": a.received_quantity,
                         "cancelled": a.cancelled_quantity,
                         "issued_by": _user_name(o.issued_by) if o.issued_by_id else None, "issued_at": o.issued_at,
                         "sent_by": _user_name(o.sent_by) if o.sent_by_id else None, "sent_at": o.sent_at,
                         "unit_price": a.order_item.unit_price, "currency": o.currency,
                         "expected_date": o.expected_date})
        return rows

    def get_closure(self, obj):
        """Cómo terminó la solicitud: finalizada automáticamente, cierre administrativo o finalización manual."""
        if obj.status not in (S.COMPLETED, S.ADMIN_CLOSED):
            return None
        kind = "admin" if obj.status == S.ADMIN_CLOSED else "auto" if obj.completed_automatically else "manual"
        return {"kind": kind, "label": {"auto": "Recepción completa · finalizada automáticamente por el sistema",
                                        "admin": "Cerrada administrativamente con productos no recibidos",
                                        "manual": "Finalizada manualmente"}[kind],
                "at": obj.closed_at, "by": _user_name(obj.closed_by) if obj.closed_by_id else (
                    "Sistema" if kind == "auto" else None),
                "notes": obj.closure_notes, "unreceived": obj.unreceived}

    def get_reception_progress(self, obj):
        if obj.status not in PurchaseRequest.PURCHASABLE + (S.RECEIVED, S.COMPLETED, S.ADMIN_CLOSED):
            return []
        return workflow.reception_progress(obj)

    def get_derived(self, obj):
        return [{"id": d.id, "number": d.number, "status": d.status} for d in obj.derived.all()]


class ItemInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True), required=False,
                                                 allow_null=True)
    new_product_name = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    catalog_number = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    brand_name = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True,
                                          min_value=Decimal(0))
    suggested_supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False,
                                                            allow_null=True)
    notes = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class RequestInput(serializers.Serializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    cost_center = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    priority = serializers.ChoiceField(choices=Priority.choices, required=False, default=Priority.NORMAL)
    required_date = serializers.DateField(required=False, allow_null=True)
    justification = serializers.CharField(required=False, allow_blank=True, default="")
    currency = serializers.ChoiceField(choices=["CLP", "USD", "EUR"], required=False, default="CLP")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = ItemInput(many=True, allow_empty=False)
    submit = serializers.BooleanField(required=False, default=False)


class DecisionItemInput(serializers.Serializer):
    id = serializers.IntegerField()
    approved_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal(0))
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


# --------------------------------------------------------------------------- solicitudes


class PurchaseRequestViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, mixins.DestroyModelMixin,
                             viewsets.ReadOnlyModelViewSet):
    """Solicitudes de compra. `?scope=mine|approvals|purchasing` filtra por bandeja.
    Las acciones son POST y exigen sesión (cookie + CSRF) o un token con el permiso correspondiente;
    nunca se aprueba ni se rechaza con un GET ni con un enlace."""

    perm_map = {
        "list": None, "retrieve": None, "create": "purchasing.request", "update": None, "partial_update": None,
        "destroy": "purchasing.delete_draft", "submit": "purchasing.submit", "review": "purchasing.approve",
        "approve": "purchasing.approve", "reject": "purchasing.reject", "request_changes": "purchasing.request_changes",
        "cancel": "purchasing.cancel", "reassign": "purchasing.configure_flows", "duplicate": "purchasing.request",
        "start_management": "purchasing.manage_approved", "complete": "purchasing.manage_approved",
        "link_product": "purchasing.manage_approved",
        "counters": None, "meta": None, "audit_log": "purchasing.history", "product_info": "purchasing.request",
        "approver_candidates": "purchasing.configure_flows", "simulate": "purchasing.configure_flows",
    }
    search_fields = ["number", "items__product__name", "items__new_product_name", "justification"]
    ordering_fields = ["created_at", "submitted_at", "priority", "number", "total_estimated"]

    def get_serializer_class(self):
        return RequestDetailSerializer if self.action not in ("list",) else RequestListSerializer

    def get_queryset(self):
        user = self.request.user
        qs = workflow.visible_requests(user, PurchaseRequest.objects.select_related(
            "section", "requested_by", "resolved_by", "rejection_reason", "parent").prefetch_related(
            "items__product__unit", "items__suggested_supplier", "items__decided_by", "approvals__user"))
        p = self.request.query_params
        scope = p.get("scope")
        if scope == "mine":
            qs = qs.filter(requested_by=user)
        elif scope == "approvals":
            pending = workflow.pending_for_user(user).values("pk")
            if p.get("history") == "1":
                qs = qs.filter(approvals__user=user).exclude(pk__in=pending)
            else:
                qs = qs.filter(pk__in=pending)
        elif scope == "purchasing":
            if not user.has_code("purchasing.manage_approved"):
                return PurchaseRequest.objects.none()
            qs = qs.filter(status__in=PurchaseRequest.PURCHASABLE + (S.RECEIVED, S.COMPLETED, S.ADMIN_CLOSED))
        if p.get("status"):
            qs = qs.filter(status__in=p["status"].split(","))
        if p.get("section"):
            qs = qs.filter(section_id=p["section"])
        if p.get("requested_by"):
            qs = qs.filter(requested_by_id=p["requested_by"])
        if p.get("priority"):
            qs = qs.filter(priority__in=p["priority"].split(","))
        if p.get("supplier"):
            qs = qs.filter(items__suggested_supplier_id=p["supplier"])
        if p.get("date_from"):
            qs = qs.filter(created_at__date__gte=p["date_from"])
        if p.get("date_to"):
            qs = qs.filter(created_at__date__lte=p["date_to"])
        qs = with_totals(qs.distinct())
        if p.get("min_amount"):
            qs = qs.filter(total_estimated__gte=Decimal(p["min_amount"]))
        if p.get("max_amount"):
            qs = qs.filter(total_estimated__lte=Decimal(p["max_amount"]))
        return qs.order_by("-created_at")

    def _one(self, pk, status=200):
        obj = self.get_queryset().get(pk=pk)
        return Response(RequestDetailSerializer(obj, context=self.get_serializer_context()).data, status=status)

    def _payload(self, partial=False):
        ser = RequestInput(data=self.request.data, partial=partial)
        ser.is_valid(raise_exception=True)
        return dict(ser.validated_data)

    def create(self, request, *args, **kwargs):
        data = self._payload()
        submit = data.pop("submit", False)
        req = workflow.create_request(user=request.user, request=request, **data)
        if submit:
            try:
                workflow.submit_request(req=req, user=request.user, request=request)
            except BusinessError as exc:
                return Response({"code": exc.code, "detail": exc.message, "id": req.pk, "number": req.number},
                                status=exc.http_status)
        return self._one(req.pk, 201)

    def update(self, request, *args, **kwargs):
        req = self.get_object()
        data = self._payload(partial=kwargs.get("partial", False))
        data.pop("submit", None)
        workflow.update_request(req=req, user=request.user, request=request, **data)
        return self._one(req.pk)

    def destroy(self, request, *args, **kwargs):
        workflow.delete_draft(req=self.get_object(), user=request.user, request=request)
        return Response(status=204)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        workflow.submit_request(req=self.get_object(), user=request.user, request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        workflow.mark_in_review(req=self.get_object(), user=request.user, request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        items = request.data.get("items") or []
        ser = DecisionItemInput(data=items, many=True)
        ser.is_valid(raise_exception=True)
        workflow.approve(req=self.get_object(), user=request.user, notes=str(request.data.get("notes") or ""),
                         items=ser.validated_data or None, request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        reason = OptionItem.objects.filter(pk=request.data.get("reason") or 0).select_related("option_list").first()
        workflow.reject(req=self.get_object(), user=request.user, reason=reason,
                        notes=str(request.data.get("notes") or ""), request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"], url_path="request-changes")
    def request_changes(self, request, pk=None):
        workflow.request_changes(req=self.get_object(), user=request.user, notes=str(request.data.get("notes") or ""),
                                 request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        workflow.cancel(req=self.get_object(), user=request.user, notes=str(request.data.get("notes") or ""),
                        request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def reassign(self, request, pk=None):
        src = get_object_or_404(User, pk=request.data.get("from_user") or 0)
        dst = get_object_or_404(User, pk=request.data.get("to_user") or 0)
        workflow.reassign(req=self.get_object(), user=request.user, from_user=src, to_user=dst,
                          notes=str(request.data.get("notes") or ""), request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def duplicate(self, request, pk=None):
        new = workflow.duplicate_rejected(req=self.get_object(), user=request.user, request=request)
        return self._one(new.pk, 201)

    @action(detail=True, methods=["post"], url_path="start-management")
    def start_management(self, request, pk=None):
        workflow.start_management(req=self.get_object(), user=request.user, request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        workflow.complete(req=self.get_object(), user=request.user, notes=str(request.data.get("notes") or ""),
                          request=request)
        return self._one(pk)

    @action(detail=True, methods=["post"], url_path="link-product")
    def link_product(self, request, pk=None):
        product = get_object_or_404(Product, pk=request.data.get("product") or 0)
        workflow.link_product(req=self.get_object(), user=request.user, item_id=request.data.get("item") or 0,
                              product=product, request=request)
        return self._one(pk)

    @action(detail=True, methods=["get"], url_path="audit")
    def audit_log(self, request, pk=None):
        obj = self.get_object()
        rows = AuditLog.objects.filter(Q(entity="purchaserequest", object_id=str(obj.pk)) | Q(
            entity="outgoingemail", detail__contains=obj.number or "-")).order_by("created_at", "id")
        return Response([{"at": a.created_at, "user": a.username, "action": a.action, "changes": a.changes,
                          "detail": a.detail} for a in rows])

    @action(detail=False, methods=["get"])
    def counters(self, request):
        """Contadores del menú: solicitudes que el usuario debe aprobar y, para compras, las aprobadas sin gestionar.
        Independientes de las notificaciones leídas."""
        user = request.user
        out = {"to_approve": workflow.pending_for_user(user).count(), "purchasing": 0, "corrections": 0}
        if user.has_code("purchasing.manage_approved"):
            ids = user.section_ids()
            qs = PurchaseRequest.objects.filter(status__in=PurchaseRequest.APPROVED_STATES)
            out["purchasing"] = (qs if ids is None else qs.filter(section_id__in=ids)).count()
        out["corrections"] = PurchaseRequest.objects.filter(requested_by=user, status=S.CHANGES_REQUESTED).count()
        return Response(out)

    @action(detail=False, methods=["get"])
    def meta(self, request):
        reasons = OptionItem.objects.filter(option_list__code="motivos_rechazo_compra", is_active=True)
        cfg = workflow.get_settings()
        return Response({
            "statuses": [{"value": v, "label": label, "color": workflow.STATUS_COLORS[v]} for v, label in S.choices],
            "priorities": [{"value": v, "label": label} for v, label in Priority.choices],
            "rejection_reasons": [{"id": r.id, "label": r.label, "requires_notes": bool(r.behavior.get("requires_notes"))}
                                  for r in reasons],
            "allow_partial_approval": cfg["allow_partial_approval"], "dashboard": cfg["dashboard"],
        })

    @action(detail=False, methods=["get"], url_path="product-info")
    def product_info(self, request):
        """Stock total y de la sección, mínimo, marca, referencia, precio y proveedor preferente de un producto."""
        product = get_object_or_404(Product.objects.select_related("brand", "unit"), pk=request.query_params.get("product"))
        section = request.query_params.get("section")
        total = workflow._stock_by_product([product.pk]).get(product.pk, 0)
        sec = workflow._stock_by_product([product.pk], int(section)).get(product.pk, 0) if section else None
        supplier = product.get_preferred_supplier()
        prices = request.user.has_code("products.view_prices") or request.user.has_code("purchasing.request")
        return Response({"product": product.pk, "stock": total, "section_stock": sec, "min_stock": product.min_stock,
                         "unit": product.unit.name, "catalog_number": product.catalog_number,
                         "brand": str(product.brand) if product.brand_id else "",
                         "internal_code": product.internal_code,
                         "reference_price": product.reference_price if prices else None,
                         "currency": product.currency, "supplier": supplier.pk if supplier else None,
                         "supplier_name": str(supplier) if supplier else None})

    @action(detail=True, methods=["get"], url_path="approver-candidates")
    def approver_candidates(self, request, pk=None):
        req = self.get_object()
        users = workflow._eligible(list(User.objects.filter(is_active=True)), req,
                                   workflow.get_settings()["allow_self_approval"])
        return Response([{"id": u.pk, "name": _user_name(u), "username": u.username} for u in users])

    @action(detail=True, methods=["get"])
    def simulate(self, request, pk=None):
        """Qué aprobadores resultarían hoy para esta solicitud (útil al configurar reglas)."""
        req = self.get_object()
        return Response([{"level": lv["level"], "mode": lv["mode"], "rule": lv["rule"].name if lv["rule"] else
                          "Predeterminada (responsables de la sección)",
                          "principals": [_user_name(u) for u in lv["principals"]],
                          "substitutes": [_user_name(u) for u in lv["substitutes"]]}
                         for lv in workflow.resolve_levels(req)])


class PurchasableItemsView(APIView):
    """Ítems autorizados con cantidad pendiente de ordenar (para generar órdenes de compra)."""

    perm_map = {"GET": "purchasing.manage"}

    def get(self, request):
        user = request.user
        qs = workflow.visible_requests(user, PurchaseRequest.objects.filter(
            status__in=PurchaseRequest.PURCHASABLE)).select_related("section")
        if request.query_params.get("request"):
            qs = qs.filter(pk=request.query_params["request"])
        items = PurchaseRequestItem.objects.filter(request__in=qs).select_related(
            "request__section", "product__unit", "suggested_supplier")
        alloc = workflow.allocated_by_item([i.pk for i in items])
        out = []
        for i in items:
            pending = i.authorized_quantity - alloc.get(i.pk, (Decimal(0), 0))[0]
            if pending <= 0:
                continue
            out.append({"id": i.pk, "request": i.request_id, "request_number": i.request.number,
                        "section": i.request.section.name, "priority": i.request.priority,
                        "product": i.product_id, "name": i.display_name,
                        "product_code": i.product.internal_code if i.product_id else None,
                        "in_catalog": bool(i.product_id), "authorized": i.authorized_quantity,
                        "pending": pending, "unit_price": i.unit_price, "currency": i.request.currency,
                        "supplier": i.suggested_supplier_id,
                        "supplier_name": str(i.suggested_supplier) if i.suggested_supplier_id else None})
        return Response(out)


# --------------------------------------------------------------------------- flujos de aprobación


class RuleSerializer(serializers.ModelSerializer):
    approver_users = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), many=True, required=False)
    substitute_users = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), many=True, required=False)
    escalation_users = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), many=True, required=False)
    approver_roles = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), many=True, required=False)
    requester_roles = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), many=True, required=False)
    sections = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all(), many=True, required=False)
    categories = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all(), many=True, required=False)
    summary = serializers.SerializerMethodField()

    class Meta:
        model = ApprovalRule
        fields = ["id", "name", "is_active", "position", "level", "mode", "sections", "cost_centers", "categories",
                  "priorities", "min_amount", "max_amount", "amount_currency", "requester_roles", "approver_users",
                  "approver_roles", "substitute_users", "escalation_users", "allow_self_approval", "summary",
                  "updated_at"]

    def validate_priorities(self, value):
        valid = {v for v, _ in Priority.choices}
        if any(v not in valid for v in value or []):
            raise serializers.ValidationError("Prioridad no válida.")
        return value

    def validate(self, attrs):
        lo, hi = attrs.get("min_amount"), attrs.get("max_amount")
        if lo is not None and hi is not None and lo > hi:
            raise serializers.ValidationError({"max_amount": "Debe ser mayor o igual que el importe desde."})
        users = attrs.get("approver_users", None)
        roles = attrs.get("approver_roles", None)
        if self.instance is None and not users and not roles:
            raise serializers.ValidationError({"approver_users": "Indique al menos un aprobador o un rol aprobador."})
        return attrs

    def get_summary(self, obj):
        crit = []
        if obj.sections.exists():
            crit.append("Secciones: " + ", ".join(s.name for s in obj.sections.all()))
        if obj.cost_centers:
            crit.append("Centros de costo: " + ", ".join(obj.cost_centers))
        if obj.categories.exists():
            crit.append("Categorías: " + ", ".join(c.name for c in obj.categories.all()))
        if obj.priorities:
            labels = dict(Priority.choices)
            crit.append("Prioridad: " + ", ".join(labels.get(p, p) for p in obj.priorities))
        if obj.min_amount is not None or obj.max_amount is not None:
            crit.append(f"Importe {obj.amount_currency}: {obj.min_amount or 0} – {obj.max_amount or '∞'}")
        if obj.requester_roles.exists():
            crit.append("Solicitante con rol: " + ", ".join(r.name for r in obj.requester_roles.all()))
        approvers = [_user_name(u) for u in obj.approver_users.all()] + [f"rol {r.name}" for r in obj.approver_roles.all()]
        return {"criteria": crit or ["Todas las solicitudes"], "approvers": approvers,
                "substitutes": [_user_name(u) for u in obj.substitute_users.all()],
                "escalation": [_user_name(u) for u in obj.escalation_users.all()]}


class ApprovalRuleViewSet(viewsets.ModelViewSet):
    serializer_class = RuleSerializer
    perm_map = {"list": "purchasing.configure_flows", "retrieve": "purchasing.configure_flows",
                "create": "purchasing.configure_flows", "update": "purchasing.configure_flows",
                "partial_update": "purchasing.configure_flows", "destroy": "purchasing.configure_flows"}
    queryset = ApprovalRule.objects.prefetch_related("sections", "categories", "approver_users", "approver_roles",
                                                     "substitute_users", "escalation_users", "requester_roles")

    def _snap(self, obj):
        data = RuleSerializer(obj).data
        data.pop("summary", None)
        data.pop("updated_at", None)
        return {k: str(v) if isinstance(v, Decimal) else v for k, v in data.items()}

    def perform_create(self, serializer):
        obj = serializer.save()
        audit("approval_rule_created", request=self.request, obj=obj, entity="approvalrule",
              changes={k: [None, v] for k, v in self._snap(obj).items()})

    def perform_update(self, serializer):
        before = self._snap(serializer.instance)
        obj = serializer.save()
        after = self._snap(obj)
        audit("approval_rule_updated", request=self.request, obj=obj, entity="approvalrule",
              changes={k: [before.get(k), v] for k, v in after.items() if before.get(k) != v})

    def perform_destroy(self, instance):
        # Las solicitudes conservan su historial: la asignación guarda el aprobador aunque la regla se borre.
        audit("approval_rule_deleted", request=self.request, obj=instance, entity="approvalrule",
              changes={k: [v, None] for k, v in self._snap(instance).items()})
        instance.delete()


class FlowPeopleView(APIView):
    """Usuarios, roles, secciones y categorías activos para configurar flujos y plantillas, sin exigir el
    permiso general de administración de usuarios."""

    perm_map = {"GET": None}

    def get(self, request):
        if not (request.user.has_code("purchasing.configure_flows") or request.user.has_code("notifications.configure")):
            return Response({"detail": "No tiene permisos para realizar esta acción."}, status=403)
        return Response({
            "users": [{"id": u.pk, "name": _user_name(u), "username": u.username, "email": bool(u.email),
                       "approver": u.has_code("purchasing.approve")}
                      for u in User.objects.filter(is_active=True).order_by("first_name", "username")],
            "roles": [{"id": r.pk, "name": r.name} for r in Role.objects.filter(is_active=True)],
            "sections": [{"id": s.pk, "name": s.name, "cost_center": s.cost_center}
                         for s in Section.objects.filter(is_active=True)],
            "categories": [{"id": c.pk, "name": str(c)} for c in Category.objects.all()],
        })


class PurchasingSettingsView(APIView):
    perm_map = {"GET": "purchasing.configure_flows", "PUT": "purchasing.configure_flows"}

    def get(self, request):
        return Response(workflow.get_settings())

    def put(self, request):
        before = workflow.get_settings()
        data = {**before}
        for key in ("allow_partial_approval", "allow_self_approval"):
            if key in request.data:
                data[key] = bool(request.data[key])
        if "direct_order_authorization" in request.data:
            if request.data["direct_order_authorization"] not in ("always", "above_amount", "never"):
                raise BusinessError("Opción de autorización de órdenes directas no válida.")
            data["direct_order_authorization"] = request.data["direct_order_authorization"]
        if "direct_order_amount" in request.data:
            v = request.data["direct_order_amount"]
            data["direct_order_amount"] = None if v in (None, "") else str(Decimal(str(v)))
        if "price_tolerance_pct" in request.data:
            v = Decimal(str(request.data["price_tolerance_pct"] or 0))
            if not (0 <= v <= 100):
                raise BusinessError("La tolerancia de precio debe estar entre 0 y 100 %.")
            data["price_tolerance_pct"] = float(v)
        if "fallback" in request.data:
            if request.data["fallback"] not in ("section", "none"):
                raise BusinessError("Opción de respaldo no válida.")
            data["fallback"] = request.data["fallback"]
        if "reminders" in request.data:
            r = {**before["reminders"], **(request.data["reminders"] or {})}
            steps = []
            for s in r.get("steps") or []:
                hours = float(s.get("hours") or 0)
                if hours <= 0 or s.get("action") not in ("remind", "escalate"):
                    raise BusinessError("Cada recordatorio necesita horas mayores que cero y una acción válida.")
                steps.append({"hours": hours, "action": s["action"]})
            if len(steps) > 6:
                raise BusinessError("Configure como máximo 6 recordatorios.")
            r["steps"] = sorted(steps, key=lambda s: s["hours"])
            ws, we = int(r.get("work_start", 8)), int(r.get("work_end", 18))
            if not (0 <= ws < we <= 24):
                raise BusinessError("El horario hábil no es válido.")
            r["work_start"], r["work_end"] = ws, we
            r["workdays"] = sorted({int(d) for d in r.get("workdays") or [] if 0 <= int(d) <= 6})
            r["max_per_day"] = max(1, int(r.get("max_per_day") or 1))
            r["enabled"], r["business_hours"] = bool(r.get("enabled")), bool(r.get("business_hours"))
            data["reminders"] = r
        if "dashboard" in request.data:
            dash = {**before["dashboard"], **(request.data["dashboard"] or {})}
            dash["overdue_hours"] = max(1, int(dash.get("overdue_hours") or 48))
            dash["widgets"] = [w for w in dash.get("widgets") or [] if w in workflow.SETTINGS_DEFAULTS["dashboard"]["widgets"]]
            data["dashboard"] = dash
        SystemSetting.put("purchasing", data, request.user)
        audit("purchasing_settings_update", request=request, entity="systemsetting",
              changes={k: [before.get(k), v] for k, v in data.items() if before.get(k) != v})
        return Response(workflow.get_settings())


# --------------------------------------------------------------------------- plantillas de notificación


class TemplateSerializer(serializers.ModelSerializer):
    roles = serializers.PrimaryKeyRelatedField(queryset=Role.objects.all(), many=True, required=False)
    users = serializers.PrimaryKeyRelatedField(queryset=User.objects.all(), many=True, required=False)
    event_label = serializers.SerializerMethodField()

    class Meta:
        model = NotificationTemplate
        fields = ["id", "event", "event_label", "name", "is_active", "send_internal", "send_email", "recipient_types",
                  "roles", "users", "cc", "bcc", "subject", "body", "include_items", "severity", "updated_at"]
        read_only_fields = ["event"]

    def get_event_label(self, obj):
        return EVENTS.get(obj.event, obj.event)

    def validate_recipient_types(self, value):
        if any(v not in RECIPIENT_TYPES for v in value or []):
            raise serializers.ValidationError("Tipo de destinatario no válido.")
        return value

    def validate_cc(self, value):
        try:
            return ", ".join(mailer.parse_recipients(value))
        except mailer.MailError as exc:
            raise serializers.ValidationError(str(exc))

    validate_bcc = validate_cc


class NotificationTemplateViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.UpdateModelMixin,
                                  viewsets.GenericViewSet):
    serializer_class = TemplateSerializer
    queryset = NotificationTemplate.objects.prefetch_related("roles", "users")
    perm_map = {"list": "notifications.configure", "retrieve": "notifications.configure",
                "update": "notifications.configure", "partial_update": "notifications.configure",
                "preview": "notifications.configure", "test": "notifications.configure",
                "catalog": "notifications.configure", "branding": "notifications.configure",
                "restore": "notifications.configure"}

    def perform_update(self, serializer):
        fields = ["is_active", "send_internal", "send_email", "recipient_types", "cc", "bcc", "subject", "body",
                  "include_items", "severity"]
        inst = serializer.instance
        before = {f: getattr(inst, f) for f in fields}
        before["roles"] = sorted(inst.roles.values_list("pk", flat=True))
        before["users"] = sorted(inst.users.values_list("pk", flat=True))
        obj = serializer.save(updated_by=self.request.user)
        after = {f: getattr(obj, f) for f in fields}
        after["roles"] = sorted(obj.roles.values_list("pk", flat=True))
        after["users"] = sorted(obj.users.values_list("pk", flat=True))
        audit("notification_template_updated", request=self.request, obj=obj, entity="notificationtemplate",
              changes={k: [before[k], v] for k, v in after.items() if before[k] != v})

    def _draft(self, tpl):
        data = self.request.data
        draft = NotificationTemplate(event=tpl.event, name=tpl.name,
                                     subject=data.get("subject", tpl.subject), body=data.get("body", tpl.body),
                                     include_items=data.get("include_items", tpl.include_items))
        req = None
        if data.get("request"):
            req = workflow.visible_requests(self.request.user).filter(pk=data["request"]).first()
        return draft, req

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        draft, req = self._draft(self.get_object())
        subject, text, html = notify.preview(draft, req)
        return Response({"subject": subject, "text": text, "html": html})

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        """Envía la plantilla (con los cambios aún no guardados) al correo indicado o al del usuario."""
        draft, req = self._draft(self.get_object())
        to = request.data.get("to") or request.user.email
        if not to:
            raise BusinessError("Indique un destinatario (su usuario no tiene correo).")
        subject, text, html = notify.preview(draft, req)
        try:
            entry = mailer.send(kind="template_test", to=to, subject=f"[Prueba] {subject}", body=text, html=html,
                                user=request.user)
        except mailer.MailError as exc:
            raise BusinessError(str(exc))
        audit("notification_template_test", request=request, entity="notificationtemplate",
              detail=f"{draft.name} → {entry.to}")
        return Response({"ok": True, "to": entry.to})

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        """Restablece el asunto y el contenido originales del evento."""
        from apps.core.notification_templates import DEFAULT_TEMPLATES
        tpl = self.get_object()
        default = next((t for t in DEFAULT_TEMPLATES if t[0] == tpl.event), None)
        if default is None:
            raise BusinessError("Este evento no tiene una plantilla original.")
        before = {"subject": tpl.subject, "body": tpl.body, "recipient_types": tpl.recipient_types}
        tpl.recipient_types, tpl.severity, tpl.subject, tpl.body = default[1], default[2], default[3], default[4]
        tpl.updated_by = request.user
        tpl.save()
        audit("notification_template_restored", request=request, obj=tpl, entity="notificationtemplate",
              changes={k: [v, getattr(tpl, k)] for k, v in before.items() if v != getattr(tpl, k)})
        return Response(self.get_serializer(tpl).data)

    @action(detail=False, methods=["get"])
    def catalog(self, request):
        return Response({"events": EVENTS, "recipient_types": RECIPIENT_TYPES, "variables": VARIABLES})

    @action(detail=False, methods=["get", "put"])
    def branding(self, request):
        if request.method == "PUT":
            before = SystemSetting.get("notification_branding") or {}
            logo = str(request.data.get("logo") or "").strip()
            if logo and not logo.startswith("https://") and not logo.startswith("http://"):
                raise BusinessError("El logo debe ser una dirección web (https://…) accesible desde el correo.")
            value = {"logo": logo, "signature": str(request.data.get("signature") or "")[:1000]}
            SystemSetting.put("notification_branding", value, request.user)
            audit("notification_branding_update", request=request, entity="systemsetting",
                  changes={k: [before.get(k), v] for k, v in value.items() if before.get(k) != v})
        return Response({"logo": "", "signature": "", **(SystemSetting.get("notification_branding") or {})})


class OutgoingEmailSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = OutgoingEmail
        fields = ["id", "kind", "to", "cc", "subject", "status", "status_label", "attempts", "next_attempt_at",
                  "last_error", "entity", "object_id", "created_at", "sent_at"]


class OutgoingEmailViewSet(viewsets.ReadOnlyModelViewSet):
    """Cola de correo (estado de cada envío, reintentos y errores). Sin el contenido ni credenciales."""

    serializer_class = OutgoingEmailSerializer
    perm_map = {"list": "notifications.configure", "retrieve": "notifications.configure",
                "retry": "notifications.configure"}
    filterset_fields = ["status", "kind"]

    def get_queryset(self):
        return OutgoingEmail.objects.all()

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        from apps.core.mail_queue import retry
        email = retry(self.get_object())
        audit("email_retry", request=request, obj=email, entity="outgoingemail", detail=email.subject)
        return Response(self.get_serializer(email).data)


# --------------------------------------------------------------------------- dashboard y estadísticas


class ApproverDashboardView(APIView):
    perm_map = {"GET": None}

    def get(self, request):
        user = request.user
        if not user.has_code("purchasing.approve"):
            return Response({"enabled": False})
        cfg = workflow.get_settings()["dashboard"]
        pending = with_totals(workflow.pending_for_user(user).select_related("section", "requested_by"))
        now = timezone.now()
        overdue_h = cfg["overdue_hours"]
        rows = []
        for r in pending.order_by("submitted_at"):
            h = workflow.waiting_hours(r, now) or 0
            rows.append({"id": r.id, "number": r.number, "section": r.section.name,
                         "requested_by": _user_name(r.requested_by), "priority": r.priority,
                         "priority_label": r.get_priority_display(), "waiting_hours": h,
                         "overdue": h >= overdue_h, "total": r.total_estimated, "currency": r.currency})
        amounts = {}
        for r in rows:
            amounts[r["currency"]] = amounts.get(r["currency"], Decimal(0)) + (r["total"] or 0)
        month = timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        decided = PurchaseRequestApproval.objects.filter(user=user, decided_at__gte=month)
        return Response({
            "enabled": True, "widgets": cfg["widgets"], "overdue_hours": overdue_h,
            "pending": len(rows), "urgent": sum(1 for r in rows if r["priority"] == "urgent"),
            "overdue": sum(1 for r in rows if r["overdue"]),
            "amount_by_currency": [{"currency": c, "amount": a} for c, a in sorted(amounts.items())],
            "approved_month": decided.filter(decision__in=("approved", "partial")).count(),
            "rejected_month": decided.filter(decision="rejected").count(),
            "items": rows[:10],
        })


class PurchaseStatsView(APIView):
    perm_map = {"GET": "purchasing.history"}

    def get(self, request):
        return Response(stats.overview(request.user, stats.params(request.query_params)))


def date_param(value):
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise BusinessError("Fecha no válida.")

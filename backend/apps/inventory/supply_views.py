from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Role, User
from apps.catalog.models import Product
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import SystemSetting
from apps.organization import rules
from . import supply, supply_messages
from .models import SupplyOrder, SupplyPlan, SupplyPolicy
from .planning import planning


def policies(user):
    qs = SupplyPolicy.objects.select_related("product__unit", "section", "source__storage_unit",
                                             "destination__storage_unit", "product__storage_temperature")
    ids = user.section_ids()
    if ids is not None:
        qs = qs.filter(rules.product_authorized_q(ids), section_id__in=ids)
    return qs


class PolicyData(serializers.ModelSerializer):
    class Meta:
        model = SupplyPolicy
        fields = ["id", "product", "section", "source", "destination", "minimum", "target", "automatic", "enabled"]

    def validate(self, data):
        obj = self.instance
        if obj and any(getattr(obj, k) != data[k] for k in ("product", "section", "source", "destination")):
            raise serializers.ValidationError("Conserve la ruta original para mantener la trazabilidad.")
        if data["minimum"] <= 0 or data["target"] < data["minimum"]:
            raise serializers.ValidationError("Mínimo positivo y objetivo igual o superior al mínimo.")
        if data.get("enabled", True):
            supply.check_route(SupplyPolicy(**data))
        elif obj and obj.orders.filter(state="open").exists():
            raise serializers.ValidationError("Cierre la solicitud pendiente antes de desactivar la regla.")
        if not self.context["request"].user.can_access_section(data["section"].pk):
            raise PermissionDenied()
        return data


class Operation(serializers.Serializer):
    action = serializers.ChoiceField(choices=["prepare", "dispatch", "receive", "return", "cancel", "release", "request"])
    policy_id = serializers.IntegerField(min_value=1)
    order_id = serializers.IntegerField(required=False, min_value=1)
    balance_id = serializers.IntegerField(required=False, min_value=1)
    parcel_id = serializers.IntegerField(required=False, min_value=1)
    key = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False)
    notes = serializers.CharField(required=False, max_length=500, allow_blank=True)
    code = serializers.CharField(required=False, max_length=512, allow_blank=True)


def summary(p):
    return {**PolicyData(p).data, "name": p.product.name, "code": p.product.internal_code,
            "unit": p.product.unit.name, "section_name": p.section.name, "origin": p.source.path,
            "destination_name": p.destination.path, "temperature": str(p.product.storage_temperature or "—"),
            "local": supply.local_quantity(p)}


def order_data(order, user, details=False):
    p = order.policy
    row = summary(p)
    parcels = list(order.parcels.all())
    held = sum(x.remaining for x in parcels if x.state == "held")
    sent = sum(x.remaining for x in parcels if x.state == "sent")
    pending = order.requested - order.received - held - sent
    row.update(order_id=order.pk, number=str(order), requested=order.requested, received=order.received,
               held=held, sent=sent, pending=pending, created=order.created_at, closed=order.closed_at,
               state=order.state, manual=order.manual)
    if order.state == "open" and user.has_code("supply.dispatch"):
        lots = [{"id": b.pk, "lot": b.lot.lot_number, "code": b.lot.internal_code, "expiry": b.lot.effective_expiry,
                 "location": b.location.path, "free": free} for b, free in supply.options(p)]
        row.update(central=sum(x["free"] for x in lots), lots=lots)
    row["parcels"] = [{"id": x.pk, "lot": x.balance.lot.lot_number, "quantity": x.quantity,
                       "remaining": x.remaining, "state": x.state, "source": x.balance.location.path,
                       "expiry": x.balance.lot.effective_expiry, "sent_at": x.sent_at} for x in parcels]
    if details:
        row["events"] = [{"action": e.action, "user": e.user.username if e.user else "Sistema",
                          "at": e.created_at, "notes": e.notes, "qty": e.quantity,
                          "lot": e.parcel.balance.lot.lot_number if e.parcel else "",
                          "movement": e.movement_id} for e in order.events.select_related(
                              "user", "parcel__balance__lot").order_by("pk")]
    return row


class SupplyView(APIView):
    perm_map = {"GET": "inventory.view", "POST": "inventory.view", "PUT": "supply.manage"}
    session_only = True

    def get(self, request):
        user = request.user
        scope = policies(user)
        qs = SupplyOrder.objects.filter(policy__in=scope)
        tab = request.query_params.get("tab")
        if tab == "count":
            return Response({"count": qs.filter(state="open").count()})
        if tab == "rules":
            return Response([summary(p) for p in scope.order_by("section__name", "product__name")])
        qs = qs.select_related("policy__product__unit", "policy__product__storage_temperature", "policy__section",
                               "policy__source__storage_unit", "policy__destination").prefetch_related(
                                   "parcels__balance__lot__product", "parcels__balance__location")
        if "id" in request.query_params:
            oid = serializers.IntegerField(min_value=1).run_validation(request.query_params["id"])
            return Response(order_data(get_object_or_404(qs, pk=oid), user, True))
        if tab == "history":
            qs = qs.exclude(state="open").order_by("-closed_at")
        else:
            qs = qs.filter(state="open").order_by("policy__source__code", "policy__section__name", "created_at")
        return Response([order_data(o, user) for o in qs])

    @transaction.atomic
    def put(self, request):
        policy = None
        if request.data.get("id"):
            pk = serializers.IntegerField(min_value=1).run_validation(request.data["id"])
            policy = get_object_or_404(policies(request.user).select_for_update(of=("self",)), pk=pk)
        before = PolicyData(policy).data if policy else {}
        ser = PolicyData(policy, data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        obj = ser.save()
        audit("supply_rule", obj=obj, request=request, changes={"regla": [before, ser.data]})
        supply.reconcile(obj.pk, request.user)
        return Response(summary(obj))

    def post(self, request):
        ser = Operation(data=request.data)
        ser.is_valid(raise_exception=True)
        get_object_or_404(policies(request.user), pk=ser.validated_data["policy_id"])
        order = supply.operate(request.user, **ser.validated_data)
        return Response({"number": str(order), "id": order.pk})


class PlanData(serializers.ModelSerializer):
    class Meta:
        model = SupplyPlan
        fields = ["mode", "margin", "history", "min_days", "min_events", "release_days", "lead_source"]

    def validate(self, data):
        data = {**PlanData(self.instance).data, **data}
        if not (1 <= data["min_days"] <= data["history"] <= 365 and 1 <= data["min_events"]
                and 1 <= data["margin"] <= 365 and data["release_days"] <= 365):
            raise serializers.ValidationError("Revise el historial, los días mínimos, el margen y el plazo de liberación.")
        return data


class PlanningView(APIView):
    perm_map = {"GET": "supply.plan", "PUT": "supply.plan"}
    session_only = True

    def get(self, request):
        ids = request.user.section_ids()
        products = None if ids is None else Product.objects.filter(
            rules.product_authorized_q(ids, "pk")).values_list("pk", flat=True)
        return Response(planning(products))

    @transaction.atomic
    def put(self, request):
        if not request.user.has_code("products.manage"):
            raise PermissionDenied()
        pid = serializers.IntegerField(min_value=1).run_validation(request.data.get("product"))
        qs = Product.objects.select_for_update().filter(is_active=True)
        ids = request.user.section_ids()
        if ids is not None:
            qs = qs.filter(rules.product_authorized_q(ids, "pk"))
        product = get_object_or_404(qs, pk=pid)
        obj, _ = SupplyPlan.objects.get_or_create(product=product)
        before = PlanData(obj).data
        serializer = PlanData(obj, data=request.data)
        serializer.is_valid(raise_exception=True)
        if request.data.get("accept") is True:
            if serializer.validated_data["mode"] != "suggest" or serializer.validated_data != dict(before):
                raise BusinessError("Guarde primero la configuración para revisar la nueva sugerencia.")
            row = planning([pid])[0]
            if not row["ready"] or row["yellow"] != request.data.get("yellow") or row["critical"] != request.data.get("critical"):
                raise BusinessError("La estimación cambió. Actualice y revise la sugerencia.")
            serializer.save(accepted_min=row["yellow"], accepted_critical=row["critical"])
        else:
            serializer.save(accepted_min=None, accepted_critical=None)
        audit("supply_plan", obj=product, request=request, changes={"plan": [before, serializer.data]},
              detail=f"Umbral aceptado: {obj.accepted_min or '—'}")
        return Response(planning([pid])[0])


class PreferencesView(APIView):
    perm_map = {"GET": "settings.manage", "PUT": "settings.manage"}
    session_only = True

    def get(self, request):
        return Response({"config": supply_messages.preferences(),
                         "labels": {k: v[0] for k, v in supply_messages.EVENTS.items()},
                         "users": list(User.objects.filter(is_active=True).values("id", "username")),
                         "roles": list(Role.objects.filter(is_active=True).values("id", "name"))})

    @transaction.atomic
    def put(self, request):
        data = supply_messages.Preferences(data=request.data)
        data.is_valid(raise_exception=True)
        old = supply_messages.preferences()
        SystemSetting.put(supply_messages.KEY, data.validated_data, request.user)
        audit("supply_settings", entity="supply", request=request, changes={"avisos": [old, data.validated_data]})
        return Response(data.data)

import datetime

from django.db.models import Count, DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product
from apps.core.audit import audit
from apps.core.models import SystemSetting
from apps.core.views import NoDeleteModelViewSet, crud_perms

from . import services
from .models import ConsumptionSession, Location, Lot, Receipt, StockBalance, StockMovement
from .serializers import (ConsumeInputSerializer, ConsumptionSessionSerializer, LocationSerializer, LotSerializer,
                          ReceiptInputSerializer, ReceiptSerializer, StockBalanceSerializer,
                          StockMovementSerializer)

DEC = DecimalField(max_digits=18, decimal_places=3)


def scoped(qs, user, field="section_id"):
    ids = user.section_ids()
    return qs if ids is None else qs.filter(**{f"{field}__in": ids})


class LocationViewSet(NoDeleteModelViewSet):
    queryset = Location.objects.select_related("section", "parent")
    serializer_class = LocationSerializer
    perm_map = crud_perms(None, "locations.manage")
    filterset_fields = ["section", "type", "is_active", "parent"]
    search_fields = ["code", "name"]

    def get_queryset(self):
        return scoped(super().get_queryset(), self.request.user)


class LotViewSet(mixins.RetrieveModelMixin, mixins.UpdateModelMixin, mixins.ListModelMixin,
                 viewsets.GenericViewSet):
    serializer_class = LotSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "partial_update": "lots.manage",
                "set_status": "lots.release", "trace": "movements.view"}
    http_method_names = ["get", "patch", "post", "head", "options"]
    filterset_fields = ["product", "quality_status", "supplier"]
    search_fields = ["lot_number", "internal_code", "product__name", "product__internal_code"]
    ordering_fields = ["expiry_date", "received_at", "lot_number"]

    def get_queryset(self):
        user = self.request.user
        ids = user.section_ids()
        scope = Q() if ids is None else Q(section_id__in=ids)
        totals = (StockBalance.objects.filter(scope, lot=OuterRef("pk")).values("lot")
                  .annotate(t=Sum("quantity")).values("t"))
        qs = Lot.objects.select_related("product", "supplier").annotate(
            total=Coalesce(Subquery(totals, output_field=DEC), Value(0), output_field=DEC))
        if ids is not None:
            qs = qs.filter(pk__in=StockBalance.objects.filter(scope).values("lot_id"))
        p = self.request.query_params
        today = timezone.localdate()
        if p.get("in_stock") == "1":
            qs = qs.filter(total__gt=0)
        if p.get("expired") == "1":
            qs = qs.filter(expiry_date__lt=today)
        if p.get("expiring_days"):
            qs = qs.filter(expiry_date__gte=today,
                           expiry_date__lte=today + datetime.timedelta(days=int(p["expiring_days"])))
        return qs

    def perform_update(self, serializer):
        fields = list(serializer.validated_data.keys())
        before = {f: str(getattr(serializer.instance, f)) for f in fields}
        lot = serializer.save()
        changes = {f: [before[f], str(getattr(lot, f))] for f in fields if before[f] != str(getattr(lot, f))}
        if changes:
            audit("expiry_change" if "expiry_date" in changes else "update", request=self.request, obj=lot,
                  changes=changes)

    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        lot = self.get_object()
        status = request.data.get("status")
        if status not in Lot.Quality.values:
            return Response({"detail": "Estado no válido."}, status=400)
        services.set_quality_status(lot=lot, status=status, user=request.user,
                                    notes=str(request.data.get("notes", "")), request=request)
        return Response(self.get_serializer(self.get_queryset().get(pk=lot.pk)).data)

    @action(detail=True, methods=["get"])
    def trace(self, request, pk=None):
        """Trazabilidad completa del lote: existencias actuales y todos sus movimientos."""
        lot = self.get_object()
        balances = scoped(lot.balances.select_related("product__unit", "lot__product", "location", "section"),
                          request.user)
        movements = scoped(lot.movements.select_related("product", "lot", "section", "location", "user",
                                                        "reversed_by"), request.user)
        ctx = self.get_serializer_context()
        return Response({
            "lot": self.get_serializer(lot).data,
            "balances": StockBalanceSerializer(balances, many=True, context=ctx).data,
            "movements": StockMovementSerializer(movements, many=True, context=ctx).data,
        })


class StockBalanceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockBalanceSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view"}
    filterset_fields = {"section": ["exact"], "location": ["exact"], "product": ["exact"], "lot": ["exact"],
                        "product__category": ["exact"], "lot__quality_status": ["exact"], "lot__supplier": ["exact"]}
    search_fields = ["product__name", "product__internal_code", "product__catalog_number", "lot__lot_number",
                     "lot__internal_code", "location__code"]
    ordering_fields = ["product__name", "lot__expiry_date", "quantity", "location__code"]
    ordering = ["product__name", "lot__expiry_date"]

    def get_queryset(self):
        qs = scoped(StockBalance.objects.select_related(
            "product__unit", "lot__product", "location__parent__parent", "section"), self.request.user)
        p = self.request.query_params
        today = timezone.localdate()
        if p.get("include_empty") != "1":
            qs = qs.filter(quantity__gt=0)
        if p.get("state") == "expired":
            qs = qs.filter(lot__expiry_date__lt=today)
        elif p.get("state") == "expiring":
            from .alerts import AlertDays

            qs = AlertDays().filter_expiring(qs, today)
        elif p.get("state") == "blocked":
            qs = qs.exclude(lot__quality_status=Lot.Quality.APPROVED)
        return qs


class StockMovementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockMovementSerializer
    perm_map = {"list": "movements.view", "retrieve": "movements.view", "reverse": "movements.reverse"}
    filterset_fields = {"type": ["exact"], "section": ["exact"], "location": ["exact"], "product": ["exact"],
                        "lot": ["exact"], "user": ["exact"], "reason": ["exact"], "session": ["exact"],
                        "created_at": ["gte", "lte", "date__gte", "date__lte"]}
    search_fields = ["product__name", "product__internal_code", "lot__lot_number", "notes", "justification"]

    def get_queryset(self):
        return scoped(StockMovement.objects.select_related(
            "product", "lot", "section", "location", "user", "reversed_by", "equipment"), self.request.user)

    @action(detail=True, methods=["post"])
    def reverse(self, request, pk=None):
        movement = self.get_object()
        rev = services.reverse_movement(movement=movement, user=request.user,
                                        justification=str(request.data.get("justification", "")))
        audit("movement_reversed", request=request, obj=movement, detail=rev.justification)
        return Response(self.get_serializer(rev).data, status=201)


class ReceiptViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ReceiptSerializer
    perm_map = {"list": "receipts.view", "retrieve": "receipts.view", "create": "receipts.create",
                "annul": "receipts.annul"}
    filterset_fields = {"section": ["exact"], "supplier": ["exact"], "received_at": ["gte", "lte"],
                        "purchase_order": ["exact"]}
    search_fields = ["number", "document_number", "purchase_order_number", "items__lot__lot_number"]

    def get_queryset(self):
        return scoped(Receipt.objects.select_related("section", "supplier", "received_by").prefetch_related(
            "items__product", "items__lot", "items__location"), self.request.user).distinct()

    def create(self, request, *args, **kwargs):
        ser = ReceiptInputSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        items = data.pop("items")
        receipt, warnings = services.register_receipt(user=request.user, items=items, **data)
        audit("receipt_created", request=request, obj=receipt, entity="receipt",
              detail=f"{receipt.number}: {len(items)} ítem(s)")
        out = ReceiptSerializer(self.get_queryset().get(pk=receipt.pk), context=self.get_serializer_context()).data
        out["warnings"] = warnings
        return Response(out, status=201)

    @action(detail=True, methods=["post"])
    def annul(self, request, pk=None):
        """Anula la recepción completa (1.5.0): revierte su stock y recalcula la orden y la solicitud."""
        receipt = services.annul_receipt(receipt=self.get_object(), user=request.user,
                                         justification=str(request.data.get("justification", "")), request=request)
        return Response(ReceiptSerializer(self.get_queryset().get(pk=receipt.pk),
                                          context=self.get_serializer_context()).data)


class ScanView(APIView):
    """Resuelve un código leído (interno, del fabricante o GS1) a sus existencias candidatas."""

    perm_map = {"POST": "consumption.create"}

    def post(self, request):
        result = services.resolve_scan(str(request.data.get("code", "")), request.user)
        product, lot = result["product"], result["lot"]
        ctx = {"request": request}
        return Response({
            "product": {"id": product.id, "name": product.name, "internal_code": product.internal_code,
                        "unit": product.unit.name},
            "lot": {"id": lot.id, "lot_number": lot.lot_number} if lot else None,
            "unambiguous": len(result["candidates"]) == 1,
            "candidates": StockBalanceSerializer(result["candidates"], many=True, context=ctx).data,
            "gs1": result["gs1"],
        })


class ConsumeView(APIView):
    perm_map = {"POST": "consumption.create"}

    def post(self, request):
        ser = ConsumeInputSerializer(data=request.data, context={"request": request})
        ser.is_valid(raise_exception=True)
        d = dict(ser.validated_data)
        key = d.pop("idempotency_key") or request.headers.get("Idempotency-Key") or None
        session = services.get_or_open_session(request.user) if d.pop("use_session") else None
        movement = services.consume(user=request.user, idempotency_key=key, session=session, **d)
        return Response(StockMovementSerializer(movement, context={"request": request}).data, status=201)


class ConsumptionSessionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ConsumptionSessionSerializer
    perm_map = {"list": "consumption.create", "retrieve": "consumption.create", "current": "consumption.create",
                "close": "consumption.create"}

    def get_queryset(self):
        qs = ConsumptionSession.objects.select_related("user")
        user = self.request.user
        return qs if user.has_code("movements.view") else qs.filter(user=user)

    @action(detail=False, methods=["get"])
    def current(self, request):
        session = ConsumptionSession.objects.filter(user=request.user, closed_at__isnull=True).first()
        if session is None:
            return Response({"session": None, "movements": []})
        movements = session.movements.select_related("product", "lot", "section", "location", "user", "reversed_by")
        return Response({"session": self.get_serializer(session).data,
                         "movements": StockMovementSerializer(movements, many=True, context={"request": request}).data})

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        """Limpia el listado de la sesión; los movimientos registrados se conservan."""
        session = self.get_object()
        if session.user_id != request.user.id:
            return Response({"detail": "Solo puede cerrar sus propias sesiones."}, status=403)
        if session.closed_at is None:
            session.closed_at = timezone.now()
            session.save(update_fields=["closed_at"])
        return Response(self.get_serializer(session).data)


class DashboardView(APIView):
    perm_map = {"GET": "dashboard.view"}

    def get(self, request):
        user = request.user
        today = timezone.localdate()
        alert_days = int(SystemSetting.get("expiry_alert_days"))
        balances = scoped(StockBalance.objects.filter(quantity__gt=0), user)
        movements = scoped(StockMovement.objects.all(), user)
        section = request.query_params.get("section")
        if section:
            balances, movements = balances.filter(section_id=section), movements.filter(section_id=section)
        category = request.query_params.get("category")
        if category:
            balances = balances.filter(product__category_id=category)
            movements = movements.filter(product__category_id=category)

        stock = {r["product_id"]: r["t"] for r in balances.values("product_id").annotate(t=Sum("quantity"))}
        products = Product.objects.filter(is_active=True)
        if category:
            products = products.filter(category_id=category)
        ids = user.section_ids()
        if ids is not None:
            products = products.filter(Q(sections__isnull=True) | Q(sections__in=ids)).distinct()
        prod_rows = list(products.values("id", "name", "internal_code", "min_stock"))
        out_of_stock = [p for p in prod_rows if stock.get(p["id"], 0) <= 0]
        low = [dict(p, stock=stock.get(p["id"], 0)) for p in prod_rows
               if 0 < stock.get(p["id"], 0) < p["min_stock"]]

        expired = balances.filter(lot__expiry_date__lt=today)
        from .alerts import AlertDays

        expiring = AlertDays().filter_expiring(balances, today)
        month_start = today.replace(day=1)
        month = movements.filter(created_at__date__gte=month_start)
        ins = month.filter(quantity__gt=0).aggregate(t=Sum("quantity"))["t"] or 0
        outs = month.filter(quantity__lt=0).aggregate(t=Sum("quantity"))["t"] or 0

        data = {
            "active_products": len(prod_rows),
            "total_units": balances.aggregate(t=Sum("quantity"))["t"] or 0,
            "out_of_stock": len(out_of_stock),
            "below_min": len(low),
            "expiring_lots": expiring.values("lot_id").distinct().count(),
            "expired_lots": expired.values("lot_id").distinct().count(),
            "quarantine_lots": balances.filter(lot__quality_status__in=Lot.UNRELEASED).values("lot_id")
            .distinct().count(),
            "month_in": ins,
            "month_out": -outs,
            "alert_days": alert_days,
            "low_stock": sorted(low, key=lambda p: p["stock"] / p["min_stock"])[:8],
            "expiring": [
                {"lot_id": b.lot_id, "product": b.product.name, "lot_number": b.lot.lot_number,
                 "expiry_date": b.lot.expiry_date, "quantity": b.quantity, "location": b.location.code}
                for b in expiring.select_related("product", "lot", "location").order_by("lot__expiry_date")[:8]],
        }
        if user.has_code("products.view_prices"):
            value = balances.filter(lot__unit_price__isnull=False).values("lot__currency").annotate(
                v=Sum(F("quantity") * F("lot__unit_price"), output_field=DEC))
            data["inventory_value"] = {r["lot__currency"]: r["v"] for r in value}

        # Consumo neto (egresos menos sus reversiones) de los últimos 6 meses.
        first = (month_start - datetime.timedelta(days=155)).replace(day=1)
        net_out = movements.filter(created_at__date__gte=first).filter(
            Q(type=StockMovement.Type.OUT) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.OUT))
        net_in = movements.filter(created_at__date__gte=first).filter(
            Q(type=StockMovement.Type.IN) | Q(type=StockMovement.Type.REVERSAL, reverses__type=StockMovement.Type.IN))
        series = {}
        cursor = first
        while cursor <= month_start:
            series[cursor.strftime("%Y-%m")] = {"month": cursor.strftime("%Y-%m"), "out": 0, "in": 0}
            cursor = (cursor + datetime.timedelta(days=32)).replace(day=1)
        for qs, key, sign in ((net_out, "out", -1), (net_in, "in", 1)):
            for r in qs.annotate(m=TruncMonth("created_at")).values("m").annotate(t=Sum("quantity")):
                k = timezone.localtime(r["m"]).strftime("%Y-%m")
                if k in series:
                    series[k][key] = sign * r["t"]
        data["monthly"] = list(series.values())
        data["by_section"] = [
            {"section": r["section__name"], "out": -r["t"]}
            for r in net_out.values("section__name").annotate(t=Sum("quantity")).order_by("t") if r["t"]]
        data["top_consumed"] = [
            {"product": r["product__name"], "out": -r["t"]}
            for r in net_out.values("product__name").annotate(t=Sum("quantity")).order_by("t")[:5] if r["t"]]
        return Response(data)

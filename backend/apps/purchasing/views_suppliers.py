"""Cotizaciones, comparación de precios y evaluación de proveedores."""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, Rates, Supplier
from apps.core.audit import audit
from apps.core.exceptions import BusinessError

from .models import PurchaseOrder, Quotation, QuotationItem, SupplierEvaluation


class QuotationItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)

    class Meta:
        model = QuotationItem
        fields = ["id", "product", "product_name", "product_code", "unit_price", "min_quantity", "lead_time_days", "notes"]


class QuotationSerializer(serializers.ModelSerializer):
    items = QuotationItemSerializer(many=True)
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    is_valid = serializers.SerializerMethodField()

    class Meta:
        model = Quotation
        fields = ["id", "supplier", "supplier_name", "reference", "quoted_at", "valid_until", "currency", "notes",
                  "items", "is_valid", "created_by_name", "created_at"]

    def get_is_valid(self, obj):
        return obj.valid_until is None or obj.valid_until >= timezone.localdate()

    def validate(self, attrs):
        items = attrs.get("items")
        if items is not None:
            if not items:
                raise serializers.ValidationError({"items": "Agregue al menos un producto."})
            ids = [i["product"].pk for i in items]
            if len(ids) != len(set(ids)):
                raise serializers.ValidationError({"items": "Cada producto puede figurar una sola vez."})
        start, end = attrs.get("quoted_at"), attrs.get("valid_until")
        if start and end and end < start:
            raise serializers.ValidationError({"valid_until": "Debe ser posterior a la fecha de la cotización."})
        return attrs

    @transaction.atomic
    def create(self, validated):
        items = validated.pop("items")
        q = Quotation.objects.create(**validated)
        QuotationItem.objects.bulk_create([QuotationItem(quotation=q, **i) for i in items])
        return q

    @transaction.atomic
    def update(self, instance, validated):
        items = validated.pop("items", None)
        instance = super().update(instance, validated)
        if items is not None:
            instance.items.all().delete()
            QuotationItem.objects.bulk_create([QuotationItem(quotation=instance, **i) for i in items])
        return instance


class QuotationViewSet(viewsets.ModelViewSet):
    """Las cotizaciones contienen precios: se requiere el permiso de ver precios además del de compras."""

    serializer_class = QuotationSerializer
    perm_map = {"list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.manage",
                "update": "purchasing.manage", "partial_update": "purchasing.manage", "destroy": "purchasing.manage",
                "compare": "purchasing.view"}
    filterset_fields = ["supplier", "items__product", "currency"]
    search_fields = ["reference", "supplier__legal_name", "supplier__trade_name", "items__product__name"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not request.user.has_code("products.view_prices"):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("Las cotizaciones requieren el permiso para ver precios.")

    def get_queryset(self):
        return Quotation.objects.select_related("supplier", "created_by").prefetch_related("items__product").distinct()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
        audit("create", request=self.request, obj=serializer.instance, entity="quotation")

    def perform_update(self, serializer):
        serializer.save()
        audit("update", request=self.request, obj=serializer.instance, entity="quotation")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="quotation", detail=str(instance))
        instance.delete()

    @action(detail=False, methods=["get"])
    def compare(self, request):
        """Comparación de precios por producto entre cotizaciones vigentes (`?products=1,2`; `?all=1` incluye
        las vencidas). Los precios se convierten a la moneda principal con el tipo de cambio vigente."""
        try:
            ids = [int(x) for x in request.query_params.get("products", "").split(",") if x]
        except ValueError:
            raise BusinessError("Productos no válidos.")
        if not ids:
            raise BusinessError("Indique al menos un producto.")
        today = timezone.localdate()
        qs = QuotationItem.objects.filter(product_id__in=ids).select_related("quotation__supplier", "product")
        if request.query_params.get("all") != "1":
            qs = qs.filter(Q(quotation__valid_until__isnull=True) | Q(quotation__valid_until__gte=today))
        rates = Rates()
        out = {}
        for item in qs:
            q = item.quotation
            converted = rates.to_main(item.unit_price, q.currency, q.quoted_at)
            out.setdefault(item.product_id, {"product": item.product_id, "product_name": item.product.name, "offers": []})
            out[item.product_id]["offers"].append({
                "quotation": q.id, "reference": q.reference, "supplier": q.supplier_id, "supplier_name": str(q.supplier),
                "quoted_at": q.quoted_at, "valid_until": q.valid_until, "currency": q.currency,
                "unit_price": item.unit_price, "unit_price_main": converted.quantize(Decimal("0.01")) if converted is not None else None,
                "min_quantity": item.min_quantity, "lead_time_days": item.lead_time_days,
                "expired": bool(q.valid_until and q.valid_until < today)})
        for row in out.values():
            row["offers"].sort(key=lambda o: (o["unit_price_main"] is None, o["unit_price_main"] or 0))
            prices = [o["unit_price_main"] for o in row["offers"] if o["unit_price_main"] is not None]
            row["best"] = row["offers"][0] if prices else None
            row["saving_vs_worst"] = (max(prices) - min(prices)) if len(prices) > 1 else None
        return Response({"main_currency": rates.main, "products": list(out.values()),
                         "missing_rates": sorted({o["currency"] for r in out.values() for o in r["offers"]
                                                  if o["unit_price_main"] is None})})


def supplier_metrics(supplier, start, end):
    """Indicadores objetivos de un proveedor en el período (a partir de órdenes, recepciones y lotes)."""
    from apps.inventory.models import Lot, Receipt

    orders = PurchaseOrder.objects.filter(supplier=supplier, created_at__date__range=(start, end))
    closed = orders.filter(status=PurchaseOrder.Status.RECEIVED, closed_at__isnull=False)
    with_date = [o for o in closed if o.expected_date]
    on_time = [o for o in with_date if timezone.localtime(o.closed_at).date() <= o.expected_date]
    lead = [(timezone.localtime(o.closed_at).date() - timezone.localtime(o.sent_at or o.approved_at or o.created_at).date()).days
            for o in closed]
    lots = Lot.objects.filter(supplier=supplier, received_at__range=(start, end))
    rejected = lots.filter(quality_status__in=[Lot.Quality.REJECTED, Lot.Quality.WITHDRAWN]).count()
    receipts = Receipt.objects.filter(supplier=supplier, received_at__range=(start, end))
    issues = receipts.filter(Q(packaging_ok=False) | ~Q(discrepancies="")).count()
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    return {
        "orders": orders.count(), "orders_received": closed.count(),
        "on_time_pct": pct(len(on_time), len(with_date)),
        "avg_lead_days": round(sum(lead) / len(lead), 1) if lead else None,
        "lots": lots.count(), "lots_rejected": rejected, "lots_rejected_pct": pct(rejected, lots.count()),
        "receipts": receipts.count(), "receipts_with_issues": issues, "receipts_with_issues_pct": pct(issues, receipts.count()),
    }


class SupplierEvaluationSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True)
    evaluator_name = serializers.CharField(source="evaluator.username", read_only=True)
    average = serializers.FloatField(read_only=True)

    class Meta:
        model = SupplierEvaluation
        fields = ["id", "supplier", "supplier_name", "period_start", "period_end", "delivery_score", "quality_score",
                  "documentation_score", "service_score", "average", "metrics", "comments", "evaluator_name",
                  "created_at"]
        read_only_fields = ["metrics"]

    def validate(self, attrs):
        for f in ("delivery_score", "quality_score", "documentation_score", "service_score"):
            if f in attrs and not 1 <= attrs[f] <= 5:
                raise serializers.ValidationError({f: "Puntaje de 1 a 5."})
        if attrs.get("period_start") and attrs.get("period_end") and attrs["period_start"] > attrs["period_end"]:
            raise serializers.ValidationError({"period_end": "El período no es válido."})
        return attrs


class SupplierEvaluationViewSet(viewsets.ModelViewSet):
    serializer_class = SupplierEvaluationSerializer
    http_method_names = ["get", "post", "head", "options"]  # las evaluaciones no se modifican
    perm_map = {"list": "suppliers.view", "retrieve": "suppliers.view", "create": "suppliers.manage"}
    filterset_fields = ["supplier"]

    def get_queryset(self):
        return SupplierEvaluation.objects.select_related("supplier", "evaluator")

    def perform_create(self, serializer):
        d = serializer.validated_data
        serializer.save(evaluator=self.request.user,
                        metrics=supplier_metrics(d["supplier"], d["period_start"], d["period_end"]))
        audit("create", request=self.request, obj=serializer.instance, entity="supplierevaluation",
              detail=f"Promedio {serializer.instance.average}")


class SupplierPerformanceView(APIView):
    perm_map = {"GET": "suppliers.view"}

    def get(self, request, pk):
        supplier = Supplier.objects.filter(pk=pk).first()
        if supplier is None:
            return Response({"detail": "Proveedor no encontrado."}, status=404)
        today = timezone.localdate()
        try:
            start = datetime.date.fromisoformat(request.query_params.get("date_from") or str(today - datetime.timedelta(days=365)))
            end = datetime.date.fromisoformat(request.query_params.get("date_to") or str(today))
        except ValueError:
            raise BusinessError("Fechas no válidas.")
        last = SupplierEvaluation.objects.filter(supplier=supplier).first()
        return Response({"supplier": supplier.pk, "date_from": start, "date_to": end,
                         "metrics": supplier_metrics(supplier, start, end),
                         "last_evaluation": SupplierEvaluationSerializer(last).data if last else None})

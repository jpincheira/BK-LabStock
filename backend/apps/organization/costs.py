from decimal import Decimal

from django.db import transaction
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.catalog.models import Product
from apps.core.audit import audit
from apps.core.models import Section
from apps.samples.services import check_section
from .models import CostSheet
from .rules import product_authorized_q


class Consumption(serializers.Serializer):
    product = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=10, decimal_places=3, min_value=Decimal("0.001"))
    per_kit = serializers.BooleanField(default=False)


def by_kit(row):
    return row.get("per_kit", row.get("unit") == "determinaciones" or row.get("divisor", 1) > 1)


def summarize(lines, products, previous, refresh):
    """La cantidad se expresa en la unidad de stock o en determinaciones de un kit."""
    rows = []
    total = Decimal(0)
    for item in lines:
        p = products.get(item["product"])
        if p is None or (not p.is_active and (refresh or p.pk not in previous)):
            raise serializers.ValidationError("Producto inactivo o no autorizado para la sección.")
        candidates = previous.get(p.pk, [])
        first = candidates[0] if candidates else None
        kit = item.get("per_kit", by_kit(first) if first else False)
        old = next((row for row in candidates if by_kit(row) == kit), first)
        same_mode = old and by_kit(old) == kit
        if old and not refresh:
            price = Decimal(old["price"])
        else:
            if p.currency != "CLP" or p.reference_price is None or p.reference_price < 0:
                raise serializers.ValidationError(f"{p.name}: configure el precio de referencia en CLP.")
            price = p.reference_price
        divisor = p.tests_per_kit if kit else 1
        unit = "determinaciones" if kit else p.unit.name
        if same_mode and not refresh:
            divisor, unit = old["divisor"], old["unit"]
        if not p.is_active and not same_mode:
            raise serializers.ValidationError(f"{p.name}: producto inactivo.")
        if not divisor:
            raise serializers.ValidationError(f"{p.name}: faltan las determinaciones por kit.")
        subtotal = (price * item["quantity"] / divisor).quantize(Decimal("0.0001"))
        total += subtotal
        rows.append({"product": p.pk, "code": p.internal_code, "name": p.name, "quantity": str(item["quantity"]),
                     "unit": unit, "per_kit": kit, "divisor": divisor,
                     "price": str(price), "subtotal": str(subtotal)})
    if total >= Decimal("1e18"):
        raise serializers.ValidationError("La suma excede el monto permitido.")
    return rows, total


class SheetData(serializers.ModelSerializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    section_name = serializers.CharField(source="section.name", read_only=True)
    outputs = serializers.IntegerField(min_value=1, max_value=1000000)
    sale_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    inputs = Consumption(many=True, write_only=True, allow_empty=False, max_length=150)
    refresh_prices = serializers.BooleanField(write_only=True, default=False)
    unit_cost = serializers.SerializerMethodField()
    margin = serializers.SerializerMethodField()

    class Meta:
        model = CostSheet
        fields = ["id", "name", "section", "section_name", "outputs", "sale_price", "inputs", "lines", "total",
                  "refresh_prices", "created_at", "unit_cost", "margin"]
        read_only_fields = ["lines", "total"]

    def get_unit_cost(self, obj):
        return round(obj.total / obj.outputs, 2)

    def get_margin(self, obj):
        return round(obj.sale_price - obj.total / obj.outputs, 2) if obj.sale_price is not None else None

    def validate(self, attrs):
        user = self.context["request"].user
        sid = (attrs.get("section") or self.instance.section).pk
        check_section(user, sid)
        previous = {}
        if self.instance:
            for row in self.instance.lines:
                previous.setdefault(row["product"], []).append(row)
        self.refresh_prices = attrs.pop("refresh_prices", False)
        lines = attrs.pop("inputs", None)
        if lines is None:
            lines = [{"product": row["product"], "quantity": Decimal(row["quantity"]), "per_kit": by_kit(row)}
                     for row in self.instance.lines]
        if any("product" not in line or "quantity" not in line for line in lines):
            raise serializers.ValidationError({"inputs": "Cada insumo requiere producto y cantidad."})
        products = Product.objects.filter(
            product_authorized_q([sid], "pk"), pk__in=[line["product"] for line in lines]
        ).select_related("unit")
        if self.instance and sid != self.instance.section_id:
            products = products.filter(is_active=True)
        attrs["lines"], attrs["total"] = summarize(lines, {p.pk: p for p in products}, previous, self.refresh_prices)
        return attrs


class SheetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = SheetData
    session_only = True
    search_fields = ["name"]
    filterset_fields = ["section"]
    perm_map = {"list": "products.view_prices", "retrieve": "products.view_prices", "create": "costs.create",
                "partial_update": "costs.edit", "preview": "costs.edit"}

    def check_permissions(self, request):
        super().check_permissions(request)
        if not request.user.has_code("products.view_prices"):
            raise PermissionDenied()

    def get_queryset(self):
        qs = CostSheet.objects.select_related("section")
        if self.action == "partial_update":
            qs = qs.select_for_update()
        ids = self.request.user.section_ids()
        return qs if ids is None else qs.filter(section_id__in=ids)

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save(user=self.request.user)
        audit("cost_sheet_created", request=self.request, obj=obj, detail=obj.name,
              changes={"section": [obj.section_id, obj.section_id]})

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        sheet = self.get_object()
        serializer = self.get_serializer(sheet, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for key, value in serializer.validated_data.items():
            setattr(sheet, key, value)
        return Response(serializer.data)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        sheet = self.get_object()
        before = self.get_serializer(sheet).data
        serializer = self.get_serializer(sheet, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        after = serializer.data
        fields = ("name", "section", "outputs", "sale_price", "lines", "total")
        audit("cost_sheet_updated", request=request, obj=sheet,
              changes={key: [before[key], after[key]] for key in fields},
              detail="Precios de catálogo" if serializer.refresh_prices else sheet.name)
        return Response(after)

from decimal import Decimal

from django.db import transaction
from rest_framework import mixins, serializers, viewsets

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


def summarize(lines, products):
    """La cantidad se expresa en la unidad de stock o en determinaciones de un kit."""
    rows = []
    total = Decimal(0)
    for item in lines:
        p = products.get(item["product"])
        if p is None:
            raise serializers.ValidationError("Producto inactivo o no autorizado para la sección.")
        if p.currency != "CLP" or p.reference_price is None or p.reference_price < 0:
            raise serializers.ValidationError(f"{p.name}: configure el precio de referencia en CLP.")
        divisor = p.tests_per_kit if item["per_kit"] else 1
        if not divisor:
            raise serializers.ValidationError(f"{p.name}: faltan las determinaciones por kit.")
        subtotal = (p.reference_price * item["quantity"] / divisor).quantize(Decimal("0.0001"))
        total += subtotal
        rows.append({"product": p.pk, "code": p.internal_code, "name": p.name, "quantity": str(item["quantity"]),
                     "unit": "determinaciones" if item["per_kit"] else p.unit.name, "divisor": divisor,
                     "price": str(p.reference_price), "subtotal": str(subtotal)})
    if total >= Decimal("1e18"):
        raise serializers.ValidationError("La suma excede el monto permitido.")
    return rows, total


class SheetData(serializers.ModelSerializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    section_name = serializers.CharField(source="section.name", read_only=True)
    outputs = serializers.IntegerField(min_value=1, max_value=1000000)
    sale_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True, min_value=0)
    inputs = Consumption(many=True, write_only=True, allow_empty=False, max_length=150)
    unit_cost = serializers.SerializerMethodField()
    margin = serializers.SerializerMethodField()

    class Meta:
        model = CostSheet
        fields = ["id", "name", "section", "section_name", "outputs", "sale_price", "inputs", "lines", "total",
                  "created_at", "unit_cost", "margin"]
        read_only_fields = ["lines", "total"]

    def get_unit_cost(self, obj):
        return round(obj.total / obj.outputs, 2)

    def get_margin(self, obj):
        return round(obj.sale_price - obj.total / obj.outputs, 2) if obj.sale_price is not None else None

    def validate(self, attrs):
        user = self.context["request"].user
        sid = attrs["section"].pk
        check_section(user, sid)
        lines = attrs.pop("inputs")
        products = Product.objects.filter(product_authorized_q([sid], "pk"), is_active=True,
                                          pk__in=[l["product"] for l in lines]).select_related("unit")
        attrs["lines"], attrs["total"] = summarize(lines, {p.pk: p for p in products})
        return attrs


class SheetViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    serializer_class = SheetData
    session_only = True
    perm_map = {"list": "products.view_prices", "retrieve": "products.view_prices", "create": "products.view_prices"}
    search_fields = ["name"]
    filterset_fields = ["section"]

    def get_queryset(self):
        qs = CostSheet.objects.select_related("section")
        ids = self.request.user.section_ids()
        return qs if ids is None else qs.filter(section_id__in=ids)

    @transaction.atomic
    def perform_create(self, serializer):
        obj = serializer.save(user=self.request.user)
        audit("cost_sheet_created", request=self.request, obj=obj, detail=obj.name)

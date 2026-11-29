from rest_framework import serializers

from .models import Category, Product, ProductUnit, Supplier, UnitOfMeasure
from apps.custom.fields import CustomFieldsMixin

PRICE_FIELDS = ("reference_price",)


class CategorySerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="__str__", read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "parent", "full_name", "expiry_alert_days", "is_active"]


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        fields = ["id", "code", "name", "is_active"]


class SupplierSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "supplier"
    class Meta:
        model = Supplier
        fields = "__all__"


class ProductUnitSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="unit.name", read_only=True)

    class Meta:
        model = ProductUnit
        fields = ["unit", "unit_name", "factor"]

    def validate_factor(self, value):
        if value <= 0:
            raise serializers.ValidationError("El factor debe ser mayor que cero.")
        return value


class ProductSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "product"
    category_name = serializers.CharField(source="category.__str__", read_only=True, default=None)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    stock_total = serializers.DecimalField(max_digits=16, decimal_places=3, read_only=True, default=None)
    suppliers = serializers.PrimaryKeyRelatedField(many=True, queryset=Supplier.objects.all(), required=False)
    conversions = ProductUnitSerializer(many=True, required=False)

    class Meta:
        model = Product
        exclude = ["created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request and not request.user.has_code("products.view_prices"):
            for f in PRICE_FIELDS:
                data.pop(f, None)
        return data

    def validate_internal_barcode(self, value):
        return value or None

    def validate(self, attrs):
        request = self.context.get("request")
        if request and not request.user.has_code("products.view_prices"):
            for f in PRICE_FIELDS:
                attrs.pop(f, None)
        return super().validate(attrs)

    def validate_conversions(self, value):
        units = [c["unit"].pk for c in value]
        if len(units) != len(set(units)):
            raise serializers.ValidationError("Cada unidad alternativa puede definirse una sola vez.")
        return value

    def _save_related(self, product, suppliers, conversions):
        if suppliers is not None:
            product.suppliers.set(suppliers)
        if conversions is not None:
            product.conversions.exclude(unit__in=[c["unit"] for c in conversions]).delete()
            for c in conversions:
                if c["unit"].pk == product.unit_id:
                    raise serializers.ValidationError({"conversions": "La unidad base no puede ser una unidad alternativa."})
                ProductUnit.objects.update_or_create(product=product, unit=c["unit"], defaults={"factor": c["factor"]})

    def create(self, validated):
        suppliers, conversions = validated.pop("suppliers", None), validated.pop("conversions", None)
        product = super().create(validated)
        self._save_related(product, suppliers, conversions)
        return product

    def update(self, instance, validated):
        suppliers, conversions = validated.pop("suppliers", None), validated.pop("conversions", None)
        product = super().update(instance, validated)
        self._save_related(product, suppliers, conversions)
        return product

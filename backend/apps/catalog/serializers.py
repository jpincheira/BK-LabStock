from rest_framework import serializers

from .models import Category, Product, Supplier, UnitOfMeasure

PRICE_FIELDS = ("reference_price",)


class CategorySerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="__str__", read_only=True)

    class Meta:
        model = Category
        fields = ["id", "name", "parent", "full_name", "is_active"]


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        fields = ["id", "code", "name", "is_active"]


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.__str__", read_only=True, default=None)
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    stock_total = serializers.DecimalField(max_digits=16, decimal_places=3, read_only=True, default=None)
    suppliers = serializers.PrimaryKeyRelatedField(many=True, queryset=Supplier.objects.all(), required=False)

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
        return attrs

    def _save_suppliers(self, product, suppliers):
        if suppliers is not None:
            product.suppliers.set(suppliers)

    def create(self, validated):
        suppliers = validated.pop("suppliers", None)
        product = super().create(validated)
        self._save_suppliers(product, suppliers)
        return product

    def update(self, instance, validated):
        suppliers = validated.pop("suppliers", None)
        product = super().update(instance, validated)
        self._save_suppliers(product, suppliers)
        return product

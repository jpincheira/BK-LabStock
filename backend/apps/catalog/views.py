from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from rest_framework import serializers, viewsets

from apps.core.audit import AuditedViewSetMixin, audit
from apps.core.views import NoDeleteModelViewSet, crud_perms

from .models import Category, ExchangeRate, Product, Supplier, UnitOfMeasure
from .serializers import CategorySerializer, ProductSerializer, SupplierSerializer, UnitSerializer


class CategoryViewSet(NoDeleteModelViewSet):
    queryset = Category.objects.select_related("parent")
    serializer_class = CategorySerializer
    perm_map = crud_perms(None, "catalogs.manage")
    filterset_fields = ["is_active", "parent"]
    search_fields = ["name"]


class UnitViewSet(NoDeleteModelViewSet):
    queryset = UnitOfMeasure.objects.all()
    serializer_class = UnitSerializer
    perm_map = crud_perms(None, "catalogs.manage")
    filterset_fields = ["is_active"]


class SupplierViewSet(NoDeleteModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    perm_map = crud_perms("suppliers.view", "suppliers.manage")
    filterset_fields = ["is_active"]
    search_fields = ["legal_name", "trade_name", "tax_id"]


class ProductViewSet(NoDeleteModelViewSet):
    serializer_class = ProductSerializer
    perm_map = crud_perms("products.view", "products.manage")
    filterset_fields = ["is_active", "category", "criticality", "regulatory_class", "sections", "suppliers"]
    search_fields = ["name", "trade_name", "internal_code", "catalog_number", "manufacturer_barcode",
                     "internal_barcode", "manufacturer", "brand"]
    ordering_fields = ["name", "internal_code", "min_stock", "stock_total"]

    def get_queryset(self):
        from apps.inventory.models import StockBalance

        ids = self.request.user.section_ids()
        scope = Q() if ids is None else Q(section_id__in=ids)
        dec = DecimalField(max_digits=16, decimal_places=3)
        totals = (StockBalance.objects.filter(scope, product=OuterRef("pk")).values("product")
                  .annotate(t=Sum("quantity")).values("t"))
        qs = Product.objects.select_related("category__parent", "unit").prefetch_related("sections", "suppliers", "conversions__unit")
        qs = qs.annotate(stock_total=Coalesce(Subquery(totals, output_field=dec), Value(0), output_field=dec))
        if ids is not None:
            # Productos autorizados para alguna de sus secciones, o sin restricción de sección.
            restricted = Product.sections.through.objects.values("product_id")
            allowed = Product.sections.through.objects.filter(section_id__in=ids).values("product_id")
            qs = qs.filter(~Q(pk__in=restricted) | Q(pk__in=allowed))
        return qs


class ExchangeRateSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True, default=None)

    class Meta:
        model = ExchangeRate
        fields = ["id", "currency", "rate", "valid_from", "notes", "created_by_name", "created_at"]

    def validate(self, attrs):
        from apps.core.models import SystemSetting

        if attrs.get("currency") == (SystemSetting.get("main_currency") or "CLP"):
            raise serializers.ValidationError({"currency": "La moneda principal no requiere tipo de cambio."})
        if attrs.get("rate") is not None and attrs["rate"] <= 0:
            raise serializers.ValidationError({"rate": "Debe ser mayor que cero."})
        return attrs


class ExchangeRateViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """Tipos de cambio a la moneda principal (para valorizar inventario y comparar cotizaciones)."""

    serializer_class = ExchangeRateSerializer
    queryset = ExchangeRate.objects.select_related("created_by")
    perm_map = {"list": "products.view_prices", "retrieve": "products.view_prices", "create": "settings.manage",
                "update": "settings.manage", "partial_update": "settings.manage", "destroy": "settings.manage"}
    filterset_fields = ["currency"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
        audit("create", request=self.request, obj=serializer.instance, entity="exchangerate")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="exchangerate", detail=str(instance))
        instance.delete()

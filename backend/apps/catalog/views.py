from django.db.models import DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce

from apps.core.views import NoDeleteModelViewSet, crud_perms

from .models import Category, Product, Supplier, UnitOfMeasure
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

import datetime

import django_filters
from django.db.models import Count, DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.audit import AuditedViewSetMixin, audit
from apps.core.dependencies import DependencyAwareMixin
from apps.core.exceptions import BusinessError
from apps.core.views import NoDeleteModelViewSet, crud_perms

from .models import (Brand, CatalogMigrationRecord, Category, ExchangeRate, Product, Supplier, SupplierBrand,
                     SupplierContact,
                     UnitOfMeasure)
from .serializers import (BrandSerializer, CatalogMigrationRecordSerializer, CategorySerializer, ProductSerializer,
                          SupplierSerializer, UnitSerializer)


class NumberInFilter(django_filters.BaseInFilter, django_filters.NumberFilter):
    """Acepta uno o varios identificadores separados por coma (filtros de selección múltiple)."""


def _ids(value):
    return [v for v in value if v is not None]


class CategoryViewSet(DependencyAwareMixin, NoDeleteModelViewSet):
    queryset = Category.objects.select_related("parent")
    serializer_class = CategorySerializer
    perm_map = {**crud_perms(None, "catalogs.manage"), "destroy": "catalogs.manage", "usage": None,
                "reorder": "catalogs.manage"}
    filterset_fields = ["is_active", "parent"]
    search_fields = ["name", "parent__name"]
    entity_label = "La categoría"


class UnitViewSet(DependencyAwareMixin, NoDeleteModelViewSet):
    queryset = UnitOfMeasure.objects.all()
    serializer_class = UnitSerializer
    perm_map = {**crud_perms(None, "catalogs.manage"), "destroy": "catalogs.manage", "usage": None,
                "reorder": "catalogs.manage"}
    filterset_fields = ["is_active"]
    search_fields = ["name", "code"]
    entity_label = "La unidad"


class BrandFilter(django_filters.FilterSet):
    suppliers = NumberInFilter(field_name="suppliers", distinct=True)

    class Meta:
        model = Brand
        fields = ["is_active", "suppliers"]


class BrandViewSet(DependencyAwareMixin, NoDeleteModelViewSet):
    """Abastecimiento → Marcas. Se eliminan solo las que no tienen registros asociados."""

    serializer_class = BrandSerializer
    perm_map = {**crud_perms(None, "suppliers.manage"), "destroy": "suppliers.manage", "usage": None}
    filterset_class = BrandFilter
    search_fields = ["name", "country", "suppliers__legal_name", "suppliers__trade_name"]
    ordering_fields = ["name", "product_count"]
    entity_label = "La marca"

    def get_queryset(self):
        return Brand.objects.prefetch_related("suppliers").annotate(product_count=Count("products", distinct=True)).order_by("name")


class SupplierFilter(django_filters.FilterSet):
    brands = NumberInFilter(field_name="brands", distinct=True)

    class Meta:
        model = Supplier
        fields = ["is_active", "brands"]


class SupplierViewSet(NoDeleteModelViewSet):
    serializer_class = SupplierSerializer
    perm_map = {**crud_perms("suppliers.view", "suppliers.manage"), "add_brand": "suppliers.manage"}
    filterset_class = SupplierFilter
    search_fields = ["legal_name", "trade_name", "tax_id", "brands__name"]

    def get_queryset(self):
        return Supplier.objects.prefetch_related("brands").annotate(product_count=Count("products", distinct=True)).order_by("legal_name")

    @action(detail=True, methods=["post"], url_path="add-brand")
    def add_brand(self, request, pk=None):
        """Asocia una marca al proveedor (p. ej. desde el formulario del reactivo). Idempotente."""
        supplier = self.get_object()
        brand = Brand.objects.filter(pk=request.data.get("brand")).first()
        if brand is None:
            raise BusinessError("Indique una marca existente.")
        if not brand.is_active or not supplier.is_active:
            raise BusinessError("La marca y el proveedor deben estar activos para asociarlos.")
        _, created = SupplierBrand.objects.get_or_create(supplier=supplier, brand=brand)
        if created:
            audit("update", request=request, obj=supplier, changes={"brands": ["", f"+ {brand.name}"]},
                  detail=f"Marca {brand.name} asociada al proveedor.")
        return Response({"ok": True, "created": created})


class SupplierContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierContact
        fields = ["id", "supplier", "name", "role", "email", "phone", "receives_orders", "is_active", "notes"]


class SupplierContactViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """Contactos de proveedores (1.5.0). Se desactivan en lugar de eliminarse si ya se usaron."""

    serializer_class = SupplierContactSerializer
    perm_map = {"list": "suppliers.view", "retrieve": "suppliers.view", "create": "suppliers.manage",
                "update": "suppliers.manage", "partial_update": "suppliers.manage", "destroy": "suppliers.manage"}
    filterset_fields = ["supplier", "is_active"]
    queryset = SupplierContact.objects.select_related("supplier")


class ProductFilter(django_filters.FilterSet):
    """Filtros del catálogo; los de selección múltiple aceptan varios identificadores separados por coma."""

    brand = NumberInFilter(field_name="brand")
    suppliers = NumberInFilter(field_name="suppliers", distinct=True)
    preferred_supplier = NumberInFilter(method="filter_preferred")
    category = NumberInFilter(method="filter_category")
    subcategory = NumberInFilter(field_name="category")
    sections = NumberInFilter(field_name="sections", distinct=True)
    storage_temperature = NumberInFilter(field_name="storage_temperature")
    equipment = NumberInFilter(field_name="equipment", distinct=True)
    methodologies = NumberInFilter(field_name="methodologies", distinct=True)

    class Meta:
        model = Product
        fields = ["is_active", "regulatory_class", "requires_quarantine"]

    def filter_preferred(self, qs, name, value):
        ids = _ids(value)
        return qs.filter(productsupplier__supplier__in=ids, productsupplier__is_preferred=True).distinct() if ids else qs

    def filter_category(self, qs, name, value):
        # Una categoría incluye sus subcategorías.
        ids = _ids(value)
        return qs.filter(Q(category__in=ids) | Q(category__parent__in=ids)) if ids else qs


class ProductViewSet(NoDeleteModelViewSet):
    serializer_class = ProductSerializer
    perm_map = crud_perms("products.view", "products.manage")
    filterset_class = ProductFilter
    search_fields = ["name", "trade_name", "internal_code", "catalog_number", "manufacturer_barcode",
                     "internal_barcode", "brand__name", "suppliers__legal_name", "suppliers__trade_name"]
    ordering_fields = ["name", "internal_code", "min_stock", "stock_total"]

    def get_queryset(self):
        from apps.inventory.models import StockBalance

        from apps.organization import rules as R

        ids = self.request.user.section_ids()
        scope = R.stock_scope_q(self.request.user)
        dec = DecimalField(max_digits=16, decimal_places=3)
        totals = (StockBalance.objects.filter(scope, product=OuterRef("pk")).values("product")
                  .annotate(t=Sum("quantity")).values("t"))
        qs = Product.objects.select_related("category__parent", "unit", "brand", "storage_temperature",
                                            "default_location").prefetch_related(
            "sections", "additional_locations", "productsupplier_set__supplier", "conversions__unit", "equipment", "methodologies")
        qs = qs.annotate(stock_total=Coalesce(Subquery(totals, output_field=dec), Value(0), output_field=dec))
        if ids is not None:
            # Productos autorizados para alguna de sus secciones, o sin restricción de sección.
            restricted = Product.sections.through.objects.values("product_id")
            allowed = Product.sections.through.objects.filter(section_id__in=ids).values("product_id")
            qs = qs.filter(~Q(pk__in=restricted) | Q(pk__in=allowed))
        return qs


class CatalogMigrationRecordViewSet(mixins.ListModelMixin, mixins.UpdateModelMixin, viewsets.GenericViewSet):
    """Registro e informe de la migración del catálogo 1.2.0, con la revisión manual pendiente."""

    queryset = CatalogMigrationRecord.objects.select_related("product", "reviewed_by")
    serializer_class = CatalogMigrationRecordSerializer
    perm_map = {"list": "products.manage", "partial_update": "products.manage", "update": "products.manage",
                "summary": "products.manage", "export": "products.manage"}
    filterset_fields = ["needs_review", "entity", "field", "product"]
    search_fields = ["object_repr", "old_value", "new_value", "review_reason"]

    def get_queryset(self):
        qs = super().get_queryset()
        pending = self.request.query_params.get("pending")
        if pending in ("true", "1"):
            qs = qs.filter(needs_review=True, reviewed_at__isnull=True)
        elif pending in ("false", "0"):
            qs = qs.filter(Q(needs_review=False) | Q(reviewed_at__isnull=False))
        return qs

    def perform_update(self, serializer):
        record = serializer.save(reviewed_at=timezone.now(), reviewed_by=self.request.user)
        audit("migration_review", request=self.request, obj=record, entity="catalogmigrationrecord",
              detail=f"{record.object_repr} · {record.field}: {record.review_notes}")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        qs = CatalogMigrationRecord.objects.all()
        return Response({"total": qs.count(), "needs_review": qs.filter(needs_review=True).count(),
                         "pending": qs.filter(needs_review=True, reviewed_at__isnull=True).count()})

    @action(detail=False, methods=["get"])
    def export(self, request):
        import tempfile

        from .legacy import FIELD_LABELS, write_workbook

        qs = self.filter_queryset(self.get_queryset())
        rows = [["Sí" if r.needs_review else "No", r.object_repr, FIELD_LABELS.get(r.field, r.field), r.old_value,
                 r.new_value, r.action, r.review_reason
                 + (f" · Revisado por {r.reviewed_by.username if r.reviewed_by else '—'} el "
                    f"{timezone.localtime(r.reviewed_at):%d-%m-%Y}: {r.review_notes}" if r.reviewed_at else "")]
                for r in qs]
        all_ = CatalogMigrationRecord.objects.all()
        summary = {"Registros": all_.count(), "Requieren revisión": all_.filter(needs_review=True).count(),
                   "Pendientes de revisión": all_.filter(needs_review=True, reviewed_at__isnull=True).count(),
                   "Generado": f"{timezone.localtime():%d-%m-%Y %H:%M}"}
        with tempfile.NamedTemporaryFile(suffix=".xlsx") as tmp:
            write_workbook(tmp.name, summary, rows, title="Informe de migración del catálogo (versión 1.2.0)")
            data = open(tmp.name, "rb").read()
        resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="migracion_catalogo_{datetime.date.today():%Y%m%d}.xlsx"'
        return resp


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

from django.db import transaction
from rest_framework import serializers

from apps.core.models import OptionItem
from apps.custom.fields import CustomFieldsMixin

from .models import (Brand, CatalogMigrationRecord, Category, Product, ProductSupplier, ProductUnit, Supplier,
                     SupplierBrand, UnitOfMeasure, clean_name, normalize_name)

PRICE_FIELDS = ("reference_price",)


def supplier_name(s):
    return s.trade_name or s.legal_name


class CategorySerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="__str__", read_only=True)
    parent_name = serializers.CharField(source="parent.name", read_only=True, default=None)

    class Meta:
        model = Category
        fields = ["id", "name", "parent", "parent_name", "full_name", "position", "expiry_alert_days", "is_active"]

    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        node = parent
        while node is not None and self.instance is not None:
            if node.pk == self.instance.pk:
                raise serializers.ValidationError({"parent": "Una categoría no puede depender de sí misma."})
            node = node.parent
        return attrs


class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = UnitOfMeasure
        fields = ["id", "code", "name", "position", "is_active"]


def _check_new_active(field, selected, current_ids, noun):
    """Para asignaciones nuevas solo se aceptan registros activos; las existentes se conservan."""
    for obj in selected:
        if not obj.is_active and obj.pk not in current_ids:
            raise serializers.ValidationError({field: f"{noun} «{obj}» está inactiva/o: no puede asignarse de nuevo."})


class BrandSerializer(serializers.ModelSerializer):
    suppliers = serializers.PrimaryKeyRelatedField(many=True, queryset=Supplier.objects.all(), required=False)
    supplier_names = serializers.SerializerMethodField()
    product_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Brand
        fields = ["id", "name", "description", "website", "country", "notes", "is_active", "suppliers",
                  "supplier_names", "product_count", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def get_supplier_names(self, obj):
        return [supplier_name(s) for s in obj.suppliers.all()]

    def validate_name(self, value):
        value = clean_name(value)
        if not value:
            raise serializers.ValidationError("Indique el nombre de la marca.")
        dup = Brand.objects.filter(normalized_name=normalize_name(value))
        if self.instance is not None:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError(f"Ya existe la marca «{dup.first().name}».")
        return value

    def validate_suppliers(self, value):
        current = set(self.instance.suppliers.values_list("pk", flat=True)) if self.instance else set()
        _check_new_active("suppliers", value, current, "El proveedor")
        return value

    def validate(self, attrs):
        if self.instance is not None and "suppliers" in attrs:
            removed = set(self.instance.suppliers.all()) - set(attrs["suppliers"])
            for s in removed:
                used = Product.objects.filter(brand=self.instance, suppliers=s)
                if used.exists():
                    raise serializers.ValidationError({"suppliers": (
                        f"{supplier_name(s)} figura como proveedor de {used.count()} reactivo(s) de esta marca "
                        f"(p. ej. {used.first().name}). Cambie primero esos reactivos.")})
        return attrs

    @transaction.atomic
    def create(self, validated):
        suppliers = validated.pop("suppliers", None)
        brand = Brand.objects.create(**validated)
        if suppliers:
            brand.suppliers.set(suppliers)
        return brand

    @transaction.atomic
    def update(self, instance, validated):
        suppliers = validated.pop("suppliers", None)
        brand = super().update(instance, validated)
        if suppliers is not None:
            brand.suppliers.set(suppliers)
        return brand


class SupplierSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "supplier"
    brands = serializers.PrimaryKeyRelatedField(many=True, queryset=Brand.objects.all(), required=False)
    brand_names = serializers.SerializerMethodField()
    product_count = serializers.IntegerField(read_only=True, default=None)

    class Meta:
        model = Supplier
        fields = "__all__"

    def get_brand_names(self, obj):
        return [b.name for b in obj.brands.all()]

    def validate_brands(self, value):
        current = set(self.instance.brands.values_list("pk", flat=True)) if self.instance else set()
        _check_new_active("brands", value, current, "La marca")
        return value

    def validate(self, attrs):
        if self.instance is not None and "brands" in attrs:
            removed = set(self.instance.brands.all()) - set(attrs["brands"])
            for b in removed:
                used = Product.objects.filter(brand=b, suppliers=self.instance)
                if used.exists():
                    raise serializers.ValidationError({"brands": (
                        f"La marca {b.name} está asignada a {used.count()} reactivo(s) de este proveedor "
                        f"(p. ej. {used.first().name}). Cambie primero esos reactivos.")})
        return super().validate(attrs)

    @transaction.atomic
    def create(self, validated):
        brands = validated.pop("brands", None)
        supplier = super().create(validated)
        if brands:
            supplier.brands.set(brands)
        return supplier

    @transaction.atomic
    def update(self, instance, validated):
        brands = validated.pop("brands", None)
        supplier = super().update(instance, validated)
        if brands is not None:
            supplier.brands.set(brands)
        return supplier


class ProductUnitSerializer(serializers.ModelSerializer):
    unit_name = serializers.CharField(source="unit.name", read_only=True)

    class Meta:
        model = ProductUnit
        fields = ["unit", "unit_name", "factor"]

    def validate_factor(self, value):
        if value <= 0:
            raise serializers.ValidationError("El factor debe ser mayor que cero.")
        return value


class OptionField(serializers.PrimaryKeyRelatedField):
    """Opción de una lista concreta de Categorías y listas."""

    def __init__(self, list_code, **kw):
        self.list_code = list_code
        super().__init__(queryset=OptionItem.objects.select_related("option_list"), **kw)

    def to_internal_value(self, data):
        item = super().to_internal_value(data)
        if item.option_list.code != self.list_code:
            raise serializers.ValidationError(f"«{item.label}» no pertenece a la lista {self.list_code}.")
        return item


def check_brand_suppliers(brand, suppliers):
    """Todos los proveedores del reactivo deben comercializar su marca. Devuelve el mensaje de error o None."""
    if brand is None:
        return None
    sold = set(SupplierBrand.objects.filter(brand=brand, supplier__in=suppliers).values_list("supplier_id", flat=True))
    missing = [s for s in suppliers if s.pk not in sold]
    if missing:
        names = ", ".join(supplier_name(s) for s in missing)
        return (f"{names} no comercializa la marca {brand.name}. Asocie la marca al proveedor "
                "(Abastecimiento → Proveedores) o quite ese proveedor del reactivo.")
    return None


def validate_product_locations(sections, default, extras, user):
    from apps.organization.rules import location_rules

    if default in extras:
        raise serializers.ValidationError({"additional_locations": "La ubicación predeterminada ya está incluida."})
    ids = {s.pk for s in sections}
    for loc in ([default] if default else []) + list(extras):
        rules = location_rules(loc)
        field = "default_location" if loc == default else "additional_locations"
        if user and not rules.usable_by_user(user):
            raise serializers.ValidationError({field: f"Sin acceso a la ubicación «{loc.code}»."})
        if not rules.active:
            raise serializers.ValidationError({field: f"La ubicación «{loc.code}» está inactiva."})
        if ids and rules.sections is not None and not ids.intersection(rules.sections):
            raise serializers.ValidationError({field: f"La ubicación «{loc.code}» debe pertenecer a una de las secciones autorizadas."})
        if not rules.allows_kind("reagents"):
            raise serializers.ValidationError({field: f"La ubicación «{loc.code}» no admite reactivos ni insumos."})


class ProductSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "product"
    category_name = serializers.SerializerMethodField()
    unit_name = serializers.CharField(source="unit.name", read_only=True)
    stock_total = serializers.DecimalField(max_digits=16, decimal_places=3, read_only=True, default=None)
    brand = serializers.PrimaryKeyRelatedField(queryset=Brand.objects.all(), required=False, allow_null=True)
    brand_name = serializers.CharField(source="brand.name", read_only=True, default=None)
    suppliers = serializers.PrimaryKeyRelatedField(many=True, queryset=Supplier.objects.all(), required=False)
    preferred_supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False,
                                                            allow_null=True)
    supplier_details = serializers.SerializerMethodField()
    replenishment_lead_time = serializers.SerializerMethodField()
    storage_temperature = OptionField("temperaturas_almacenamiento", required=False, allow_null=True)
    storage_temperature_label = serializers.CharField(source="storage_temperature.label", read_only=True, default=None)
    equipment = serializers.ManyRelatedField(child_relation=OptionField("equipos"), required=False)
    methodologies = serializers.ManyRelatedField(child_relation=OptionField("metodologias"), required=False)
    equipment_labels = serializers.SerializerMethodField()
    methodology_labels = serializers.SerializerMethodField()
    default_location_name = serializers.SerializerMethodField()
    default_location_path = serializers.SerializerMethodField()
    # 1.7.0: modalidad de uso explícita para que una lista vacía de secciones no resulte ambigua.
    section_mode = serializers.SerializerMethodField()
    section_names = serializers.SerializerMethodField()
    conversions = ProductUnitSerializer(many=True, required=False)

    class Meta:
        model = Product
        exclude = ["created_at", "updated_at"]

    def _links(self, obj):
        cache = getattr(obj, "_links_cache", None)
        if cache is None:
            cache = obj._links_cache = list(obj.productsupplier_set.all())
        return cache

    def get_category_name(self, obj):
        return str(obj.category) if obj.category_id else None

    def get_default_location_name(self, obj):
        return str(obj.default_location) if obj.default_location_id else None

    def get_default_location_path(self, obj):
        """Ruta física completa de la ubicación predeterminada (sugerencia para los ingresos, no la ubicación real
        de cada lote)."""
        from apps.organization.services import location_path

        return location_path(obj.default_location)["text"] if obj.default_location_id else None

    def get_section_mode(self, obj):
        n = len(obj.sections.all())
        return {"mode": "all" if n == 0 else "one" if n == 1 else "several",
                "label": "Todas las secciones" if n == 0 else "Una sección" if n == 1 else f"{n} secciones"}

    def get_section_names(self, obj):
        return [x.name for x in obj.sections.all()]

    def get_supplier_details(self, obj):
        return [{"id": link.supplier_id, "name": supplier_name(link.supplier), "is_active": link.supplier.is_active,
                 "is_preferred": link.is_preferred, "lead_time_days": link.supplier.lead_time_days,
                 "supplier_code": link.supplier_code} for link in self._links(obj)]

    def get_replenishment_lead_time(self, obj):
        links = self._links(obj)
        pref = next((link.supplier for link in links if link.is_preferred), None)
        pref = pref or (links[0].supplier if len(links) == 1 else None)
        return {"days": pref.lead_time_days if pref else None, "supplier": supplier_name(pref) if pref else None,
                "label": f"{pref.lead_time_days} días" if pref and pref.lead_time_days is not None else "No configurado"}

    def get_equipment_labels(self, obj):
        return [o.label for o in obj.equipment.all()]

    def get_methodology_labels(self, obj):
        return [o.label for o in obj.methodologies.all()]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        links = self._links(instance)
        data["preferred_supplier"] = next((link.supplier_id for link in links if link.is_preferred), None)
        data["suppliers"] = [link.supplier_id for link in links]
        request = self.context.get("request")
        if request and not request.user.has_code("products.view_prices"):
            for f in PRICE_FIELDS:
                data.pop(f, None)
        return data

    def validate_internal_barcode(self, value):
        return value or None

    def validate_conversions(self, value):
        units = [c["unit"].pk for c in value]
        if len(units) != len(set(units)):
            raise serializers.ValidationError("Cada unidad alternativa puede definirse una sola vez.")
        return value

    def validate(self, attrs):
        request = self.context.get("request")
        if request and not request.user.has_code("products.view_prices"):
            for f in PRICE_FIELDS:
                attrs.pop(f, None)
        inst = self.instance
        # Registros inactivos: solo se aceptan si ya estaban asignados (relaciones históricas).
        if attrs.get("brand") is not None and not attrs["brand"].is_active and getattr(inst, "brand_id", None) != attrs["brand"].pk:
            raise serializers.ValidationError({"brand": f"La marca «{attrs['brand']}» está inactiva."})
        if attrs.get("storage_temperature") is not None and not attrs["storage_temperature"].is_active \
                and getattr(inst, "storage_temperature_id", None) != attrs["storage_temperature"].pk:
            raise serializers.ValidationError({"storage_temperature": "La temperatura elegida está inactiva."})
        if attrs.get("default_location") is not None and not attrs["default_location"].is_active \
                and getattr(inst, "default_location_id", None) != attrs["default_location"].pk:
            raise serializers.ValidationError({"default_location": "La ubicación elegida está inactiva."})
        for field, noun in (("suppliers", "El proveedor"), ("equipment", "El equipo"), ("methodologies", "La metodología")):
            if field in attrs:
                current = set(getattr(inst, field).values_list("pk", flat=True)) if inst else set()
                _check_new_active(field, attrs[field], current, noun)
        # Coherencia marca–proveedores y proveedor preferente.
        brand = attrs["brand"] if "brand" in attrs else getattr(inst, "brand", None)
        suppliers = attrs["suppliers"] if "suppliers" in attrs else (list(inst.suppliers.all()) if inst else [])
        error = check_brand_suppliers(brand, suppliers)
        if error:
            raise serializers.ValidationError({"suppliers": error})
        if "preferred_supplier" in attrs:
            pref = attrs["preferred_supplier"]
            if pref is not None and pref not in suppliers:
                raise serializers.ValidationError({"preferred_supplier": "El proveedor preferente debe estar entre los proveedores asociados."})
        elif "suppliers" in attrs and inst is not None:
            # Si se quita el preferente de la lista, deja de serlo.
            current_pref = inst.productsupplier_set.filter(is_preferred=True).first()
            attrs["preferred_supplier"] = current_pref.supplier if current_pref and current_pref.supplier in suppliers else None
        if {"sections", "default_location", "additional_locations"} & attrs.keys():
            sections = attrs["sections"] if "sections" in attrs else (list(inst.sections.all()) if inst else [])
            loc = attrs.get("default_location", inst.default_location if inst else None)
            extras = attrs.get("additional_locations")
            if extras is None:
                extras = list(inst.additional_locations.all()) if inst else []
            validate_product_locations(sections, loc, extras, request.user if request else None)
        return super().validate(attrs)

    def _save_related(self, product, rel):
        suppliers, pref = rel.get("suppliers"), rel.get("preferred_supplier", ...)
        if suppliers is not None:
            ProductSupplier.objects.filter(product=product).exclude(supplier__in=suppliers).delete()
            for s in suppliers:
                ProductSupplier.objects.get_or_create(product=product, supplier=s)
        if pref is not ...:
            ProductSupplier.objects.filter(product=product, is_preferred=True).exclude(supplier=pref).update(is_preferred=False)
            if pref is not None:
                ProductSupplier.objects.filter(product=product, supplier=pref).update(is_preferred=True)
        links = ProductSupplier.objects.filter(product=product)
        if suppliers is not None and len(links) == 1 and not links[0].is_preferred:
            links.update(is_preferred=True)  # un único proveedor es el preferente
        for field in ("equipment", "methodologies"):
            if rel.get(field) is not None:
                getattr(product, field).set(rel[field])
        conversions = rel.get("conversions")
        if conversions is not None:
            product.conversions.exclude(unit__in=[c["unit"] for c in conversions]).delete()
            for c in conversions:
                if c["unit"].pk == product.unit_id:
                    raise serializers.ValidationError({"conversions": "La unidad base no puede ser una unidad alternativa."})
                ProductUnit.objects.update_or_create(product=product, unit=c["unit"], defaults={"factor": c["factor"]})
        product._links_cache = None
        product._prefetched_objects_cache = {}

    REL = ("suppliers", "preferred_supplier", "equipment", "methodologies", "conversions")

    def _pop(self, validated):
        return {k: validated.pop(k) for k in self.REL if k in validated}

    @transaction.atomic
    def create(self, validated):
        rel = self._pop(validated)
        product = super().create(validated)
        self._save_related(product, rel)
        return product

    @transaction.atomic
    def update(self, instance, validated):
        rel = self._pop(validated)
        product = super().update(instance, validated)
        self._save_related(product, rel)
        return product


class CatalogMigrationRecordSerializer(serializers.ModelSerializer):
    reviewed_by_name = serializers.CharField(source="reviewed_by.username", read_only=True, default=None)
    product_code = serializers.CharField(source="product.internal_code", read_only=True, default=None)

    class Meta:
        model = CatalogMigrationRecord
        fields = ["id", "created_at", "product", "product_code", "entity", "object_repr", "field", "old_value",
                  "new_value", "action", "needs_review", "review_reason", "reviewed_at", "reviewed_by_name",
                  "review_notes"]
        read_only_fields = [f for f in fields if f != "review_notes"]

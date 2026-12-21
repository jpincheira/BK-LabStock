from decimal import Decimal

from rest_framework import serializers

from apps.catalog.models import Product, Supplier, UnitOfMeasure
from apps.core.models import OptionItem, Section
from apps.purchasing.models import PurchaseOrder

from .models import ConsumptionSession, Location, Lot, Receipt, ReceiptItem, StockBalance, StockMovement
from apps.custom.fields import CustomFieldsMixin, clean_values


class HidePricesMixin:
    """Oculta precios y costos a quienes no tienen el permiso `products.view_prices`."""

    price_fields = ("unit_price", "value")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request and not request.user.has_code("products.view_prices"):
            for f in self.price_fields:
                data.pop(f, None)
        return data


class LocationSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "location"
    path = serializers.CharField(read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    supply_role = serializers.CharField(source="storage_unit.supply_role", read_only=True, default="independent")
    physical_path = serializers.SerializerMethodField()
    usage_mode = serializers.SerializerMethodField()
    authorized_sections = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["custom", "id", "code", "name", "type", "type_label", "section", "section_name", "parent", "path",
                  "temp_min", "temp_max", "responsible", "capacity", "is_active", "storage_unit", "compartment",
                  "physical_path", "supply_role", "usage_mode", "authorized_sections"]
        read_only_fields = ["storage_unit", "compartment"]
        extra_kwargs = {"section": {"required": False, "allow_null": True}}

    def _rules(self, obj):
        from apps.organization import rules as R

        if not hasattr(obj, "_rules_cache"):
            obj._rules_cache = R.location_rules(obj)
        return obj._rules_cache

    def get_physical_path(self, obj):
        from apps.organization.services import location_path

        return location_path(obj)["text"]

    def get_usage_mode(self, obj):
        return self._rules(obj).mode.value

    def get_authorized_sections(self, obj):
        """None = todas las secciones (uso general)."""
        sections = self._rules(obj).sections
        return None if sections is None else sorted(sections)

    def validate(self, attrs):
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        section = attrs.get("section", getattr(self.instance, "section", None))
        node = parent
        while node is not None:
            if self.instance is not None and node.pk == self.instance.pk:
                raise serializers.ValidationError({"parent": "Una ubicación no puede contenerse a sí misma."})
            node = node.parent
        if parent is not None and section is not None and parent.storage_unit_id is None \
                and parent.section_id is not None and parent.section_id != section.id:
            raise serializers.ValidationError({"parent": "La ubicación superior pertenece a otra sección."})
        if self.instance is not None and "section" in attrs \
                and getattr(attrs["section"], "id", None) != self.instance.section_id \
                and self.instance.balances.filter(quantity__gt=0).exists():
            raise serializers.ValidationError(
                {"section": "La ubicación tiene existencias; no puede cambiar de sección."})
        request = self.context.get("request")
        if request and section is not None and not request.user.can_access_section(section.id):
            raise serializers.ValidationError({"section": "No tiene acceso a esa sección."})
        return super().validate(attrs)


def lot_state(lot, total=None):
    """Estado operativo mostrado al usuario (el vencimiento y el agotamiento son derivados)."""
    if lot.quality_status in (Lot.Quality.REJECTED, Lot.Quality.WITHDRAWN):
        return lot.quality_status
    if lot.is_expired:
        return "expired"
    if total is not None and total <= 0:
        return "depleted"
    return lot.quality_status


class LotSerializer(CustomFieldsMixin, HidePricesMixin, serializers.ModelSerializer):
    custom_entity = "lot"
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True, default=None)
    quality_label = serializers.CharField(source="get_quality_status_display", read_only=True)
    effective_expiry = serializers.DateField(read_only=True)
    days_to_expiry = serializers.IntegerField(read_only=True)
    total = serializers.DecimalField(max_digits=16, decimal_places=3, read_only=True, default=None)
    state = serializers.SerializerMethodField()
    allowed_transitions = serializers.SerializerMethodField()

    class Meta:
        model = Lot
        fields = ["custom", "id", "product", "product_name", "product_code", "lot_number", "serial_number", "internal_code",
                  "manufacture_date", "expiry_date", "effective_expiry", "days_to_expiry", "received_at", "supplier",
                  "supplier_name", "unit_price", "currency", "quality_status", "quality_label", "state", "opened_at",
                  "reconstituted_at", "notes", "total", "allowed_transitions"]
        read_only_fields = ["product", "lot_number", "internal_code", "quality_status", "received_at"]

    def get_state(self, obj):
        return lot_state(obj, getattr(obj, "total", None))

    def get_allowed_transitions(self, obj):
        return [{"value": s.value, "label": s.label} for s in Lot.TRANSITIONS.get(obj.quality_status, [])]

    def validate(self, attrs):
        request = self.context.get("request")
        if self.instance and "expiry_date" in attrs and attrs["expiry_date"] != self.instance.expiry_date \
                and request and not request.user.has_code("lots.edit_expiry"):
            raise serializers.ValidationError({"expiry_date": "No tiene permiso para modificar vencimientos."})
        return super().validate(attrs)


class StockBalanceSerializer(HidePricesMixin, serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    unit = serializers.CharField(source="product.unit.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    lot_code = serializers.CharField(source="lot.internal_code", read_only=True)
    expiry_date = serializers.DateField(source="lot.effective_expiry", read_only=True)
    days_to_expiry = serializers.IntegerField(source="lot.days_to_expiry", read_only=True)
    quality_status = serializers.CharField(source="lot.quality_status", read_only=True)
    state = serializers.SerializerMethodField()
    # 1.7.0: `section` es la reserva del saldo (vacío = stock compartido).
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    reservation = serializers.SerializerMethodField()
    authorized_sections = serializers.SerializerMethodField()
    physical = serializers.SerializerMethodField()
    location_code = serializers.CharField(source="location.code", read_only=True)
    location_path = serializers.SerializerMethodField()
    unit_price = serializers.DecimalField(source="lot.unit_price", max_digits=14, decimal_places=2, read_only=True)
    currency = serializers.CharField(source="lot.currency", read_only=True)

    class Meta:
        model = StockBalance
        fields = ["id", "product", "product_name", "product_code", "unit", "lot", "lot_number", "lot_code",
                  "expiry_date", "days_to_expiry", "quality_status", "state", "section", "section_name", "reservation",
                  "authorized_sections", "location", "location_code", "location_path", "physical", "quantity",
                  "unit_price", "currency"]

    def _physical(self, obj):
        from apps.organization.services import location_path

        if not hasattr(obj, "_physical_cache"):
            obj._physical_cache = location_path(obj.location)
        return obj._physical_cache

    def get_location_path(self, obj):
        return self._physical(obj)["text"]

    def get_physical(self, obj):
        p = self._physical(obj)
        return {"site": p["site"], "building": p["building"], "floor": p["floor"],
                "unit": p["unit"]["name"] if p["unit"] else None, "unit_id": p["unit"]["id"] if p["unit"] else None,
                "compartment": " → ".join(c["name"] for c in p["compartments"]) or None,
                "compartment_id": p["compartments"][-1]["id"] if p["compartments"] else None,
                "temperature": p["temperature"], "usage_mode": p["usage_mode"], "usage_label": p["usage_label"]}

    def get_reservation(self, obj):
        return "reserved" if obj.section_id else "shared"

    def get_authorized_sections(self, obj):
        """Secciones autorizadas a usar el producto; lista vacía = todas."""
        return [s.name for s in obj.product.sections.all()]

    def get_state(self, obj):
        return lot_state(obj.lot, obj.quantity)


class StockMovementSerializer(CustomFieldsMixin, HidePricesMixin, serializers.ModelSerializer):
    custom_entity = "movement"
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    # Sección que realizó el consumo. None en movimientos anteriores a 1.7.0: «no determinada».
    consumer_section_name = serializers.CharField(source="consumer_section.name", read_only=True, default=None)
    location_code = serializers.CharField(source="location.code", read_only=True)
    location_path = serializers.CharField(source="location.path", read_only=True)
    equipment_label = serializers.CharField(source="equipment.label", read_only=True, default=None)
    username = serializers.CharField(source="user.username", read_only=True)
    is_reversed = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = ["custom", "id", "uid", "type", "type_label", "product", "product_name", "product_code", "lot", "lot_number",
                  "section", "section_name", "consumer_section", "consumer_section_name", "location", "location_code",
                  "location_path", "relocation", "quantity", "balance_before",
                  "balance_after", "reason", "reason_label", "equipment", "equipment_label", "notes", "justification", "unit_price", "currency",
                  "user", "username", "authorized_by", "created_at", "reverses", "is_reversed", "session"]

    def get_is_reversed(self, obj):
        return hasattr(obj, "reversed_by")


class ReceiptItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    lot_code = serializers.CharField(source="lot.internal_code", read_only=True)
    expiry_date = serializers.DateField(source="lot.expiry_date", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)

    class Meta:
        model = ReceiptItem
        fields = ["id", "product", "product_name", "lot", "lot_number", "lot_code", "expiry_date", "location",
                  "location_code", "quantity", "unit_price", "currency"]


class ReceiptSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "receipt"
    items = ReceiptItemSerializer(many=True, read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True)
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True, default=None)
    received_by_name = serializers.CharField(source="received_by.username", read_only=True)
    reason_label = serializers.CharField(source="reason.label", read_only=True, default=None)
    annulled_by_name = serializers.CharField(source="annulled_by.username", read_only=True, default=None)

    class Meta:
        model = Receipt
        fields = ["custom", "id", "number", "section", "section_name", "supplier", "supplier_name", "reason", "reason_label", "purchase_order", "purchase_order_number",
                  "document_number", "received_at", "received_by", "received_by_name", "transport_conditions",
                  "reception_temperature", "packaging_ok", "discrepancies", "notes", "created_at", "items",
                  "annulled_at", "annulled_by_name", "annul_reason"]
        read_only_fields = ["annulled_at", "annul_reason"]


def _convert(product, unit, quantity):
    from apps.catalog.models import to_base_quantity
    from apps.core.exceptions import BusinessError

    try:
        return to_base_quantity(product, unit, quantity)
    except BusinessError as exc:
        raise serializers.ValidationError({"unit": str(exc)})


class ReceiptItemInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.select_related("section"))
    lot_number = serializers.CharField(max_length=80)
    serial_number = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    expiry_date = serializers.DateField(required=False, allow_null=True)
    manufacture_date = serializers.DateField(required=False, allow_null=True)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    currency = serializers.ChoiceField(choices=["CLP", "USD", "EUR"], required=False)
    unit = serializers.PrimaryKeyRelatedField(queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True,
                                              help_text="Unidad en que se ingresa la cantidad (alternativa del producto).")
    custom = serializers.JSONField(required=False, help_text="Campos personalizados del lote.")

    def validate(self, attrs):
        unit = attrs.pop("unit", None)
        qty, factor = _convert(attrs["product"], unit, attrs["quantity"])
        attrs["quantity"] = qty
        if factor != 1 and attrs.get("unit_price") is not None:
            attrs["unit_price"] = (attrs["unit_price"] / factor).quantize(Decimal("0.01"))  # precio por unidad base
        return attrs


class ReceiptInputSerializer(serializers.Serializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    purchase_order = serializers.PrimaryKeyRelatedField(queryset=PurchaseOrder.objects.all(), required=False,
                                                        allow_null=True)
    purchase_order_number = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    reason = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.select_related("option_list"), required=False,
                                                allow_null=True, help_text="Motivo de ingreso (lista «motivos_ingreso»).")
    document_number = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    received_at = serializers.DateField(required=False)
    transport_conditions = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    reception_temperature = serializers.DecimalField(max_digits=6, decimal_places=1, required=False, allow_null=True)
    packaging_ok = serializers.BooleanField(required=False, default=True)
    discrepancies = serializers.CharField(required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    over_receipt_justification = serializers.CharField(required=False, allow_blank=True, default="")
    custom = serializers.JSONField(required=False, help_text="Campos personalizados del ingreso.")
    items = ReceiptItemInputSerializer(many=True, allow_empty=False)

    def validate(self, attrs):
        user = getattr(self.context.get("request"), "user", None)
        attrs["custom"] = clean_values("receipt", attrs.get("custom") or {}, user=user, section_id=attrs["section"].pk)
        errors = {}
        for i, item in enumerate(attrs["items"]):
            try:
                item["custom"] = clean_values("lot", item.get("custom") or {}, user=user,
                                              section_id=attrs["section"].pk, category_id=item["product"].category_id)
            except serializers.ValidationError as e:
                errors[i] = e.detail
        if errors:
            raise serializers.ValidationError({"items": [errors.get(i, {}) for i in range(len(attrs["items"]))]})
        return attrs


class ConsumeInputSerializer(serializers.Serializer):
    lot = serializers.PrimaryKeyRelatedField(queryset=Lot.objects.all())
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.select_related("section"))
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, default=1)
    reason = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.select_related("option_list"))
    equipment = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.select_related("option_list"),
                                                   required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    justification = serializers.CharField(required=False, allow_blank=True, default="")
    idempotency_key = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    confirm_fefo = serializers.BooleanField(required=False, default=False)
    confirm_duplicate = serializers.BooleanField(required=False, default=False)
    use_session = serializers.BooleanField(required=False, default=True)
    unit = serializers.PrimaryKeyRelatedField(queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True)
    custom = serializers.JSONField(required=False, help_text="Campos personalizados del egreso.")
    consumer_section = serializers.PrimaryKeyRelatedField(
        queryset=Section.objects.all(), required=False, allow_null=True, default=None,
        help_text="Sección que realiza el consumo. Sin indicar: la reserva del saldo, la sección activa de la sesión "
                  "o la predeterminada del usuario.")

    def validate(self, attrs):
        user = getattr(self.context.get("request"), "user", None)
        cs = attrs.get("consumer_section")
        attrs["custom"] = clean_values("movement", attrs.get("custom") or {}, user=user,
                                       section_id=cs.pk if cs else attrs["location"].section_id,
                                       category_id=attrs["lot"].product.category_id)
        unit = attrs.pop("unit", None)
        entered = attrs["quantity"]
        attrs["quantity"], factor = _convert(attrs["lot"].product, unit, entered)
        if factor != 1:
            note = f"Registrado como {entered.normalize():f} {unit.name} (× {factor.normalize():f})."
            attrs["notes"] = f"{attrs['notes']} {note}".strip()
        return attrs


class ConsumptionSessionSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    movement_count = serializers.IntegerField(source="movements.count", read_only=True)

    class Meta:
        model = ConsumptionSession
        fields = ["id", "user", "username", "section", "started_at", "closed_at", "movement_count"]

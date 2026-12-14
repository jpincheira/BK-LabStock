from rest_framework import serializers

from apps.catalog.models import Product, Supplier, UnitOfMeasure
from apps.core.models import OptionItem, Section
from apps.inventory.models import Location
from apps.purchasing.models import PurchaseOrder

from .models import BarcodeFormatRule, BarcodeFormatRuleVersion, ProductCode, ReceptionDraft, ReceptionLine, ReceptionLog, ScanEvent
from . import services
from .services import summary


class ProductCodeSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    packaging_label_display = serializers.CharField(source="get_packaging_display", read_only=True)
    unit_name = serializers.CharField(source="unit.name", read_only=True, default=None)
    supplier_name = serializers.SerializerMethodField()
    product_name = serializers.CharField(source="product.name", read_only=True)
    in_use = serializers.SerializerMethodField()

    class Meta:
        model = ProductCode
        fields = ["id", "product", "product_name", "code", "normalized", "kind", "kind_label", "packaging",
                  "packaging_label", "packaging_label_display", "unit", "unit_name", "supplier", "supplier_name",
                  "is_active", "notes", "created_at", "updated_at", "in_use"]
        read_only_fields = ["normalized", "created_at", "updated_at"]

    def get_supplier_name(self, obj):
        return str(obj.supplier) if obj.supplier_id else None

    def get_in_use(self, obj):
        return ReceptionLine.objects.filter(product_code=obj).exists()


class ProductCodeInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    code = serializers.CharField(max_length=120)
    kind = serializers.ChoiceField(choices=ProductCode.Kind.choices)
    packaging = serializers.ChoiceField(choices=ProductCode.Packaging.choices, default="unit")
    packaging_label = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    unit = serializers.PrimaryKeyRelatedField(queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True)
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    is_active = serializers.BooleanField(default=True)
    notes = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class RuleSerializer(serializers.ModelSerializer):
    mode_label = serializers.CharField(source="get_mode_display", read_only=True)
    updated_by_name = serializers.CharField(source="updated_by.username", read_only=True, default=None)

    class Meta:
        model = BarcodeFormatRule
        fields = ["id", "manufacturer", "name", "description", "mode", "mode_label", "prefix", "suffix", "min_length",
                  "max_length", "separator", "regex", "date_format", "gtin_start", "gtin_end", "ref_start", "ref_end",
                  "lot_start", "lot_end", "expiry_start", "expiry_end", "mfg_start", "mfg_end", "serial_start",
                  "serial_end", "priority", "before_gs1", "samples", "is_active", "version", "created_at",
                  "updated_at", "updated_by_name"]
        read_only_fields = ["version", "created_at", "updated_at"]


class RuleVersionSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default=None)

    class Meta:
        model = BarcodeFormatRuleVersion
        fields = ["id", "version", "data", "username", "created_at"]


class ScanSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    line_no = serializers.IntegerField(source="line.line_no", read_only=True, default=None)
    rule_name = serializers.SerializerMethodField()

    class Meta:
        model = ScanEvent
        fields = ["id", "seq", "line", "line_no", "raw_code", "normalized", "symbology", "content", "rule", "rule_name",
                  "rule_version", "gtin", "product", "status", "status_label", "username", "scanned_at",
                  "changed_at", "justification"]

    def get_rule_name(self, obj):
        return str(obj.rule) if obj.rule_id else None


class LineSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True, default=None)
    product_code_internal = serializers.CharField(source="product.internal_code", read_only=True, default=None)
    brand = serializers.CharField(source="product.brand.name", read_only=True, default=None)
    catalog_number = serializers.CharField(source="product.catalog_number", read_only=True, default=None)
    category_name = serializers.SerializerMethodField()
    base_unit_name = serializers.CharField(source="product.unit.name", read_only=True, default=None)
    unit_name = serializers.CharField(source="unit.name", read_only=True, default=None)
    has_expiry = serializers.BooleanField(source="product.has_expiry", read_only=True, default=True)
    location_code = serializers.CharField(source="location.code", read_only=True, default=None)
    section = serializers.IntegerField(source="location.section_id", read_only=True, default=None)
    section_name = serializers.CharField(source="location.section.name", read_only=True, default=None)
    location_path = serializers.SerializerMethodField()
    state_label = serializers.CharField(source="get_state_display", read_only=True)
    packaging = serializers.CharField(source="product_code.get_packaging_display", read_only=True, default=None)
    scan_count = serializers.SerializerMethodField()
    receipt_number = serializers.CharField(source="receipt_item.receipt.number", read_only=True, default=None)
    exception_authorized_by_name = serializers.CharField(source="exception_authorized_by.username", read_only=True,
                                                         default=None)

    class Meta:
        model = ReceptionLine
        fields = ["id", "line_no", "source", "product", "product_name", "product_code_internal", "brand",
                  "catalog_number", "category_name", "product_code", "packaging", "match_method", "unit", "unit_name",
                  "base_unit_name", "has_expiry", "gtin", "reference", "lot_number", "expiry_date", "manufacture_date",
                  "serial_number", "extra", "quantity", "location", "location_code", "section", "section_name", "location_path",
                  "unit_price", "observations", "raw_code", "interpretation", "candidate_index", "reviewed",
                  "pending_identification", "serial_authorized_by", "state", "state_label", "messages", "scan_count",
                  "receipt_item", "receipt_number", "created_at", "updated_at", "exception_kind", "exception_reason",
                  "exception_authorized_by_name", "exception_authorized_at"]

    def get_category_name(self, obj):
        return str(obj.product.category) if obj.product_id and obj.product.category_id else None

    def get_location_path(self, obj):
        from apps.organization.services import location_path

        return location_path(obj.location)["text"] if obj.location_id else None

    def get_scan_count(self, obj):
        return obj.scans.filter(status=ScanEvent.Status.COUNTED).count()


class DraftSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    user_full_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    supplier_name = serializers.SerializerMethodField()
    default_location_code = serializers.CharField(source="default_location.code", read_only=True, default=None)
    reason_label = serializers.CharField(source="reason.label", read_only=True, default=None)
    receipt_numbers = serializers.SerializerMethodField()
    line_count = serializers.IntegerField(source="lines.count", read_only=True)

    class Meta:
        model = ReceptionDraft
        fields = ["id", "uid", "number", "status", "status_label", "user", "username", "user_full_name", "section",
                  "section_name", "default_location", "default_location_code", "supplier", "supplier_name", "reason", "reason_label",
                  "purchase_order", "purchase_order_number", "document_number", "received_at", "transport_conditions",
                  "reception_temperature", "packaging_ok", "discrepancies", "notes", "over_receipt_justification",
                  "created_at", "updated_at", "confirmed_at", "receipt_numbers", "line_count", "warnings"]

    def get_supplier_name(self, obj):
        return str(obj.supplier) if obj.supplier_id else None

    def get_user_full_name(self, obj):
        return obj.user.get_full_name() or obj.user.username

    def get_receipt_numbers(self, obj):
        return [r.number for r in obj.receipts.all()]


class DraftDetailSerializer(DraftSerializer):
    lines = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    last_scan = serializers.SerializerMethodField()

    expected = serializers.SerializerMethodField()
    purchase = serializers.SerializerMethodField()

    class Meta(DraftSerializer.Meta):
        fields = DraftSerializer.Meta.fields + ["lines", "summary", "last_scan", "expected", "purchase"]

    def get_expected(self, obj):
        return services.expected_products(obj) if obj.purchase_order_id else []

    def get_purchase(self, obj):
        """Reglas del motivo «Compra» para la interfaz (el backend las vuelve a verificar al confirmar)."""
        user = self.context["request"].user if self.context.get("request") else None
        policy = services.purchase_without_order_policy()
        return {"is_purchase_reason": services.is_purchase_reason(obj.reason), "without_order_policy": policy,
                "can_without_order": policy == "allow" or (policy == "permission" and bool(
                    user and user.has_code("receipts.without_order"))),
                "can_authorize_exceptions": bool(user and user.has_code("receipts.authorize_exceptions"))}

    def get_lines(self, obj):
        qs = obj.lines.select_related("product__unit", "product__category", "unit", "location__section",
                                      "product_code", "receipt_item__receipt")
        return LineSerializer(qs, many=True).data

    def get_summary(self, obj):
        return summary(obj)

    def get_last_scan(self, obj):
        # Última lectura contada cuya fila sigue en la lista (sobrevive a recargar la página).
        ev = obj.scans.filter(status="counted", line__isnull=False).order_by("-seq").first()
        return ScanSerializer(ev).data if ev else None


class DraftHeaderSerializer(serializers.Serializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True), required=False,
                                                 allow_null=True)
    default_location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.filter(is_active=True),
                                                          required=False, allow_null=True)
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all(), required=False, allow_null=True)
    reason = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.filter(option_list__code="motivos_ingreso"),
                                                required=False, allow_null=True)
    purchase_order = serializers.PrimaryKeyRelatedField(queryset=PurchaseOrder.objects.all(), required=False,
                                                        allow_null=True)
    purchase_order_number = serializers.CharField(max_length=60, required=False, allow_blank=True)
    document_number = serializers.CharField(max_length=60, required=False, allow_blank=True)
    received_at = serializers.DateField(required=False)
    transport_conditions = serializers.CharField(max_length=200, required=False, allow_blank=True)
    reception_temperature = serializers.DecimalField(max_digits=6, decimal_places=1, required=False, allow_null=True)
    packaging_ok = serializers.BooleanField(required=False)
    discrepancies = serializers.CharField(required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    over_receipt_justification = serializers.CharField(required=False, allow_blank=True)


class LineInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all(), required=False, allow_null=True)
    gtin = serializers.CharField(max_length=14, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True)
    lot_number = serializers.CharField(max_length=80, required=False, allow_blank=True)
    expiry_date = serializers.DateField(required=False, allow_null=True)
    manufacture_date = serializers.DateField(required=False, allow_null=True)
    serial_number = serializers.CharField(max_length=80, required=False, allow_blank=True)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False)
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.select_related("section"), required=False,
                                                  allow_null=True)
    unit = serializers.PrimaryKeyRelatedField(queryset=UnitOfMeasure.objects.all(), required=False, allow_null=True)
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    observations = serializers.CharField(required=False, allow_blank=True)
    reviewed = serializers.BooleanField(required=False)


class LogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = ReceptionLog
        fields = ["id", "line", "line_no", "scan", "action", "changes", "detail", "username", "created_at"]

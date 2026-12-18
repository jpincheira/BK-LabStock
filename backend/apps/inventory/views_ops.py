from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Category, Product
from apps.core import pdf
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Notification, OptionItem, Section

from . import labels, ops
from .alerts import generate_alerts
from .models import (CountScan, Location, Lot, OpenedReagent, QualityEvaluation, StockBalance, OpenedReagentUsage, PhysicalInventory, PhysicalInventoryItem,
                     Transfer, TransferItem)
from apps.organization import rules as R

from .views import scoped
from django.db.models import Q
from apps.custom.fields import CustomFieldsMixin

# --------------------------------------------------------------------------- transferencias


class TransferItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    origin_code = serializers.CharField(source="origin_location.code", read_only=True)
    dest_code = serializers.CharField(source="dest_location.code", read_only=True, default=None)

    class Meta:
        model = TransferItem
        fields = ["id", "product", "product_name", "lot", "lot_number", "origin_location", "origin_code",
                  "dest_location", "dest_code", "quantity"]


class TransferSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "transfer"
    items = TransferItemSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    origin_name = serializers.CharField(source="origin_section.name", read_only=True)
    dest_name = serializers.CharField(source="dest_section.name", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.username", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    dispatched_by_name = serializers.CharField(source="dispatched_by.username", read_only=True, default=None)
    received_by_name = serializers.CharField(source="received_by.username", read_only=True, default=None)

    class Meta:
        model = Transfer
        fields = ["custom", "id", "number", "origin_section", "origin_name", "dest_section", "dest_name", "status",
                  "status_label", "notes", "resolution_notes", "requested_by_name", "approved_by_name",
                  "dispatched_by_name", "received_by_name", "created_at", "approved_at", "dispatched_at",
                  "received_at", "closed_at", "items"]


class TransferItemInput(serializers.Serializer):
    lot = serializers.PrimaryKeyRelatedField(queryset=Lot.objects.select_related("product"))
    origin_location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.all())
    dest_location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.all(), required=False, allow_null=True)
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)


class TransferInput(serializers.Serializer):
    origin_section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    dest_section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = TransferItemInput(many=True, allow_empty=False)


class TransferViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = TransferSerializer
    perm_map = {"list": "transfers.view", "retrieve": "transfers.view", "create": "transfers.request",
                "approve": "transfers.approve", "reject": "transfers.approve", "cancel": "transfers.request",
                "dispatch_items": "transfers.execute", "receive": "transfers.execute",
                "return_items": "transfers.execute"}
    filterset_fields = ["status", "origin_section", "dest_section"]
    search_fields = ["number", "items__lot__lot_number", "items__product__name"]

    def get_queryset(self):
        qs = Transfer.objects.select_related(
            "origin_section", "dest_section", "requested_by", "approved_by", "dispatched_by", "received_by"
        ).prefetch_related("items__product", "items__lot", "items__origin_location", "items__dest_location")
        ids = self.request.user.section_ids()
        if ids is not None:
            qs = qs.filter(Q(origin_section_id__in=ids) | Q(dest_section_id__in=ids))
        return qs.distinct()

    def _done(self, transfer, action_name, status=200):
        audit(f"transfer_{action_name}", request=self.request, obj=transfer, entity="transfer")
        return Response(self.get_serializer(self.get_queryset().get(pk=transfer.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        ser = TransferInput(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._done(ops.request_transfer(user=request.user, **ser.validated_data), "requested", 201)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._done(ops.approve_transfer(transfer=self.get_object(), user=request.user), "approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._done(ops.close_transfer(transfer=self.get_object(), user=request.user, status="rejected",
                                             notes=str(request.data.get("notes", ""))), "rejected")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._done(ops.close_transfer(transfer=self.get_object(), user=request.user, status="cancelled",
                                             notes=str(request.data.get("notes", ""))), "cancelled")

    @action(detail=True, methods=["post"], url_path="dispatch")
    def dispatch_items(self, request, pk=None):
        return self._done(ops.dispatch_transfer(transfer=self.get_object(), user=request.user), "dispatched")

    @action(detail=True, methods=["post"])
    def receive(self, request, pk=None):
        raw = request.data.get("destinations") or {}
        locations = {loc.pk: loc for loc in Location.objects.filter(pk__in=[v for v in raw.values() if v])}
        try:
            destinations = {int(k): locations[int(v)] for k, v in raw.items() if v}
        except (KeyError, ValueError):
            raise BusinessError("Ubicación de destino no válida.")
        return self._done(ops.receive_transfer(transfer=self.get_object(), user=request.user,
                                               destinations=destinations), "received")

    @action(detail=True, methods=["post"], url_path="return")
    def return_items(self, request, pk=None):
        return self._done(ops.return_transfer(transfer=self.get_object(), user=request.user,
                                              notes=str(request.data.get("notes", ""))), "returned")


# --------------------------------------------------------------------------- inventario físico


class InventoryItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    lot_number = serializers.CharField(source="lot_label", read_only=True)
    lot_code = serializers.CharField(source="lot.internal_code", read_only=True, default=None)
    expiry_date = serializers.SerializerMethodField()
    location_code = serializers.CharField(source="location.code", read_only=True)
    difference = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    final_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    counted_by_name = serializers.CharField(source="counted_by.username", read_only=True, default=None)
    status = serializers.SerializerMethodField()
    status_label = serializers.SerializerMethodField()
    scan_count = serializers.SerializerMethodField()

    class Meta:
        model = PhysicalInventoryItem
        fields = ["id", "product", "product_name", "product_code", "lot", "lot_number", "lot_code", "expiry_date",
                  "location", "location_code", "expected_quantity", "counted_quantity", "recount_quantity",
                  "final_quantity", "difference", "justification", "notes", "is_unexpected", "counted_at",
                  "counted_by_name", "theoretical_at_count", "adjustment_quantity", "decision", "decision_notes",
                  "status", "status_label", "scan_count"]

    def get_expiry_date(self, obj):
        return obj.lot.expiry_date if obj.lot_id else obj.new_expiry_date

    def get_status(self, obj):
        return ops.item_status(obj)[0]

    def get_status_label(self, obj):
        return ops.item_status(obj)[1]

    def get_scan_count(self, obj):
        return sum(1 for s in obj.scans.all() if s.status == "counted")


class CountScanSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    location_code = serializers.CharField(source="item.location.code", read_only=True, default=None)
    lot = serializers.CharField(source="item.lot_label", read_only=True, default=None)

    class Meta:
        model = CountScan
        fields = ["id", "seq", "item", "raw_code", "product", "product_name", "lot", "lot_number", "expiry_date",
                  "serial_number", "location_code", "quantity", "status", "status_label", "message", "username",
                  "scanned_at"]


class InventorySerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "inventory"
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    scope_label = serializers.CharField(source="get_scope_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default="Todas las secciones")
    location_code = serializers.CharField(source="location.code", read_only=True, default=None)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    product_name = serializers.CharField(source="product.name", read_only=True, default=None)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    equipment_name = serializers.CharField(source="equipment.label", read_only=True, default=None)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    item_count = serializers.IntegerField(source="items.count", read_only=True)

    class Meta:
        model = PhysicalInventory
        fields = ["custom", "id", "number", "scope", "scope_label", "section", "section_name", "location",
                  "location_code", "category", "category_name", "product", "product_name", "lot", "lot_number",
                  "equipment", "equipment_name", "blind", "status", "status_label", "notes", "created_by_name",
                  "approved_by_name", "created_at", "submitted_at", "closed_at", "item_count"]


class InventoryInput(serializers.Serializer):
    scope = serializers.ChoiceField(choices=PhysicalInventory.Scope.choices, required=False)
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True), required=False,
                                                 allow_null=True)
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.all(), required=False, allow_null=True)
    category = serializers.PrimaryKeyRelatedField(queryset=Category.objects.all(), required=False, allow_null=True)
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all(), required=False, allow_null=True)
    lot = serializers.PrimaryKeyRelatedField(queryset=Lot.objects.all(), required=False, allow_null=True)
    equipment = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.all(), required=False, allow_null=True)
    blind = serializers.BooleanField(required=False, default=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class PhysicalInventoryViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = InventorySerializer
    perm_map = {"list": "counts.view", "retrieve": "counts.view", "create": "counts.count", "count": "counts.count",
                "add_item": "counts.count", "submit": "counts.count", "cancel": "counts.count",
                "scan": "counts.count", "undo": "counts.count", "delete_scan": "counts.count",
                "delete_item": "counts.count", "scans": "counts.view", "summary": "counts.view",
                "export": "counts.view", "notes": "counts.count",
                "reopen": "counts.approve", "approve": "counts.approve"}
    filterset_fields = ["status", "section", "scope"]

    def get_queryset(self):
        qs = PhysicalInventory.objects.select_related("section", "location", "category", "product", "lot",
                                                      "equipment", "created_by", "approved_by")
        ids = self.request.user.section_ids()
        return qs if ids is None else qs.filter(Q(section_id__in=ids) | Q(section__isnull=True, created_by=self.request.user))

    def _hide(self, inventory):
        # Conteo ciego: mientras se cuenta, el stock teórico solo lo ve quien puede aprobar.
        return (inventory.blind and inventory.status == PhysicalInventory.Status.IN_PROGRESS
                and not self.request.user.has_code("counts.approve"))

    def _detail(self, inventory, status=200, extra=None):
        inventory = self.get_queryset().get(pk=inventory.pk)
        data = self.get_serializer(inventory).data
        items = InventoryItemSerializer(inventory.items.select_related("product", "lot", "location", "counted_by")
                                        .prefetch_related("scans"), many=True).data
        hide = self._hide(inventory)
        if hide:
            for item in items:
                for k in ("expected_quantity", "difference", "status", "status_label", "theoretical_at_count"):
                    item.pop(k, None)
                if item["final_quantity"] is None:
                    item["status"], item["status_label"] = "not_counted", "No contado"
                else:
                    item["status"], item["status_label"] = "counted", "Contado"
        counted = sum(1 for i in items if i["final_quantity"] is not None)
        data.update(items=items, expected_hidden=hide,
                    progress={"total": len(items), "counted": counted, "pending": len(items) - counted})
        if extra:
            data.update(extra)
        return Response(data, status=status)

    def retrieve(self, request, *args, **kwargs):
        return self._detail(self.get_object())

    def create(self, request, *args, **kwargs):
        ser = InventoryInput(data=request.data)
        ser.is_valid(raise_exception=True)
        inv = ops.start_inventory(user=request.user, **ser.validated_data)
        audit("inventory_started", request=request, obj=inv, entity="physicalinventory",
              changes={"alcance": inv.get_scope_display()})
        return self._detail(inv, 201)

    @action(detail=True, methods=["post"])
    def count(self, request, pk=None):
        inv = self.get_object()
        item = inv.items.filter(pk=request.data.get("item")).first()
        if item is None:
            raise BusinessError("Ítem no encontrado en este inventario.")
        d = request.data
        blank = lambda k: None if d.get(k) in (None, "") else d.get(k)  # noqa: E731
        ops.record_count(item=item, user=request.user, quantity=blank("quantity"), recount=blank("recount"),
                         justification=d.get("justification"), notes=d.get("notes"))
        if blank("quantity") is not None or blank("recount") is not None:
            audit("inventory_count_corrected", request=request, obj=inv, entity="physicalinventory",
                  changes={"item": f"{item.product.name} · {item.lot_label} · {item.location.code}",
                           "cantidad": d.get("quantity"), "reconteo": d.get("recount")})
        return self._detail(inv)

    @action(detail=True, methods=["post"])
    def scan(self, request, pk=None):
        d = request.data
        res = ops.scan_count(inventory=self.get_object(), user=request.user, code=str(d.get("code") or ""),
                             client_id=str(d.get("client_id") or ""), item_id=d.get("item") or None,
                             product_id=d.get("product") or None, location_id=d.get("location") or None)
        inv = res.pop("inventory")
        item, scan = res.pop("item"), res.pop("scan")
        res["item"] = item.pk if item else None
        res["scan"] = CountScanSerializer(scan).data if scan else None
        if self._hide(inv):
            for c in res.get("choices", []):
                c.pop("expected", None)
        return self._detail(inv, extra={"scan_result": res})

    @action(detail=True, methods=["post"])
    def undo(self, request, pk=None):
        inv = self.get_object()
        sc, _ = ops.undo_last_scan(inventory=inv, user=request.user)
        return self._detail(inv, extra={"message": f"Se deshizo la lectura #{sc.seq}."})

    @action(detail=True, methods=["post"], url_path=r"scans/(?P<scan_id>\d+)/delete")
    def delete_scan(self, request, pk=None, scan_id=None):
        inv = self.get_object()
        sc, _ = ops.delete_scan(inventory=inv, user=request.user, scan_id=scan_id)
        audit("inventory_scan_deleted", request=request, obj=inv, entity="physicalinventory",
              changes={"lectura": sc.seq, "codigo": sc.raw_code})
        return self._detail(inv)

    @action(detail=True, methods=["post"], url_path=r"items/(?P<item_id>\d+)/delete")
    def delete_item(self, request, pk=None, item_id=None):
        inv = self.get_object()
        ops.delete_item(inventory=inv, user=request.user, item_id=item_id)
        return self._detail(inv)

    @action(detail=True, methods=["get"])
    def scans(self, request, pk=None):
        inv = self.get_object()
        qs = inv.scans.select_related("user", "product", "item__location", "item__lot").order_by("-seq")[:500]
        return Response(CountScanSerializer(qs, many=True).data)

    @action(detail=True, methods=["post"], url_path="add-item")
    def add_item(self, request, pk=None):
        d = request.data
        lot = Lot.objects.filter(pk=d.get("lot")).select_related("product").first() if d.get("lot") else None
        product = Product.objects.filter(pk=d.get("product")).first() if d.get("product") else None
        location = Location.objects.filter(pk=d.get("location")).first()
        if location is None or (lot is None and product is None):
            raise BusinessError("Indique el producto o lote y una ubicación válida.")
        inv = self.get_object()
        item = ops.add_inventory_item(inventory=inv, user=request.user, lot=lot, location=location, product=product,
                                      lot_number=d.get("lot_number") or "", expiry_date=d.get("expiry_date") or None,
                                      notes=d.get("notes") or "")
        if d.get("quantity") not in (None, ""):
            ops.record_count(item=item, user=request.user, quantity=d.get("quantity"))
        audit("inventory_unexpected_item", request=request, obj=inv, entity="physicalinventory",
              changes={"item": f"{item.product.name} · {item.lot_label} · {location.code}"})
        return self._detail(inv)

    @action(detail=True, methods=["post"])
    def notes(self, request, pk=None):
        inv = self.get_object()
        if inv.status != PhysicalInventory.Status.IN_PROGRESS:
            raise BusinessError("El inventario ya no está en curso.")
        inv.notes = str(request.data.get("notes") or "")
        inv.save(update_fields=["notes"])
        return self._detail(inv)

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        inv = self.get_object()
        if self._hide(inv):
            raise BusinessError("Conteo ciego: el resumen con diferencias se habilita al finalizar el conteo.")
        rows = ops.summary(inv)
        tally = {}
        for r in rows:
            tally[r["status"]] = tally.get(r["status"], 0) + 1
        return Response({"rows": rows, "tally": tally,
                         "concurrent": sum(1 for r in rows if r["moved_during_count"])})

    @action(detail=True, methods=["get"])
    def export(self, request, pk=None):
        from apps.reports import export as rexport

        inv = self.get_object()
        head, rows = ops.export_rows(inv, show_expected=not self._hide(inv))
        meta = [("Inventario", inv.number), ("Alcance", inv.get_scope_display()),
                ("Sección", inv.section.name if inv.section_id else "Todas"), ("Estado", inv.get_status_display()),
                ("Creado por", inv.created_by.username), ("Fecha", timezone.localtime(inv.created_at).strftime("%d-%m-%Y %H:%M"))]
        title = f"Inventario físico {inv.number}"
        if request.query_params.get("format_type", request.query_params.get("type")) == "pdf":
            data, ctype, ext = rexport.to_pdf(title, head, rows, meta, user=request.user, signatures=True), \
                "application/pdf", "pdf"
        else:
            data, ctype, ext = rexport.to_xlsx(title, head, rows, meta), \
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
        resp = HttpResponse(data, content_type=ctype)
        resp["Content-Disposition"] = f'attachment; filename="{inv.number}.{ext}"'
        return resp

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        inv = ops.submit_inventory(inventory=self.get_object(), user=request.user,
                                   uncounted=request.data.get("uncounted") or "error")
        audit("inventory_submitted", request=request, obj=inv, entity="physicalinventory")
        return self._detail(inv)

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self._detail(ops.reopen_inventory(inventory=self.get_object(), user=request.user))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        inv = ops.cancel_inventory(inventory=self.get_object(), user=request.user)
        audit("inventory_cancelled", request=request, obj=inv, entity="physicalinventory")
        return self._detail(inv)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        inv, adjusted = ops.approve_inventory(inventory=self.get_object(), user=request.user,
                                              decisions=request.data.get("decisions") or None)
        audit("inventory_approved", request=request, obj=inv, entity="physicalinventory",
              detail=f"{adjusted} ajuste(s) generado(s)")
        return self._detail(inv)


# --------------------------------------------------------------------------- reactivos abiertos


class UsageSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = OpenedReagentUsage
        fields = ["id", "amount", "remaining_after", "username", "notes", "created_at"]


class OpenedReagentSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    opened_by_name = serializers.CharField(source="opened_by.username", read_only=True)
    effective_expiry = serializers.DateField(read_only=True)
    days_to_expiry = serializers.IntegerField(read_only=True)
    is_expired = serializers.BooleanField(read_only=True)
    usages = UsageSerializer(many=True, read_only=True)
    lot_status = serializers.CharField(source="lot.quality_status", read_only=True)
    lot_status_label = serializers.CharField(source="lot.get_quality_status_display", read_only=True)

    class Meta:
        model = OpenedReagent
        fields = ["id", "code", "product", "product_name", "lot", "lot_number", "section", "section_name",
                  "location", "location_code", "opened_at", "reconstituted_at", "amount_unit", "initial_amount",
                  "remaining_amount", "status", "status_label", "opened_by_name", "effective_expiry",
                  "days_to_expiry", "is_expired", "closed_at", "notes", "usages", "lot_status", "lot_status_label"]


class OpenInput(serializers.Serializer):
    consumer_section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True), required=False)
    lot = serializers.PrimaryKeyRelatedField(queryset=Lot.objects.select_related("product"))
    location = serializers.PrimaryKeyRelatedField(queryset=Location.objects.select_related("section"))
    reason = serializers.PrimaryKeyRelatedField(queryset=OptionItem.objects.select_related("option_list"))
    initial_amount = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, allow_null=True)
    amount_unit = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    opened_at = serializers.DateField(required=False, allow_null=True)
    reconstituted_at = serializers.DateField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    confirm_fefo = serializers.BooleanField(required=False, default=False)
    justification = serializers.CharField(required=False, allow_blank=True, default="")


class OpenedReagentViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = OpenedReagentSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "create": "opened.use", "use": "opened.use",
                "close": "opened.use", "reconstitute": "opened.use"}
    filterset_fields = ["status", "section", "product", "lot"]
    search_fields = ["code", "product__name", "lot__lot_number"]

    def get_queryset(self):
        return scoped(OpenedReagent.objects.select_related("product", "lot", "section", "location", "opened_by")
                      .prefetch_related("usages__user"), self.request.user)

    def _one(self, opened, status=200):
        return Response(self.get_serializer(self.get_queryset().get(pk=opened.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        ser = OpenInput(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._one(ops.open_reagent(user=request.user, **ser.validated_data), 201)

    @action(detail=True, methods=["post"])
    def use(self, request, pk=None):
        opened = self.get_object()
        try:
            amount = serializers.DecimalField(max_digits=14, decimal_places=3).to_internal_value(
                request.data.get("amount"))
        except serializers.ValidationError:
            raise BusinessError("Cantidad no válida.")
        ops.use_opened_reagent(opened=opened, user=request.user, amount=amount,
                               notes=str(request.data.get("notes", "")))
        return self._one(opened)

    @action(detail=True, methods=["post"])
    def reconstitute(self, request, pk=None):
        opened = self.get_object()
        if opened.status != OpenedReagent.Status.IN_USE or opened.reconstituted_at:
            raise BusinessError("El reactivo no admite registrar una reconstitución.")
        try:
            date = serializers.DateField().to_internal_value(request.data.get("date") or str(timezone.localdate()))
        except serializers.ValidationError:
            raise BusinessError("Fecha no válida.")
        if date < opened.opened_at or date > timezone.localdate():
            raise BusinessError("La fecha de reconstitución debe estar entre la apertura y hoy.")
        opened.reconstituted_at = date
        opened.save(update_fields=["reconstituted_at"])
        audit("opened_reagent_reconstituted", request=request, obj=opened, changes={"reconstituted_at": [None, str(date)]})
        return self._one(opened)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        opened = ops.close_opened_reagent(opened=self.get_object(), user=request.user,
                                          status=request.data.get("status"), notes=str(request.data.get("notes", "")),
                                          request=request)
        return self._one(opened)


# --------------------------------------------------------------------------- notificaciones


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "kind", "severity", "title", "body", "link", "created_at", "read_at"]


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    perm_map = {"list": None, "retrieve": None, "unread_count": None, "read": None, "read_all": None,
                "refresh": None}
    filterset_fields = ["severity", "kind"]

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user)
        if self.request.query_params.get("unread") == "1":
            qs = qs.filter(read_at__isnull=True)
        return qs

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        return Response({"count": self.get_queryset().filter(read_at__isnull=True).count()})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        n = self.get_object()
        if n.read_at is None:
            n.read_at = timezone.now()
            n.save(update_fields=["read_at"])
        return Response(self.get_serializer(n).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        Notification.objects.filter(user=request.user, read_at__isnull=True).update(read_at=timezone.now())
        return Response(status=204)

    @action(detail=False, methods=["post"])
    def refresh(self, request):
        """Recalcula las alertas ahora (además de la ejecución programada cada hora)."""
        return Response({"created": generate_alerts()})


# --------------------------------------------------------------------------- etiquetas


class LabelView(APIView):
    """PDF de etiquetas de lotes (`lots=1,2`) o de ubicaciones (`locations=3,4`)."""

    perm_map = {"GET": "inventory.view"}

    def get(self, request):
        from .models import LabelTemplate

        p = request.query_params
        try:
            tpl = {t.kind: t for t in LabelTemplate.objects.filter(is_active=True, pk=int(p["template"]))} \
                if p.get("template") else {}
            if not tpl:
                tpl = {t.kind: t for t in LabelTemplate.objects.filter(is_active=True, is_default=True)}
            ref = next(iter(tpl.values()), None)
            width = float(p.get("width") or (ref.width_mm if ref else 50))
            height = float(p.get("height") or (ref.height_mm if ref else 25))
            copies = int(p.get("copies", 1))
            lot_ids = [int(x) for x in p.get("lots", "").split(",") if x]
            loc_ids = [int(x) for x in p.get("locations", "").split(",") if x]
        except ValueError:
            raise BusinessError("Parámetros de etiqueta no válidos.")
        if not (20 <= width <= 150 and 12 <= height <= 150 and 1 <= copies <= 50):
            raise BusinessError("Tamaño (20–150 × 12–150 mm) o número de copias (1–50) fuera de rango.")
        user = request.user
        ids = user.section_ids()
        lots = Lot.objects.filter(pk__in=lot_ids).select_related("product", "supplier")
        if ids is not None:
            lots = lots.filter(pk__in=StockBalance.objects.filter(R.stock_scope_q(user)).values("lot_id"))
        locations = scoped(Location.objects.filter(pk__in=loc_ids).select_related("section", "parent"), user)
        lot_tpl, loc_tpl = tpl.get("lot"), tpl.get("location")
        data = [labels.lot_label_data(lot, lot_tpl.fields if lot_tpl else None) for lot in lots] + \
               [labels.location_label_data(loc, loc_tpl.fields if loc_tpl else None) for loc in locations]
        if not data:
            raise BusinessError("No hay etiquetas para generar.")
        if len(data) * copies > 500:
            raise BusinessError("Máximo 500 etiquetas por documento.")
        style = {"show_qr": ref.show_qr, "show_barcode": ref.show_barcode, "font_size": ref.font_size,
                 "header": ref.header} if ref else None
        sheet = p.get("sheet") == "1" if "sheet" in p else bool(ref and ref.sheet)
        pdf = labels.render(data, width_mm=width, height_mm=height, copies=copies, sheet=sheet, style=style)
        audit("labels_printed", request=request, entity="label", detail=f"{len(data) * copies} etiqueta(s)")
        response = HttpResponse(pdf, content_type="application/pdf")
        response["Content-Disposition"] = 'inline; filename="etiquetas.pdf"'
        return response


# --------------------------------------------------------------------------- evaluación de lotes


class EvaluationSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "evaluation"
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    product_name = serializers.CharField(source="lot.product.name", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True)
    lot_code = serializers.CharField(source="lot.internal_code", read_only=True)
    reference_lot_number = serializers.CharField(source="reference_lot.lot_number", read_only=True, default=None)
    evaluator_name = serializers.CharField(source="evaluator.username", read_only=True)
    reviewed_by_name = serializers.CharField(source="reviewed_by.username", read_only=True, default=None)
    form_name = serializers.CharField(source="form.name", read_only=True, default=None)
    results = serializers.SerializerMethodField()

    class Meta:
        model = QualityEvaluation
        fields = ["custom", "id", "number", "lot", "product_name", "lot_number", "lot_code", "status", "status_label",
                  "evaluated_at", "evaluator_name", "methodology", "reference_lot", "reference_lot_number",
                  "expected_results", "obtained_results", "acceptance_criteria", "conclusion", "notes",
                  "reviewed_by_name", "reviewed_at", "review_notes", "created_at", "form", "form_name", "criteria",
                  "answers", "results", "auto_result"]
        read_only_fields = ["number", "status", "reviewed_at", "review_notes", "created_at", "criteria", "auto_result"]

    def get_results(self, obj):
        try:
            return ops.evaluate_answers(obj.criteria, obj.answers)[1]
        except BusinessError:
            return {}

    def validate_answers(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("Formato no válido.")
        return value


class EvaluationFormSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True, default=None)
    category_name = serializers.CharField(source="category.__str__", read_only=True, default=None)

    class Meta:
        from .models import EvaluationForm

        model = EvaluationForm
        fields = ["id", "name", "product", "product_name", "category", "category_name", "methodology",
                  "acceptance_criteria", "criteria", "is_active"]

    def validate_criteria(self, value):
        try:
            return ops.validate_criteria(value)
        except BusinessError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        if attrs.get("product") and attrs.get("category"):
            raise serializers.ValidationError("Asocie el formulario a un producto o a una categoría, no a ambos.")
        return attrs


class EvaluationFormViewSet(viewsets.ModelViewSet):
    serializer_class = EvaluationFormSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "create": "lots.release",
                "update": "lots.release", "partial_update": "lots.release", "destroy": "lots.release"}
    filterset_fields = ["product", "category", "is_active"]

    def get_queryset(self):
        from .models import EvaluationForm

        return EvaluationForm.objects.select_related("product", "category")

    def perform_create(self, serializer):
        serializer.save()
        audit("create", request=self.request, obj=serializer.instance, entity="evaluationform")

    def perform_update(self, serializer):
        serializer.save()
        audit("update", request=self.request, obj=serializer.instance, entity="evaluationform")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="evaluationform", detail=instance.name)
        instance.delete()


class QualityEvaluationViewSet(mixins.CreateModelMixin, mixins.UpdateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = EvaluationSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "create": "lots.evaluate",
                "partial_update": "lots.evaluate", "submit": "lots.evaluate", "approve": "lots.release",
                "reject": "lots.release", "pdf": "inventory.view"}
    filterset_fields = ["status", "lot", "lot__product"]
    search_fields = ["number", "lot__lot_number", "lot__product__name"]

    def get_queryset(self):
        qs = QualityEvaluation.objects.select_related("lot__product", "reference_lot", "evaluator", "reviewed_by")
        ids = self.request.user.section_ids()
        if ids is not None:
            qs = qs.filter(lot__in=StockBalance.objects.filter(R.stock_scope_q(self.request.user)).values("lot_id"))
        return qs

    def _one(self, evaluation, name, status=200):
        audit(f"evaluation_{name}", request=self.request, obj=evaluation, entity="qualityevaluation")
        return Response(self.get_serializer(self.get_queryset().get(pk=evaluation.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        return self._one(ops.start_evaluation(user=request.user, lot=data.pop("lot"), request=request, **data),
                         "started", 201)

    def partial_update(self, request, *args, **kwargs):
        evaluation = self.get_object()
        ser = self.get_serializer(evaluation, data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        data.pop("lot", None)
        return self._one(ops.update_evaluation(evaluation=evaluation, user=request.user, **data), "updated")

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._one(ops.submit_evaluation(evaluation=self.get_object(), user=request.user), "submitted")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._one(ops.review_evaluation(evaluation=self.get_object(), user=request.user, approve=True,
                                               notes=str(request.data.get("notes", "")), request=request), "approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._one(ops.review_evaluation(evaluation=self.get_object(), user=request.user, approve=False,
                                               notes=str(request.data.get("notes", "")), request=request), "rejected")

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        e = self.get_object()
        lot, d = e.lot, lambda x: x.strftime("%d-%m-%Y") if x else ""  # noqa: E731
        story = [
            pdf.field_grid([
                ("Producto", lot.product.name), ("Código interno", lot.product.internal_code),
                ("Lote evaluado", lot.lot_number), ("Identificador de lote", lot.internal_code),
                ("Vencimiento", d(lot.expiry_date)), ("Recepción", d(lot.received_at)),
                ("Lote de referencia", e.reference_lot.lot_number if e.reference_lot else ""),
                ("Metodología", e.methodology), ("Fecha de evaluación", d(e.evaluated_at)),
                ("Responsable", e.evaluator.get_full_name() or e.evaluator.username),
            ]),
        ]
        if e.criteria:
            _, results, overall = ops.evaluate_answers(e.criteria, e.answers)
            label = {"pass": "Cumple", "fail": "No cumple"}

            def fmt_value(c):
                v = (e.answers or {}).get(c["key"])
                if v in (None, ""):
                    return "—"
                if c["type"] == "bool":
                    return "Sí" if v is True or str(v).lower() in ("true", "1", "sí", "si") else "No"
                return f"{v} {c.get('unit') or ''}".strip()

            def rng(c):
                if c["type"] == "number" and (c.get("min") not in (None, "") or c.get("max") not in (None, "")):
                    return f"{c.get('min') if c.get('min') not in (None, '') else '…'} – {c.get('max') if c.get('max') not in (None, '') else '…'}"
                if c["type"] == "choice" and c.get("accept"):
                    return ", ".join(c["accept"])
                return "Sí" if c["type"] == "bool" else ""

            story += [pdf.Paragraph(f"Criterios del formulario «{e.form.name if e.form else ''}»", pdf.H2),
                      pdf.data_table(["Criterio", "Resultado", "Aceptación", "Evaluación"],
                                     [[c["label"], fmt_value(c), rng(c), label.get(results.get(c["key"]), "—")]
                                      for c in e.criteria], col_widths=[60 * pdf.mm, 45 * pdf.mm, 40 * pdf.mm, 30 * pdf.mm])]
            if overall:
                story.append(pdf.p(f"Resultado automático: {label[overall]} todos los criterios con límites."
                                   if overall == "pass" else "Resultado automático: al menos un criterio no cumple."))
        for title, text in (("Criterios de aceptación", e.acceptance_criteria), ("Resultados esperados", e.expected_results),
                            ("Resultados obtenidos", e.obtained_results), ("Conclusión", e.conclusion),
                            ("Observaciones", e.notes)):
            if text:
                story += [pdf.Paragraph(title, pdf.H2), pdf.p(text)]
        story += [pdf.Paragraph("Resolución", pdf.H2), pdf.field_grid([
            ("Estado", e.get_status_display()),
            ("Revisó", (e.reviewed_by.get_full_name() or e.reviewed_by.username) if e.reviewed_by else ""),
            ("Fecha de resolución", timezone.localtime(e.reviewed_at).strftime("%d-%m-%Y %H:%M") if e.reviewed_at else ""),
            ("Observaciones de la revisión", e.review_notes),
        ]), pdf.signatures("Responsable de la evaluación", "Supervisor que autoriza")]
        data = pdf.build(f"Evaluación y liberación de lote {e.number}", story, user=request.user)
        audit("export", request=request, obj=e, entity="qualityevaluation", detail="PDF de evaluación de lote")
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{e.number}.pdf"'
        return response


class CountScheduleSerializer(serializers.ModelSerializer):
    section_name = serializers.CharField(source="section.name", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True, default=None)
    category_name = serializers.CharField(source="category.__str__", read_only=True, default=None)
    last_inventory_number = serializers.CharField(source="last_inventory.number", read_only=True, default=None)
    last_inventory_status = serializers.CharField(source="last_inventory.get_status_display", read_only=True, default=None)

    class Meta:
        from .models import CountSchedule

        model = CountSchedule
        fields = ["id", "name", "section", "section_name", "location", "location_code", "category", "category_name",
                  "blind", "interval_days", "next_date", "is_active", "last_inventory", "last_inventory_number",
                  "last_inventory_status", "created_at"]
        read_only_fields = ["last_inventory", "created_at"]

    def validate(self, attrs):
        section = attrs.get("section") or getattr(self.instance, "section", None)
        location = attrs.get("location", getattr(self.instance, "location", None))
        if location is not None and not R.location_rules(location).allows_section(section.id):
            raise serializers.ValidationError({"location": "La ubicación no pertenece a la sección."})
        allowed = self.context["request"].user.section_ids()
        if allowed is not None and section.id not in allowed:
            raise serializers.ValidationError({"section": "No tiene acceso a esta sección."})
        return attrs


class CountScheduleViewSet(viewsets.ModelViewSet):
    serializer_class = CountScheduleSerializer
    perm_map = {"list": "counts.view", "retrieve": "counts.view", "create": "counts.approve",
                "update": "counts.approve", "partial_update": "counts.approve", "destroy": "counts.approve"}

    def get_queryset(self):
        from .models import CountSchedule

        return scoped(CountSchedule.objects.select_related("section", "location", "category", "last_inventory"),
                      self.request.user)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)
        audit("create", request=self.request, obj=serializer.instance, entity="countschedule")

    def perform_update(self, serializer):
        serializer.save()
        audit("update", request=self.request, obj=serializer.instance, entity="countschedule")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="countschedule", detail=instance.name)
        instance.delete()


class LabelTemplateSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        from .models import LabelTemplate

        model = LabelTemplate
        fields = ["id", "name", "kind", "kind_label", "width_mm", "height_mm", "sheet", "show_qr", "show_barcode",
                  "fields", "font_size", "header", "is_default", "is_active"]

    def validate(self, attrs):
        from .models import LabelTemplate

        kind = attrs.get("kind") or getattr(self.instance, "kind", "lot")
        from .labels import label_custom_options
        allowed = {k for k, _ in (LabelTemplate.LOT_FIELDS if kind == "lot" else LabelTemplate.LOCATION_FIELDS)}
        allowed |= {k for k, _ in label_custom_options(kind)}
        fields = attrs.get("fields", getattr(self.instance, "fields", []))
        if not isinstance(fields, list) or any(f not in allowed for f in fields):
            raise serializers.ValidationError({"fields": "Datos no válidos para este tipo de etiqueta."})
        w, h = attrs.get("width_mm", getattr(self.instance, "width_mm", 50)), attrs.get("height_mm", getattr(self.instance, "height_mm", 25))
        if not (20 <= w <= 150 and 12 <= h <= 150):
            raise serializers.ValidationError("Tamaño fuera de rango (20–150 × 12–150 mm).")
        font = attrs.get("font_size")
        if font is not None and not (4 <= font <= 24):
            raise serializers.ValidationError({"font_size": "Entre 4 y 24 pt."})
        return attrs


class LabelTemplateViewSet(viewsets.ModelViewSet):
    serializer_class = LabelTemplateSerializer
    perm_map = {"list": "inventory.view", "retrieve": "inventory.view", "create": "catalogs.manage",
                "update": "catalogs.manage", "partial_update": "catalogs.manage", "destroy": "catalogs.manage",
                "fields_catalog": "inventory.view"}
    filterset_fields = ["kind", "is_active"]

    def get_queryset(self):
        from .models import LabelTemplate

        return LabelTemplate.objects.all()

    def _default(self, obj):
        if obj.is_default:
            type(obj).objects.filter(kind=obj.kind, is_default=True).exclude(pk=obj.pk).update(is_default=False)

    def perform_create(self, serializer):
        self._default(serializer.save())
        audit("create", request=self.request, obj=serializer.instance, entity="labeltemplate")

    def perform_update(self, serializer):
        self._default(serializer.save())
        audit("update", request=self.request, obj=serializer.instance, entity="labeltemplate")

    def perform_destroy(self, instance):
        audit("delete", request=self.request, obj=instance, entity="labeltemplate", detail=instance.name)
        instance.delete()

    @action(detail=False, methods=["get"], url_path="fields")
    def fields_catalog(self, request):
        from .models import LabelTemplate

        from .labels import label_custom_options
        return Response({"lot": [{"value": k, "label": l} for k, l in LabelTemplate.LOT_FIELDS + label_custom_options("lot")],
                         "location": [{"value": k, "label": l}
                                      for k, l in LabelTemplate.LOCATION_FIELDS + label_custom_options("location")]})

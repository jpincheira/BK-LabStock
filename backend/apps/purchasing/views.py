from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, Supplier
from apps.core import mailer, pdf
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.core.models import Section, SystemSetting

from . import services
from .models import PurchaseOrder, PurchaseOrderItem, PurchaseRequest, PurchaseRequestItem
from apps.custom.fields import CustomFieldsMixin


def money(value, currency):
    if value is None:
        return "—"
    decimals = 0 if currency == "CLP" else 2
    text = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{currency} {text}"


class RequestItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    order_number = serializers.CharField(source="order_item.order.number", read_only=True, default=None)

    class Meta:
        model = PurchaseRequestItem
        fields = ["id", "product", "product_name", "product_code", "quantity", "notes", "order_number"]


class RequestSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "purchase_request"
    items = RequestItemSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True)
    requested_by_name = serializers.CharField(source="requested_by.username", read_only=True)
    resolved_by_name = serializers.CharField(source="resolved_by.username", read_only=True, default=None)

    class Meta:
        model = PurchaseRequest
        fields = ["custom", "id", "number", "section", "section_name", "status", "status_label", "notes", "resolution_notes",
                  "requested_by_name", "resolved_by_name", "created_at", "resolved_at", "items"]


class RequestItemInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    notes = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")


class RequestInput(serializers.Serializer):
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.filter(is_active=True))
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = RequestItemInput(many=True, allow_empty=False)


class PurchaseRequestViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = RequestSerializer
    perm_map = {"list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.request",
                "approve": "purchasing.approve", "reject": "purchasing.approve", "cancel": "purchasing.request"}
    filterset_fields = ["status", "section"]
    search_fields = ["number", "items__product__name"]

    def get_queryset(self):
        qs = PurchaseRequest.objects.select_related("section", "requested_by", "resolved_by").prefetch_related(
            "items__product", "items__order_item__order")
        user = self.request.user
        ids = user.section_ids()
        # Compras y aprobadores consolidan solicitudes de todas las secciones.
        if ids is not None and not (user.has_code("purchasing.manage") or user.has_code("purchasing.approve")):
            qs = qs.filter(section_id__in=ids)
        return qs.distinct()

    def _done(self, obj, name, status=200):
        audit(f"purchase_request_{name}", request=self.request, obj=obj, entity="purchaserequest")
        return Response(self.get_serializer(self.get_queryset().get(pk=obj.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        ser = RequestInput(data=request.data)
        ser.is_valid(raise_exception=True)
        return self._done(services.create_request(user=request.user, **ser.validated_data), "created", 201)

    def _resolve(self, status):
        return self._done(services.resolve_request(request=self.get_object(), user=self.request.user, status=status,
                                                   notes=str(self.request.data.get("notes", ""))), status)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._resolve("approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._resolve("rejected")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._resolve("cancelled")


class SuggestionsView(APIView):
    perm_map = {"GET": "purchasing.request"}

    def get(self, request):
        return Response(services.suggestions())


class OrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    has_expiry = serializers.BooleanField(source="product.has_expiry", read_only=True)
    pending_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = ["id", "product", "product_name", "product_code", "has_expiry", "quantity", "unit_price",
                  "received_quantity", "pending_quantity"]


class OrderSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "purchase_order"
    items = OrderItemSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True)
    supplier_email = serializers.CharField(source="supplier.email", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    total = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    is_late = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["custom", "id", "number", "supplier", "supplier_name", "supplier_email", "section", "section_name", "status",
                  "status_label", "currency", "expected_date", "quotation_reference", "notes", "created_by_name", "approved_by_name",
                  "created_at", "approved_at", "sent_at", "closed_at", "total", "is_late", "items"]

    def get_is_late(self, obj):
        return bool(obj.expected_date and obj.status in PurchaseOrder.RECEIVABLE
                    and obj.expected_date < timezone.localdate())


class OrderItemInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)


class OrderInput(serializers.Serializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.all())
    section = serializers.PrimaryKeyRelatedField(queryset=Section.objects.all(), required=False, allow_null=True)
    currency = serializers.ChoiceField(choices=["CLP", "USD", "EUR"], required=False, default="CLP")
    expected_date = serializers.DateField(required=False, allow_null=True)
    quotation_reference = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = OrderItemInput(many=True, required=False, default=list)
    request_items = serializers.PrimaryKeyRelatedField(queryset=PurchaseRequestItem.objects.all(), many=True,
                                                       required=False, default=list)


class PurchaseOrderViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    perm_map = {"list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.manage",
                "transition": "purchasing.view", "pdf": "purchasing.view", "email": "purchasing.manage", "receivable": "receipts.create"}
    filterset_fields = ["status", "supplier", "section"]
    search_fields = ["number", "supplier__legal_name", "supplier__trade_name", "items__product__name"]

    def get_queryset(self):
        return PurchaseOrder.objects.select_related("supplier", "section", "created_by", "approved_by") \
            .prefetch_related("items__product").distinct()

    def create(self, request, *args, **kwargs):
        ser = OrderInput(data=request.data)
        ser.is_valid(raise_exception=True)
        order = services.create_order(user=request.user, **ser.validated_data)
        audit("purchase_order_created", request=request, obj=order, entity="purchaseorder")
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data, status=201)

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        """Acciones: submit, approve, return_to_draft, mark_sent, confirm, cancel (cada una valida su permiso)."""
        name = str(request.data.get("action", ""))
        order = services.transition_order(order=self.get_object(), user=request.user, action=name)
        audit(f"purchase_order_{name}", request=request, obj=order, entity="purchaseorder")
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data)

    @action(detail=False, methods=["get"])
    def receivable(self, request):
        """Órdenes que admiten recepción (para el formulario de ingresos)."""
        qs = self.get_queryset().filter(status__in=PurchaseOrder.RECEIVABLE)
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=True, methods=["get"])
    def pdf(self, request, pk=None):
        order = self.get_object()
        data = order_pdf(order, request.user)
        audit("export", request=request, obj=order, entity="purchaseorder", detail="PDF de orden de compra")
        response = HttpResponse(data, content_type="application/pdf")
        response["Content-Disposition"] = f'inline; filename="{order.number}.pdf"'
        return response

    @action(detail=True, methods=["post"])
    def email(self, request, pk=None):
        """Envía la orden en PDF al proveedor (u otros destinatarios). Opcionalmente la marca como enviada."""
        order = self.get_object()
        if order.status not in (PurchaseOrder.Status.APPROVED, PurchaseOrder.Status.SENT,
                                PurchaseOrder.Status.CONFIRMED, PurchaseOrder.Status.PARTIALLY_RECEIVED):
            raise BusinessError("Solo se envían órdenes aprobadas.")
        to = request.data.get("to") or order.supplier.email
        if not to:
            raise BusinessError("El proveedor no tiene correo registrado. Indique el destinatario.")
        app = SystemSetting.get("app_name") or "LabStock Manager"
        lab = SystemSetting.get("lab_name") or app
        message = str(request.data.get("message") or "").strip() or (
            f"Estimados {order.supplier.trade_name or order.supplier.legal_name}:\n\n"
            f"Adjuntamos la orden de compra {order.number} de {lab}.\n"
            "Les agradeceremos confirmar su recepción y la fecha estimada de entrega.\n\nSaludos cordiales.")
        signer = request.user.get_full_name() or request.user.username
        try:
            entry = mailer.send(kind="purchase_order", to=to, user=request.user,
                                subject=f"Orden de compra {order.number} — {lab}",
                                body=f"{message}\n\n{signer}\n{lab}",
                                attachments=[(f"{order.number}.pdf", order_pdf(order, request.user), "application/pdf")])
        except mailer.MailError as exc:
            raise BusinessError(str(exc))
        audit("purchase_order_emailed", request=request, obj=order, entity="purchaseorder", detail=f"Para: {entry.to}")
        if request.data.get("mark_sent") and order.status == PurchaseOrder.Status.APPROVED:
            order = services.transition_order(order=order, user=request.user, action="mark_sent")
            audit("purchase_order_mark_sent", request=request, obj=order, entity="purchaseorder")
        return Response({**self.get_serializer(self.get_queryset().get(pk=order.pk)).data, "emailed_to": entry.to})


def order_pdf(order, user):
    show_prices = user.has_code("products.view_prices")
    s = order.supplier
    story = [
        pdf.field_grid([
            ("Proveedor", s.legal_name), ("RUT", s.tax_id), ("Contacto", s.contact_name), ("Correo", s.email),
            ("Estado", order.get_status_display()), ("Entrega estimada",
                                                     order.expected_date.strftime("%d-%m-%Y") if order.expected_date else ""),
            ("Sección de destino", order.section.name if order.section else "Varias"),
            ("Cotización", order.quotation_reference),
        ]),
        pdf.Paragraph("Detalle", pdf.H2),
    ]
    header = ["Código", "Producto", "Referencia", "Cantidad"] + (["Precio unit.", "Subtotal"] if show_prices else [])
    rows = []
    for i in order.items.all():
        row = [i.product.internal_code, i.product.name, i.product.catalog_number, f"{i.quantity.normalize():f}"]
        if show_prices:
            row += [money(i.unit_price, order.currency),
                    money(i.quantity * i.unit_price if i.unit_price is not None else None, order.currency)]
        rows.append(row)
    widths = [22, 62, 28, 18, 22, 22] if show_prices else [25, 95, 34, 20]
    story.append(pdf.data_table(header, rows, col_widths=[w * pdf.mm for w in widths]))
    if show_prices:
        story += [pdf.Spacer(1, 6), pdf.p(f"Total: {money(order.total, order.currency)}")]
    if order.notes:
        story += [pdf.Paragraph("Observaciones", pdf.H2), pdf.p(order.notes)]
    story.append(pdf.signatures("Solicitado por", "Aprobado por"))
    return pdf.build(f"Orden de compra {order.number}", story, user=user)

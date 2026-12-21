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
from .models import PurchaseOrder, PurchaseOrderItem, PurchaseRequestItem
from apps.custom.fields import CustomFieldsMixin


def money(value, currency):
    if value is None:
        return "—"
    decimals = 0 if currency == "CLP" else 2
    text = f"{value:,.{decimals}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{currency} {text}"


class SuggestionsView(APIView):
    perm_map = {"GET": "purchasing.request"}

    def get(self, request):
        return Response(services.suggestions())


class OrderItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    requests = serializers.SerializerMethodField()
    product_code = serializers.CharField(source="product.internal_code", read_only=True)
    has_expiry = serializers.BooleanField(source="product.has_expiry", read_only=True)
    pending_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    brand = serializers.CharField(source="product.brand.name", read_only=True, default=None)
    catalog_number = serializers.CharField(source="product.catalog_number", read_only=True, default=None)
    cancelled_by_name = serializers.CharField(source="cancelled_by.username", read_only=True, default=None)

    class Meta:
        model = PurchaseOrderItem
        fields = ["id", "product", "product_name", "product_code", "brand", "catalog_number", "has_expiry", "quantity",
                  "unit_price", "received_quantity", "cancelled_quantity", "cancel_reason", "cancelled_by_name",
                  "cancelled_at", "pending_quantity", "requests"]

    def get_requests(self, obj):
        """Trazabilidad: qué solicitudes cubre esta línea, con qué cantidad y quién aprobó cada solicitud."""
        out = []
        for a in obj.allocations.all():
            req = a.request_item.request
            out.append({"request": req.id, "number": req.number, "section": req.section.name, "quantity": a.quantity,
                        "received": a.received_quantity, "cancelled": a.cancelled_quantity,
                        "approved_by": (req.resolved_by.get_full_name() or req.resolved_by.username)
                        if req.resolved_by_id else None, "approved_at": req.resolved_at,
                        "request_status": req.status, "request_status_label": req.get_status_display()})
        return out


class OrderSerializer(CustomFieldsMixin, serializers.ModelSerializer):
    custom_entity = "purchase_order"
    items = OrderItemSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    supplier_name = serializers.CharField(source="supplier.__str__", read_only=True)
    supplier_email = serializers.CharField(source="supplier.email", read_only=True)
    section_name = serializers.CharField(source="section.name", read_only=True, default=None)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default=None)
    issued_by_name = serializers.CharField(source="issued_by.username", read_only=True, default=None)
    sent_by_name = serializers.CharField(source="sent_by.username", read_only=True, default=None)
    total = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    is_late = serializers.SerializerMethodField()
    origin = serializers.SerializerMethodField()
    has_pending = serializers.BooleanField(read_only=True)
    last_receipt_at = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["custom", "id", "number", "supplier", "supplier_name", "supplier_email", "section", "section_name", "status",
                  "status_label", "currency", "expected_date", "quotation_reference", "notes", "created_by_name", "approved_by_name",
                  "created_at", "approved_at", "sent_at", "closed_at", "total", "is_late", "items",
                  "issued_by_name", "issued_at", "sent_by_name", "authorization_reasons", "cancel_reason", "origin",
                  "has_pending", "last_receipt_at"]

    def get_origin(self, obj):
        """request: generada desde solicitudes aprobadas; direct: sin solicitud."""
        return "request" if any(i.allocations.all() for i in obj.items.all()) else "direct"

    def get_last_receipt_at(self, obj):
        r = obj.receipts.filter(annulled_at__isnull=True).order_by("-received_at", "-id").first()
        return r.received_at if r else None

    def get_is_late(self, obj):
        return bool(obj.expected_date and obj.status in PurchaseOrder.RECEIVABLE
                    and obj.expected_date < timezone.localdate())


class OrderItemInput(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.filter(is_active=True))
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3)
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)


class RequestLineInput(serializers.Serializer):
    request_item = serializers.PrimaryKeyRelatedField(queryset=PurchaseRequestItem.objects.all())
    quantity = serializers.DecimalField(max_digits=14, decimal_places=3, required=False, allow_null=True)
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
    request_lines = RequestLineInput(many=True, required=False, default=list)
    # Emitir al crear (por omisión: sí cuando proviene de solicitudes aprobadas).
    issue = serializers.BooleanField(required=False, allow_null=True, default=None)


class PurchaseOrderViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = OrderSerializer
    perm_map = {"list": "purchasing.view", "retrieve": "purchasing.view", "create": "purchasing.manage",
                "transition": "purchasing.view", "pdf": "purchasing.view", "email": "purchasing.manage",
                "receivable": "receipts.create", "update_items": "purchasing.manage",
                "cancel_pending": "purchasing.manage", "notify_pending": "purchasing.notify_suppliers",
                "communications": "purchasing.view", "receptions": "purchasing.view"}
    filterset_fields = ["status", "supplier", "section"]
    search_fields = ["number", "supplier__legal_name", "supplier__trade_name", "items__product__name"]

    def get_queryset(self):
        qs = PurchaseOrder.objects.all()
        if self.action == "list" and self.request.query_params.get("late") == "1":
            qs = qs.filter(status__in=PurchaseOrder.RECEIVABLE, expected_date__lt=timezone.localdate())
        return qs.select_related("supplier", "section", "created_by", "approved_by", "issued_by",
                                                    "sent_by") \
            .prefetch_related("items__product__brand", "items__allocations__request_item__request__section",
                              "items__allocations__request_item__request__resolved_by").distinct()

    def _out(self, order, status=200, **extra):
        return Response({**self.get_serializer(self.get_queryset().get(pk=order.pk)).data, **extra}, status=status)

    def create(self, request, *args, **kwargs):
        ser = OrderInput(data=request.data)
        ser.is_valid(raise_exception=True)
        data = dict(ser.validated_data)
        issue = data.pop("issue", None)
        order = services.create_order(user=request.user, **data)
        audit("purchase_order_created", request=request, obj=order, entity="purchaseorder")
        # 1.5.0: una orden generada desde solicitudes aprobadas queda emitida de inmediato (sin segunda
        # aprobación) salvo que exceda lo aprobado; las directas siguen la autorización configurada.
        if issue if issue is not None else bool(data.get("request_items") or data.get("request_lines")):
            order = services.transition_order(order=order, user=request.user, action="issue")
        return self._out(order, status=201)

    @action(detail=True, methods=["post"])
    def transition(self, request, pk=None):
        """Acciones: issue, approve (autorizar), return_to_draft, mark_sent, cancel. Cada una valida su permiso."""
        name = str(request.data.get("action", ""))
        order = services.transition_order(order=self.get_object(), user=request.user, action=name,
                                          notes=str(request.data.get("notes", "")))
        return self._out(order)

    @action(detail=True, methods=["post"], url_path="update-items")
    def update_items(self, request, pk=None):
        lines = []
        for row in request.data.get("lines") or []:
            item = dict(row)
            if item.get("product") and not item.get("id"):
                item["product"] = Product.objects.get(pk=item["product"], is_active=True)
            lines.append(item)
        order = services.update_order_items(order=self.get_object(), user=request.user, lines=lines,
                                            notes=str(request.data.get("notes", "")))
        return self._out(order)

    @action(detail=True, methods=["post"], url_path="cancel-pending")
    def cancel_pending(self, request, pk=None):
        order = services.cancel_pending(order=self.get_object(), user=request.user, item_id=request.data.get("item"),
                                        quantity=request.data.get("quantity"), reason=str(request.data.get("reason", "")))
        return self._out(order)

    @action(detail=True, methods=["get", "post"], url_path="notify-pending")
    def notify_pending(self, request, pk=None):
        """GET: borrador del aviso de productos pendientes (editable). POST: envía lo revisado por la persona."""
        from . import supplier_notify

        order = self.get_object()
        if request.method == "GET":
            return Response(supplier_notify.preview(order, request.user))
        d = request.data
        comm = supplier_notify.send(order, request.user, to=d.get("to") or "", cc=d.get("cc") or "",
                                    subject=str(d.get("subject", "")), body=str(d.get("body", "")),
                                    attach_pdf=bool(d.get("attach_pdf", True)), force=bool(d.get("force")),
                                    request=request)
        return Response(supplier_notify._comm(comm), status=201)

    @action(detail=True, methods=["get"])
    def communications(self, request, pk=None):
        from . import supplier_notify

        order = self.get_object()
        return Response([supplier_notify._comm(c) for c in order.communications.select_related("sent_by")])

    @action(detail=True, methods=["get"])
    def receptions(self, request, pk=None):
        """Recepciones de la orden (para el detalle y para anularlas)."""
        order = self.get_object()
        return Response([{"id": r.id, "number": r.number, "received_at": r.received_at,
                          "document_number": r.document_number, "received_by": r.received_by.username,
                          "annulled_at": r.annulled_at, "annul_reason": r.annul_reason,
                          "items": [{"product": i.product.name, "lot": i.lot.lot_number, "quantity": i.quantity}
                                    for i in r.items.select_related("product", "lot")]}
                         for r in order.receipts.select_related("received_by").order_by("-created_at")])

    @action(detail=False, methods=["get"])
    def receivable(self, request):
        """Órdenes que admiten recepción (formulario de ingresos). Primero las parcialmente recibidas y luego las
        pendientes; búsqueda por número, proveedor, fecha (AAAA-MM-DD o DD-MM-AAAA) o producto con ?q=."""
        from django.db.models import Case, IntegerField, Q, Value, When

        qs = self.get_queryset().filter(status__in=PurchaseOrder.RECEIVABLE)
        q = str(request.query_params.get("q", "")).strip()
        if q:
            cond = (Q(number__icontains=q) | Q(supplier__legal_name__icontains=q) | Q(supplier__trade_name__icontains=q)
                    | Q(items__product__name__icontains=q) | Q(items__product__internal_code__iexact=q)
                    | Q(items__product__catalog_number__iexact=q))
            import datetime as _dt

            for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    day = _dt.datetime.strptime(q, fmt).date()
                    cond |= Q(created_at__date=day) | Q(issued_at__date=day) | Q(expected_date=day)
                    break
                except ValueError:
                    pass
            qs = qs.filter(cond)
        qs = qs.annotate(prio=Case(When(status=PurchaseOrder.Status.PARTIALLY_RECEIVED, then=Value(0)),
                                   default=Value(1), output_field=IntegerField())).order_by("prio", "-created_at")
        return Response(self.get_serializer(qs[:100], many=True).data)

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
        if order.status not in PurchaseOrder.RECEIVABLE:
            raise BusinessError("Solo se envían órdenes emitidas.")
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
        from .models import SupplierCommunication

        SupplierCommunication.objects.create(order=order, supplier=order.supplier, kind="order", to=entry.to,
                                             subject=entry.subject, body=message, attached_pdf=True,
                                             fingerprint="", sent_by=request.user)
        if request.data.get("mark_sent") and order.status == PurchaseOrder.Status.ISSUED:
            order = services.transition_order(order=order, user=request.user, action="mark_sent")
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
    story.append(pdf.signatures("Emitida por", "Recibido por el proveedor"))
    return pdf.build(f"Orden de compra {order.number}", story, user=user)

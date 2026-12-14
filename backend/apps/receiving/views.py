from django.db.models import ProtectedError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.models import Product, UnitOfMeasure
from apps.core.audit import audit
from apps.core.exceptions import BusinessError
from apps.inventory.models import StockMovement

from . import rules_service, services
from .models import BarcodeFormatRule, ProductCode, ReceptionDraft, ReceptionLine, ScanEvent
from .serializers import (DraftDetailSerializer, DraftHeaderSerializer, DraftSerializer, LineInputSerializer,
                          LineSerializer, LogSerializer, ProductCodeInputSerializer, ProductCodeSerializer,
                          RuleSerializer, RuleVersionSerializer, ScanSerializer)

R = "receipts.create"


class ReceptionDraftViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Borradores de recepción por escaneo. Nada de lo que se hace aquí modifica existencias hasta `confirm`."""

    perm_map = {a: R for a in ("list", "retrieve", "create", "partial_update", "scan", "undo", "clear", "discard",
                               "confirm", "summary", "lines", "line", "adjust", "resolve", "reinterpret", "identify",
                               "pending", "delete_scan", "scans", "log", "voucher", "expected",
                               "authorize_exception")}
    filterset_fields = ["status"]

    def get_queryset(self):
        qs = services.visible_drafts(self.request.user).prefetch_related("receipts")
        if self.action == "list" and self.request.query_params.get("mine") == "1":
            qs = qs.filter(user=self.request.user)
        return qs

    def get_serializer_class(self):
        return DraftSerializer if self.action == "list" else DraftDetailSerializer

    def _detail(self, pk):
        draft = self.get_queryset().get(pk=pk)
        return DraftDetailSerializer(draft, context=self.get_serializer_context()).data

    def create(self, request):
        ser = DraftHeaderSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = {k: v for k, v in ser.validated_data.items() if v is not None or k == "reception_temperature"}
        section = data.get("section")
        if section is not None and not request.user.can_access_section(section.pk):
            raise services.Forbidden("No tiene acceso a la sección indicada.")
        draft = services.create_draft(request.user, **data)
        return Response(self._detail(draft.pk), status=201)

    def partial_update(self, request, pk=None):
        self.get_object()
        ser = DraftHeaderSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        services.update_header(pk, request.user, ser.validated_data)
        return Response(self._detail(pk))

    @action(detail=True, methods=["post"])
    def scan(self, request, pk=None):
        self.get_object()
        res = services.scan(pk, request.user, str(request.data.get("code", "")),
                            client_id=str(request.data.get("client_id", ""))[:64],
                            force_duplicate=bool(request.data.get("force_duplicate")),
                            authorize_serial=bool(request.data.get("authorize_serial")),
                            justification=str(request.data.get("justification", "")))
        line = res["line"]
        if line is not None and line.pk:
            line = ReceptionLine.objects.filter(pk=line.pk).first()
        status = res["status"]
        feedback = services.serialize_scan_feedback(line) if status in ("counted", "replay") else "warning"
        if status == "serial_duplicate":
            feedback = "error"
        out = {
            "status": status, "feedback": feedback, "message": res.get("message", ""),
            "created": res.get("created", False), "can_authorize": res.get("can_authorize", False),
            "scan": ScanSerializer(res["scan"]).data,
            "line": LineSerializer(line).data if line is not None else None,
            "draft": self._detail(pk),
        }
        return Response(out, status=201 if status == "counted" else 200)

    @action(detail=True, methods=["post"])
    def undo(self, request, pk=None):
        self.get_object()
        ev, line = services.undo_last(pk, request.user)
        return Response({"scan": ScanSerializer(ev).data, "line": LineSerializer(line).data if line else None,
                         "draft": self._detail(pk)})

    @action(detail=True, methods=["post"])
    def clear(self, request, pk=None):
        self.get_object()
        services.clear(pk, request.user)
        return Response(self._detail(pk))

    @action(detail=True, methods=["post"])
    def discard(self, request, pk=None):
        self.get_object()
        services.discard(pk, request.user, str(request.data.get("reason", "")))
        return Response(self._detail(pk))

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        return Response(services.summary(self.get_object()))

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        self.get_object()
        draft, replay = services.confirm(pk, request.user, str(request.data.get("confirm_key", ""))[:80],
                                         request=request)
        out = self._detail(draft.pk)
        out["replay"] = replay
        return Response(out, status=200 if replay else 201)

    @action(detail=True, methods=["get"])
    def expected(self, request, pk=None):
        """Productos esperados de la orden de compra con su avance en esta recepción (1.5.0)."""
        return Response(services.expected_products(self.get_object()))

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/authorize-exception")
    def authorize_exception(self, request, pk=None, line_id=None):
        self.get_object()
        services.authorize_exception(pk, line_id, request.user, str(request.data.get("reason", "")))
        return Response(self._detail(pk))

    @action(detail=True, methods=["post"])
    def lines(self, request, pk=None):
        """Agrega una fila manual."""
        self.get_object()
        ser = LineInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        line = services.add_manual_line(pk, request.user, ser.validated_data)
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)}, status=201)

    @action(detail=True, methods=["patch", "delete"], url_path=r"lines/(?P<line_id>\d+)")
    def line(self, request, pk=None, line_id=None):
        self.get_object()
        if request.method == "DELETE":
            services.delete_line(pk, line_id, request.user)
            return Response({"draft": self._detail(pk)})
        ser = LineInputSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        line = services.update_line(pk, line_id, request.user, ser.validated_data)
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/adjust")
    def adjust(self, request, pk=None, line_id=None):
        self.get_object()
        line = services.adjust_quantity(pk, line_id, request.user, request.data.get("delta", 0))
        return Response({"line": LineSerializer(line).data if line else None, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/resolve")
    def resolve(self, request, pk=None, line_id=None):
        self.get_object()
        line = services.resolve(pk, line_id, request.user, int(request.data.get("index", -1)),
                                remember=bool(request.data.get("remember")))
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/reinterpret")
    def reinterpret(self, request, pk=None, line_id=None):
        self.get_object()
        code = request.data.get("code")
        line = services.reinterpret(pk, line_id, request.user, str(code) if code else None)
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/identify")
    def identify(self, request, pk=None, line_id=None):
        self.get_object()
        product = get_object_or_404(Product, pk=request.data.get("product"))
        unit = UnitOfMeasure.objects.filter(pk=request.data.get("unit")).first() if request.data.get("unit") else None
        line = services.identify(pk, line_id, request.user, product, associate=bool(request.data.get("associate")),
                                 kind=str(request.data.get("kind") or "proprietary"),
                                 packaging=str(request.data.get("packaging") or "unit"), unit=unit)
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"lines/(?P<line_id>\d+)/pending")
    def pending(self, request, pk=None, line_id=None):
        self.get_object()
        line = services.mark_pending(pk, line_id, request.user)
        return Response({"line": LineSerializer(line).data, "draft": self._detail(pk)})

    @action(detail=True, methods=["post"], url_path=r"scans/(?P<scan_id>\d+)/delete")
    def delete_scan(self, request, pk=None, scan_id=None):
        self.get_object()
        status = ScanEvent.Status.CANCELLED if request.data.get("cancel") else ScanEvent.Status.DELETED
        services.delete_scan(pk, scan_id, request.user, status=status)
        return Response({"draft": self._detail(pk)})

    @action(detail=True, methods=["get"])
    def scans(self, request, pk=None):
        draft = self.get_object()
        qs = draft.scans.select_related("user", "line", "rule")
        if request.query_params.get("line"):
            qs = qs.filter(line_id=request.query_params["line"])
        return Response(ScanSerializer(qs, many=True).data)

    @action(detail=True, methods=["get"])
    def log(self, request, pk=None):
        draft = self.get_object()
        return Response(LogSerializer(draft.log.select_related("user")[:500], many=True).data)

    @action(detail=True, methods=["get"])
    def voucher(self, request, pk=None):
        from .voucher import build_voucher

        draft = self.get_object()
        if draft.status != ReceptionDraft.Status.CONFIRMED:
            raise BusinessError("El comprobante se genera al confirmar el ingreso.")
        pdf = build_voucher(draft, request.user)
        audit("reception_voucher", request=request, obj=draft, entity="receptiondraft")
        resp = HttpResponse(pdf, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="comprobante-{draft.number}.pdf"'
        return resp


class ProductCodeViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ProductCodeSerializer
    perm_map = {"list": "products.view", "retrieve": "products.view", "create": "products.manage",
                "update": "products.manage", "partial_update": "products.manage", "destroy": "products.manage"}
    filterset_fields = ["product", "kind", "is_active"]
    search_fields = ["code", "normalized", "product__name"]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_queryset(self):
        return ProductCode.objects.select_related("product", "unit", "supplier")

    def create(self, request):
        ser = ProductCodeInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        obj = services.save_product_code(request.user, **ser.validated_data)
        return Response(ProductCodeSerializer(obj).data, status=201)

    def update(self, request, pk=None, partial=False):
        obj = self.get_object()
        current = {"product": obj.product_id, "code": obj.code, "kind": obj.kind, "packaging": obj.packaging,
                   "packaging_label": obj.packaging_label, "unit": obj.unit_id, "supplier": obj.supplier_id,
                   "is_active": obj.is_active, "notes": obj.notes}
        ser = ProductCodeInputSerializer(data={**current, **request.data})
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        if data["product"].pk != obj.product_id:
            raise BusinessError("Para mover un código a otro producto, desactívelo aquí y agréguelo en el otro producto.")
        obj = services.save_product_code(request.user, instance=obj, **data)
        return Response(ProductCodeSerializer(obj).data)

    def partial_update(self, request, pk=None):
        return self.update(request, pk, partial=True)

    def destroy(self, request, pk=None):
        obj = self.get_object()
        if ReceptionLine.objects.filter(product_code=obj, receipt_item__isnull=False).exists():
            raise BusinessError("El código se usó en ingresos confirmados: desactívelo en lugar de eliminarlo para "
                                "conservar la trazabilidad.")
        try:
            audit("product_code_deleted", request=request, obj=obj, entity="productcode",
                  detail=f"{obj.product.internal_code} · {obj.code}")
            obj.delete()
        except ProtectedError:
            raise BusinessError("El código está en uso: desactívelo en lugar de eliminarlo.")
        return Response(status=204)


class BarcodeRuleViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RuleSerializer
    perm_map = {"list": "barcodes.manage", "retrieve": "barcodes.manage", "create": "barcodes.manage",
                "update": "barcodes.manage", "partial_update": "barcodes.manage", "destroy": "barcodes.manage",
                "simulate": "barcodes.manage", "versions": "barcodes.manage", "check": "barcodes.manage"}
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]
    queryset = BarcodeFormatRule.objects.select_related("updated_by")
    search_fields = ["manufacturer", "name"]
    filterset_fields = ["is_active"]

    def _payload(self, request, instance=None):
        base = RuleSerializer(instance).data if instance else {}
        data = {**base, **request.data}
        ser = RuleSerializer(data=data)
        ser.is_valid(raise_exception=True)
        out = dict(ser.validated_data)
        out["description"] = data.get("description", "")
        return out

    def create(self, request):
        rule, warnings = rules_service.save_rule(request.user, self._payload(request), request=request)
        return Response({**RuleSerializer(rule).data, "warnings": warnings}, status=201)

    def update(self, request, pk=None, partial=False):
        rule = self.get_object()
        rule, warnings = rules_service.save_rule(request.user, self._payload(request, rule), instance=rule,
                                                 request=request)
        return Response({**RuleSerializer(rule).data, "warnings": warnings})

    def partial_update(self, request, pk=None):
        return self.update(request, pk, partial=True)

    def destroy(self, request, pk=None):
        rule = self.get_object()
        audit("barcode_rule_deleted", request=request, obj=rule, entity="barcodeformatrule",
              changes={"rule": [rule.as_dict(), None]}, detail=f"versión {rule.version}")
        rule.delete()
        return Response(status=204)

    @action(detail=False, methods=["post"])
    def simulate(self, request):
        data = dict(request.data.get("rule") or {})
        return Response(rules_service.simulate(data, str(request.data.get("code", ""))))

    @action(detail=False, methods=["post"])
    def check(self, request):
        data = dict(request.data.get("rule") or {})
        instance = BarcodeFormatRule.objects.filter(pk=data.get("id")).first() if data.get("id") else None
        errors, warnings = rules_service.check_rule(data, instance)
        return Response({"errors": errors, "warnings": warnings})

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        return Response(RuleVersionSerializer(self.get_object().versions.select_related("user"), many=True).data)


class InterpretView(APIView):
    """Analiza un código sin registrar nada (simulador general)."""

    perm_map = {"POST": "receipts.create"}

    def post(self, request):
        return Response(services.public_interpretation(services.analyze(str(request.data.get("code", "")))))


class ReceptionTraceView(APIView):
    """Código original escaneado y bitácora desde un movimiento o un ítem de ingreso."""

    perm_map = {"GET": "movements.view"}

    def get(self, request):
        line = None
        if request.query_params.get("movement"):
            mv = get_object_or_404(StockMovement, pk=request.query_params["movement"])
            if mv.section_id is not None and not request.user.can_access_section(mv.section_id):
                raise services.Forbidden("No tiene acceso a la sección del movimiento.")
            line = ReceptionLine.objects.filter(receipt_item_id=mv.receipt_item_id).first() if mv.receipt_item_id else None
        elif request.query_params.get("receipt_item"):
            line = ReceptionLine.objects.filter(receipt_item_id=request.query_params["receipt_item"]).select_related(
                "receipt_item__receipt").first()
            if line and not request.user.can_access_section(line.receipt_item.receipt.section_id):
                raise services.Forbidden("No tiene acceso a la sección del ingreso.")
        if line is None:
            return Response({"found": False, "detail": "Este ingreso no se registró por escaneo."})
        draft = line.draft
        return Response({
            "found": True, "draft": {"id": draft.id, "number": draft.number, "user": draft.user.username,
                                     "confirmed_at": draft.confirmed_at,
                                     "confirmed_by": draft.confirmed_by.username if draft.confirmed_by else None},
            "line": LineSerializer(line).data,
            "scans": ScanSerializer(line.scans.select_related("user", "rule"), many=True).data,
            "log": LogSerializer(draft.log.filter(line_no=line.line_no).select_related("user"), many=True).data,
        })

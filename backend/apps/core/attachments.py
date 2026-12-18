"""Adjuntos: subida, listado y descarga con verificación de permisos sobre el registro asociado."""
import hashlib
import mimetypes
import os

from django.http import FileResponse
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .audit import audit
from .exceptions import BusinessError
from .models import Attachment

MAX_BYTES = 10 * 1024 * 1024
ALLOWED = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".xlsx", ".xls", ".csv", ".docx", ".doc", ".txt",
           ".xml", ".odt", ".ods"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _registry():
    from apps.catalog.models import Product, Supplier
    from apps.inventory.models import Lot, QualityEvaluation, Receipt
    from apps.purchasing.models import PurchaseOrder, Quotation
    from apps.organization.models import Instrument

    def lot_scope(qs, user):
        ids = user.section_ids()
        if ids is None:
            return qs
        from apps.inventory.models import StockBalance
        from apps.organization import rules as R

        return qs.filter(pk__in=StockBalance.objects.filter(R.stock_scope_q(user)).values("lot_id"))

    def section_scope(field):
        def scope(qs, user):
            ids = user.section_ids()
            return qs if ids is None else qs.filter(**{f"{field}__in": ids})
        return scope

    def eval_scope(qs, user):
        ids = user.section_ids()
        if ids is None:
            return qs
        from apps.inventory.models import StockBalance
        from apps.organization import rules as R

        return qs.filter(lot_id__in=StockBalance.objects.filter(R.stock_scope_q(user)).values("lot_id"))

    no_scope = lambda qs, user: qs  # noqa: E731
    # entidad: (modelo, permiso para ver, permiso para adjuntar, alcance por sección)
    return {
        "instrument": (Instrument, "organization.view", "organization.units_manage", section_scope("section_id")),
        "product": (Product, "products.view", "products.manage", no_scope),
        "lot": (Lot, "inventory.view", "lots.manage", lot_scope),
        "receipt": (Receipt, "receipts.view", "receipts.create", section_scope("section_id")),
        "purchase_order": (PurchaseOrder, "purchasing.view", "purchasing.manage", no_scope),
        "supplier": (Supplier, "suppliers.view", "suppliers.manage", no_scope),
        "quotation": (Quotation, "purchasing.view", "purchasing.manage", no_scope),
        "evaluation": (QualityEvaluation, "inventory.view", "lots.evaluate", eval_scope),
    }


def _record_entry(object_id):
    from apps.custom.models import CustomRecord
    rec = CustomRecord.objects.select_related("module").filter(pk=object_id).first()
    if rec is None:
        return None

    def scope(qs, user):
        ids = user.section_ids()
        return qs if ids is None or not rec.module.section_scoped or rec.section_id is None else qs.filter(section_id__in=ids)
    return (CustomRecord, rec.module.perm("view"), rec.module.perm("manage"), scope)


def _purchase_request_access(user, object_id, manage):
    from apps.purchasing import workflow
    from apps.purchasing.models import PurchaseRequest
    req = PurchaseRequest.objects.filter(pk=object_id).first()
    if req is None or not workflow.can_view(user, req):
        raise PermissionDenied("No tiene acceso a este registro.")
    # Las cotizaciones se adjuntan mientras la solicitud es editable (borrador o con correcciones), o las agrega
    # compras al gestionarla.
    if manage and not (workflow.can_edit(user, req) or user.has_code("purchasing.manage_approved")):
        raise PermissionDenied("La solicitud ya no admite adjuntos de su parte.")


def check_access(user, entity, object_id, manage=False):
    if entity == "purchase_request":
        return _purchase_request_access(user, object_id, manage)
    reg = _record_entry(object_id) if entity == "record" else _registry().get(entity)
    if reg is None:
        raise BusinessError("Tipo de registro no válido.")
    model, view_perm, manage_perm, scope = reg
    if not user.has_code(manage_perm if manage else view_perm):
        raise PermissionDenied("No tiene permiso para esta acción.")
    if entity == "quotation" and not user.has_code("products.view_prices"):
        raise PermissionDenied("Las cotizaciones requieren el permiso para ver precios.")
    if not scope(model.objects.filter(pk=object_id), user).exists():
        raise PermissionDenied("No tiene acceso a este registro.")


class AttachmentSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    uploaded_by_name = serializers.CharField(source="uploaded_by.username", read_only=True)
    url = serializers.SerializerMethodField()
    is_image = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = ["id", "entity", "object_id", "kind", "kind_label", "original_name", "content_type", "size", "sha256",
                  "notes", "uploaded_by_name", "uploaded_at", "url", "is_image"]

    def get_url(self, obj):
        return f"/api/attachments/{obj.pk}/download/"

    def get_is_image(self, obj):
        return os.path.splitext(obj.original_name)[1].lower() in IMAGE_TYPES


class AttachmentViewSet(viewsets.ModelViewSet):
    """`GET ?entity=lot&object_id=5` lista; `POST` multipart (file, entity, object_id, kind, notes) adjunta."""

    serializer_class = AttachmentSerializer
    parser_classes = [MultiPartParser, FormParser]
    http_method_names = ["get", "post", "delete", "head", "options"]
    perm_map = {"list": None, "retrieve": None, "create": None, "destroy": None, "download": None}
    session_only = True  # el permiso se verifica sobre el registro asociado

    def get_queryset(self):
        return Attachment.objects.select_related("uploaded_by")

    def list(self, request, *args, **kwargs):
        entity, object_id = request.query_params.get("entity", ""), request.query_params.get("object_id", "")
        if not object_id.isdigit():
            raise BusinessError("Indique el registro.")
        check_access(request.user, entity, int(object_id))
        qs = self.get_queryset().filter(entity=entity, object_id=int(object_id))
        return Response(self.get_serializer(qs, many=True).data)

    def retrieve(self, request, *args, **kwargs):
        obj = self.get_object()
        check_access(request.user, obj.entity, obj.object_id)
        return Response(self.get_serializer(obj).data)

    def create(self, request, *args, **kwargs):
        entity, object_id = request.data.get("entity", ""), str(request.data.get("object_id", ""))
        if not object_id.isdigit():
            raise BusinessError("Indique el registro.")
        check_access(request.user, entity, int(object_id), manage=True)
        upload = request.FILES.get("file")
        if upload is None:
            raise BusinessError("Seleccione un archivo.")
        ext = os.path.splitext(upload.name)[1].lower()
        if ext not in ALLOWED:
            raise BusinessError(f"Tipo de archivo no permitido ({ext or 'sin extensión'}). "
                                "Use PDF, imágenes, Excel, Word, CSV o texto.")
        if upload.size > MAX_BYTES:
            raise BusinessError("El archivo supera los 10 MB.")
        kind = request.data.get("kind") or ("image" if ext in IMAGE_TYPES else "other")
        if kind not in Attachment.Kind.values:
            raise BusinessError("Tipo de documento no válido.")
        digest = hashlib.sha256()
        for chunk in upload.chunks():
            digest.update(chunk)
        upload.seek(0)
        obj = Attachment.objects.create(
            entity=entity, object_id=int(object_id), kind=kind, file=upload, original_name=upload.name[:200],
            content_type=mimetypes.guess_type(upload.name)[0] or "application/octet-stream", size=upload.size,
            sha256=digest.hexdigest(), notes=str(request.data.get("notes", ""))[:200], uploaded_by=request.user)
        audit("attachment_added", request=request, obj=obj, entity="attachment",
              detail=f"{obj.get_kind_display()} «{obj.original_name}» en {obj.get_entity_display().lower()} {object_id}")
        return Response(self.get_serializer(obj).data, status=201)

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        check_access(request.user, obj.entity, obj.object_id, manage=True)
        audit("attachment_deleted", request=request, obj=obj, entity="attachment",
              detail=f"«{obj.original_name}» (SHA-256 {obj.sha256[:12]}…)")
        obj.file.delete(save=False)
        obj.delete()
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        obj = self.get_object()
        check_access(request.user, obj.entity, obj.object_id)
        inline = obj.content_type.startswith("image/") or obj.content_type == "application/pdf"
        response = FileResponse(obj.file.open("rb"), content_type=obj.content_type, as_attachment=not inline,
                                filename=obj.original_name)
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox"
        return response

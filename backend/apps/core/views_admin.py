import json

from django.http import HttpResponse
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import backups, importer
from .audit import audit
from .exceptions import BusinessError
from .models import BackupRecord


class ImportCatalogView(APIView):
    perm_map = {"GET": "imports.run"}

    def get(self, request):
        return Response([
            {"code": code, "title": cls.title, "supports_update": cls.supports_update,
             "fields": [{"key": f.key, "label": f.label, "required": f.required} for f in importer.all_fields(cls)]}
            for code, cls in importer.ENTITIES.items() if request.user.has_code(importer.ENTITY_PERMS[code])])


class ImportView(APIView):
    """POST multipart: `file`, `mapping` (JSON opcional campo→columna), `commit` (1 = importar),
    `update_existing` (1). Sin `commit` devuelve la vista previa con los errores por fila y no guarda nada."""

    perm_map = {"POST": "imports.run", "GET": "imports.run"}
    parser_classes = [MultiPartParser, FormParser]

    def _check(self, request, entity):
        if entity not in importer.ENTITIES:
            raise BusinessError("Tipo de importación no válido.")
        if not request.user.has_code(importer.ENTITY_PERMS[entity]):
            raise BusinessError("No tiene permiso para importar este tipo de datos.")

    def get(self, request, entity):
        """Plantilla descargable (`output=xlsx|csv`)."""
        self._check(request, entity)
        fmt = "csv" if request.query_params.get("output") == "csv" else "xlsx"
        ctype = "text/csv; charset=utf-8" if fmt == "csv" else \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        response = HttpResponse(importer.template(entity, fmt), content_type=ctype)
        response["Content-Disposition"] = f'attachment; filename="plantilla-{entity}.{fmt}"'
        return response

    def post(self, request, entity):
        self._check(request, entity)
        upload = request.FILES.get("file")
        if upload is None:
            raise BusinessError("Adjunte un archivo .xlsx o .csv.")
        mapping = None
        if request.data.get("mapping"):
            try:
                mapping = json.loads(request.data["mapping"])
                assert isinstance(mapping, dict)
            except (ValueError, AssertionError):
                raise BusinessError("Asignación de columnas no válida.")
        commit = request.data.get("commit") == "1"
        result = importer.run(entity, upload, user=request.user, mapping=mapping, commit=commit,
                              update_existing=request.data.get("update_existing") == "1")
        if result["committed"]:
            audit("import", request=request, entity="import",
                  detail=f"{importer.ENTITIES[entity].title}: {result['created']} creado(s), "
                         f"{result['updated']} actualizado(s) desde «{upload.name}»")
        return Response(result)


class BackupSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True, default=None)

    class Meta:
        model = BackupRecord
        fields = ["id", "kind", "status", "status_label", "filename", "media_filename", "size_bytes", "sha256",
                  "error", "purged", "created_at", "finished_at", "created_by_name", "encrypted", "offsite_status",
                  "offsite_error"]


class BackupViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = BackupRecord.objects.select_related("created_by")
    serializer_class = BackupSerializer
    perm_map = {"list": "backups.manage", "retrieve": "backups.manage", "run": "backups.manage",
                "verify": "backups.manage", "config": "backups.manage"}
    session_only = True

    @action(detail=False, methods=["get"])
    def config(self, request):
        """Cómo se respalda (sin revelar la frase de cifrado)."""
        from django.conf import settings

        return Response({"encryption": bool(settings.BACKUP_PASSPHRASE), "offsite": bool(settings.BACKUP_OFFSITE_PATH),
                         "hour": settings.BACKUP_HOUR})

    @action(detail=False, methods=["post"])
    def run(self, request):
        record = backups.run_backup(kind="manual", user=request.user)
        audit("backup", request=request, obj=record, entity="backup", detail=f"{record.filename}: {record.status}")
        return Response(self.get_serializer(record).data, status=201 if record.status == "ok" else 500)

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        ok, message = backups.verify(self.get_object())
        return Response({"ok": ok, "detail": message})

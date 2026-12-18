"""Perfil local de prueba. No recibe resultados ni registra movimientos de muestras."""
import hashlib
import re
import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.audit import audit
from apps.samples import config, services
from apps.samples.models import Sample
from .models import LisExchange, LisReview


class InvalidMessage(ValueError):
    pass


def parse(raw):
    if not 0 < len(raw) <= 16384:
        raise InvalidMessage("Tamaño de mensaje no admitido")
    try:
        segments = raw.decode("utf-8-sig").replace("\r\n", "\r").replace("\n", "\r").rstrip("\r").split("\r")
    except UnicodeDecodeError as e:
        raise InvalidMessage("Se requiere UTF-8") from e
    if len(segments) != 2 or not all(s.isprintable() for s in segments):
        raise InvalidMessage("Se esperan dos segmentos")
    h, z = (s.split("|") for s in segments)
    if (len(h) < 12 or h[:3] != ["MSH", r"^~\&", "LIS"] or h[4] != "BKLABSTOCK"
            or h[8] != "ZRQ^Z01^ZRQ_Z01" or h[10:12] != ["T", "2.5.1"]
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", h[9])):
        raise InvalidMessage("Encabezado incompatible con el perfil de prueba")
    if (len(z) != 3 or z[0] != "ZRQ" or z[1] not in ("UBICACION", "RECUPERAR")
            or not re.fullmatch(r"[\w./:-]{1,80}", z[2])):
        raise InvalidMessage("Solicitud ZRQ no válida")
    return h[9], z[1], z[2]


def escape(value):
    chars = {"|": "F", "^": "S", "~": "R", "\\": "E", "&": "T"}
    return "".join("\\" + chars[c] + "\\" if c in chars else c if c.isprintable() else " " for c in str(value))


def reply(sample, control, kind):
    stamp = timezone.localtime().strftime("%Y%m%d%H%M%S%z")
    h = f"MSH|^~\\&|BKLABSTOCK||LIS||{stamp}||ZLO^Z02^ZLO_Z02|{uuid.uuid4().hex}|T|2.5.1||||||UNICODE UTF-8"
    pos = sample.position
    location = services.sample_location(sample)
    values = [kind, sample.barcode, sample.external_code, sample.status,
              pos.rack.barcode if pos else "", pos.label if pos else "", location["text"] if location else ""]
    if kind == "AVISO":
        h = h.replace("ZLO^Z02^ZLO_Z02", "ZLO^Z03^ZLO_Z03")
        return h + "\rZLO|" + "|".join(map(escape, values)) + "\r"
    return h + "\rMSA|AA|" + control + "\rZLO|" + "|".join(map(escape, values)) + "\r"


@transaction.atomic
def accept(raw, user, *, outbound=False):
    if not config.enabled() or not user.is_active or not user.has_code("samples.search") or not user.has_code("samples.export"):
        raise InvalidMessage("Interfaz no autorizada")
    if outbound:
        code = raw.decode("utf-8")
        if not re.fullmatch(r"[\w./:-]{1,80}", code):
            raise InvalidMessage("Código de muestra no válido")
        control, kind = uuid.uuid4().hex, "AVISO"
    else:
        control, kind, code = parse(raw)
    digest = hashlib.sha256(raw).hexdigest()
    previous = LisExchange.objects.filter(control=control).first()
    if previous:
        if (previous.digest != digest or previous.user_id != user.pk or not user.can_access_section(previous.section_id)
                or not user.can_access_section(previous.sample.section_id)):
            raise InvalidMessage("Identificador ya utilizado")
        return previous
    # Solo códigos de barra exactos. El identificador externo puede corresponder a varias alícuotas.
    sample = Sample.objects.select_for_update().exclude(status=Sample.Status.DISCARDED).filter(barcode=code).first()
    if not sample or not user.can_access_section(sample.section_id):
        raise InvalidMessage("Código no disponible")
    if kind == "RECUPERAR" and not sample.position_id:
        raise InvalidMessage("La muestra no está almacenada")
    obj = LisExchange.objects.create(control=control, kind=kind, digest=digest, sample=sample,
                                     user=user, section_id=sample.section_id, response=reply(sample, control, kind))
    audit("lis_test_message", user=user, obj=obj, detail=kind)
    return obj


class RecoveryInbox(APIView):
    session_only = True
    perm_map = {"GET": "samples.search", "POST": "samples.withdraw"}

    def pending(self, request):
        if not config.enabled() or not request.user.has_code("samples.search"):
            raise PermissionDenied()
        qs = LisExchange.objects.filter(kind="RECUPERAR", review__isnull=True).select_related("sample")
        ids = request.user.section_ids()
        return qs if ids is None else qs.filter(section_id__in=ids, sample__section_id__in=ids)

    def get(self, request):
        return Response([{"id": r.pk, "control": r.control, "code": r.sample.barcode,
                          "status": r.sample.get_status_display(), "received": r.created_at}
                         for r in self.pending(request)[:200]])

    @transaction.atomic
    def post(self, request):
        from rest_framework.serializers import IntegerField
        pk = IntegerField(min_value=1).run_validation(request.data.get("id"))
        row = get_object_or_404(self.pending(request).select_for_update(of=("self",)), pk=pk)
        LisReview.objects.get_or_create(exchange=row, defaults={"user": request.user})
        audit("lis_review", request=request, obj=row, detail="Revisada sin retiro automático")
        return Response({"id": row.pk})

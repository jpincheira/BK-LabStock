"""Almacenamiento masivo desde el CSV de un equipo de extracción (1.8.0): un «escaneo masivo virtual».

No es un sistema de almacenamiento paralelo: cada código del archivo pasa por `services.store_read`, el mismo motor
del escaneo individual, dentro de la sesión de almacenamiento del usuario. El resultado es exactamente el que se
obtendría escaneando las muestras una a una en el orden del extractor (A1, B1 … H1, A2 …).

Vista previa y confirmación ejecutan el MISMO código bajo el bloqueo del rack y de la sesión:
- La vista previa lo ejecuta y revierte la transacción: no guarda muestras ni mueve posiciones, cursor o contadores.
  Devuelve el plan y un identificador firmado de ese plan (`preview_id`).
- La confirmación vuelve a leer el archivo, recalcula todo y solo confirma si el plan obtenido coincide con el que
  el usuario aceptó y no hay errores. Es todo o nada: ante cualquier diferencia o error se revierte el lote entero.
- `idempotency_key` hace que un doble clic o un reintento devuelva el lote ya guardado en vez de repetirlo.
"""
import json
from dataclasses import dataclass

from django.db import transaction
from django.utils.crypto import salted_hmac

from apps.core.audit import audit
from apps.core.exceptions import BusinessError

from . import config, extractor, services
from .geometry import FILL_CHOICES
from .models import StorageImportBatch, StorageScanEvent

CAPACITY_REASONS = ("rack_full", "sequence_exhausted")
FILL_LABELS = dict(FILL_CHOICES)


@dataclass
class ReadOrigin:
    """Origen de una lectura que no viene del lector de códigos: lote de importación y posición en el extractor."""

    batch: StorageImportBatch
    source_position: str

    def reason(self):
        return (f"Importación CSV «{self.batch.file_name[:120]}» · posición en el extractor {self.source_position} · "
                f"lote {str(self.batch.uid)[:8]}")[:300]


def _mapping(headers, requested):
    detected, recognized = extractor.detect(headers)
    mapping = dict(detected)
    if isinstance(requested, dict):
        for key in ("code", "position"):
            if requested.get(key):
                if requested[key] not in headers:
                    raise BusinessError(f"La columna «{requested[key]}» no existe en el archivo.", reason="bad_mapping")
                mapping[key] = requested[key]
    if mapping["code"] and mapping["code"] == mapping["position"]:
        raise BusinessError("El código de muestra y la posición del extractor deben estar en columnas distintas.", reason="bad_mapping")
    return mapping, recognized


def _reachable(rack, session):
    """Posiciones libres que la estrategia de la sesión todavía puede alcanzar (no solo «espacios libres»)."""
    free = services.free_positions(rack)
    return free.count() if session.fill_mode == rack.FillMode.REUSE else free.filter(fill_index__gte=rack.fill_cursor).count()


def _digest(session, sha, mapping, excluded, limit, plan, errors):
    payload = json.dumps([session.id, sha, mapping["code"], mapping["position"], sorted(excluded), limit, plan, errors],
                         ensure_ascii=True, separators=(",", ":"))
    return salted_hmac("samples.csv-batch.preview", payload, algorithm="sha256").hexdigest()


def batch_row(batch):
    labels = list(batch.scans.filter(result=StorageScanEvent.Result.STORED).order_by("seq").values_list("position_label", flat=True))
    return {"batch": str(batch.uid), "file_name": batch.file_name, "created_at": batch.created_at,
            "user": batch.user.get_full_name() or batch.user.username,
            "total_rows": batch.total_rows, "stored": batch.stored_count, "no_sample": batch.no_sample_count,
            "excluded": batch.excluded_count, "deferred": batch.deferred_count, "errors": 0,
            "first_position": labels[0] if labels else None, "last_position": labels[-1] if labels else None}


def _clean_args(excluded, limit):
    try:
        excluded = sorted({int(x) for x in (excluded or [])})
        limit = int(limit) if limit not in (None, "") else None
    except (TypeError, ValueError):
        raise BusinessError("Parámetros de la importación no válidos.")
    if limit is not None and limit < 1:
        raise BusinessError("El tamaño del lote debe ser de al menos una muestra.")
    return excluded, limit


def run(*, session, user, upload, mapping=None, excluded=None, limit=None, commit=False, preview_id="",
        idempotency_key="", request=None):
    """Vista previa (`commit=False`) o confirmación (`commit=True`) de un lote. Ver la cabecera del módulo."""
    excluded, limit = _clean_args(excluded, limit)
    idempotency_key = str(idempotency_key or "")[:64]
    if commit and not idempotency_key:
        raise BusinessError("Falta la clave de idempotencia del lote.")
    if commit and not preview_id:
        raise BusinessError("Falta el identificador de la vista previa aceptada.")
    if commit:
        # Reintento o doble clic de un lote ya guardado: se devuelve tal cual, sin leer de nuevo el archivo.
        prior = StorageImportBatch.objects.filter(session_id=session.pk, idempotency_key=idempotency_key).first()
        if prior is not None:
            if prior.user_id != user.id:
                raise services.PermissionDeniedError("La sesión pertenece a otro usuario.")
            return {"committed": True, "replayed": True, "result": _result(prior, session.rack, session)}

    name, sha, headers, rows = extractor.read(upload)
    mapping, recognized = _mapping(headers, mapping)
    out = {"file_name": name, "headers": headers, "mapping": mapping, "recognized": recognized,
           "needs_mapping": not (mapping["code"] and mapping["position"]), "committed": False, "rows": [],
           "csv_order": "Por columnas del extractor (A1, B1 … H1, A2 …)"}
    if out["needs_mapping"]:
        if commit:
            raise BusinessError("Indique las columnas del código de muestra y de la posición del extractor.", reason="bad_mapping")
        out["summary"] = {"total_rows": len(rows)}
        return out

    parsed = extractor.build(headers, rows, mapping, excluded, normalize=services.normalize_code)
    entries = parsed["entries"]
    deferred = entries[limit:] if limit is not None else []
    entries = entries[:limit] if limit is not None else entries
    cfg = config.get()

    with transaction.atomic():
        rack, session = services._lock_session(session)
        if commit:
            prior = session.batches.filter(idempotency_key=idempotency_key).first()  # carrera entre dos envíos iguales
            if prior is not None:
                return {"committed": True, "replayed": True, "result": _result(prior, rack, session)}
        services._check_session(session, rack, user)
        services.check_rack(user, rack)
        services.check_section(user, (session.defaults or {}).get("section"), "la sección propietaria de las muestras")
        now_pos, _ = services.next_position(rack, session.fill_mode)
        context = {"rack": {"id": rack.id, "display_name": rack.display_name, "barcode": rack.barcode},
                   "fill_order": rack.geometry.get("fill_order") or "rows",
                   "fill_order_label": FILL_LABELS.get(rack.geometry.get("fill_order") or "rows", ""),
                   "fill_mode": session.fill_mode, "fill_mode_label": session.get_fill_mode_display(),
                   "next_position": session.next_target.label if session.next_target_id else (now_pos.label if now_pos else None),
                   "manual_target": session.next_target.label if session.next_target_id else None,
                   "available": services.free_positions(rack).count()}

        batch = StorageImportBatch.objects.create(
            session=session, user=user, idempotency_key=idempotency_key or f"preview-{sha[:40]}", file_name=name, file_sha256=sha,
            code_column=mapping["code"][:120], position_column=mapping["position"][:120], total_rows=parsed["total"],
            stored_count=len(entries), no_sample_count=parsed["no_sample"], excluded_count=parsed["excluded"],
            deferred_count=len(deferred))
        table, plan, order = [], [], 0
        for n, e in enumerate(entries):
            scan, _, _ = services.store_read(session=session, rack=rack, user=user, code=e.code, cfg=cfg, request=request,
                                             client_id=f"csv-{batch.uid.hex}-{n:04d}", origin=ReadOrigin(batch, e.source))
            stored = scan.result == StorageScanEvent.Result.STORED
            if stored:
                order += 1
                plan.append([e.code, e.source, scan.position_id])
            table.append({"order": order if stored else None, "row": e.row, "code": e.code, "source_position": e.source,
                          "target": scan.position_label or None, "target_id": scan.position_id,
                          "status": "ready" if stored else "error", "reason": scan.reason, "message": "" if stored else scan.message})
        table += [{"order": None, "row": e.row, "code": e.code, "source_position": e.source, "target": None, "target_id": None,
                   "status": "deferred", "reason": "deferred", "message": "Queda para otro lote (no cabe en este rack)."} for e in deferred]
        table += [{"order": None, "row": e.row, "code": e.code, "source_position": e.source, "target": None, "target_id": None,
                   "status": "error", "reason": e.reason, "message": e.message} for e in parsed["problems"]]

        errors = [r for r in table if r["status"] == "error"]
        missing = sum(r["reason"] in CAPACITY_REASONS for r in errors)
        stored = len(plan)
        after_pos, after_reason = services.next_position(rack, session.fill_mode)
        usable = stored + _reachable(rack, session)
        digest = _digest(session, sha, mapping, excluded, limit, plan, len(errors))
        summary = {**context, "file_name": name, "total_rows": parsed["total"],
                   "samples": len(entries) + len(deferred) + len(parsed["problems"]), "no_sample": parsed["no_sample"],
                   "excluded": parsed["excluded"], "ready": stored, "errors": len(errors), "deferred": len(deferred),
                   "usable_positions": usable, "missing_positions": missing,
                   # Lote controlado: solo se propone cuando lo único que impide el almacenamiento es la capacidad.
                   "suggested_limit": stored if missing and missing == len(errors) and stored else None,
                   "first_position": next((r["target"] for r in table if r["status"] == "ready"), None),
                   "last_position": next((r["target"] for r in reversed(table) if r["status"] == "ready"), None),
                   "next_position_after": after_pos.label if after_pos else None, "next_reason_after": after_reason}
        out.update(rows=table, summary=summary, preview_id=digest, limit=limit, excluded=excluded)

        if not commit:
            transaction.set_rollback(True)  # vista previa: no se guarda nada
            return out
        if digest != preview_id:
            raise services.Conflict("El rack o las muestras cambiaron después de generar la vista previa. Revise de nuevo las "
                                    "posiciones propuestas antes de almacenar.", reason="preview_stale")
        if errors:
            raise BusinessError("El lote tiene registros con errores. Corríjalos o exclúyalos y genere de nuevo la vista previa; "
                                "no se almacenó ninguna muestra.", reason="has_errors")
        if not stored:
            raise BusinessError("El archivo no contiene muestras para almacenar.", reason="empty")
        audit("samples_csv_import", user=user, request=request, entity="storagesession", obj=session,
              changes={"muestras": [None, stored], "posiciones": [None, f"{summary['first_position']} → {summary['last_position']}"]},
              detail=(f"Importación CSV «{name}» en {rack.display_name} · lote {batch.uid} · {parsed['total']} registro(s), "
                      f"{stored} almacenada(s), {parsed['no_sample']} sin muestra, {parsed['excluded']} excluido(s), "
                      f"{len(deferred)} para otro lote · sesión {session.uid}"))
        return {"committed": True, "replayed": False, "result": _result(batch, rack, session)}


def _result(batch, rack, session):
    """Resumen de un lote guardado, con el estado ACTUAL del rack y de la sesión."""
    pos, reason = services.next_position(rack, session.fill_mode)
    return {**batch_row(batch), "rack": {"id": rack.id, "display_name": rack.display_name, "barcode": rack.barcode},
            "next_position": pos.label if pos else None, "next_reason": reason,
            "session": {"id": session.id, "stored_count": session.stored_count, "rejected_count": session.rejected_count}}

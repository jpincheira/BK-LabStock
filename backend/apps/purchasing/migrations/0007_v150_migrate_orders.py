from django.db import migrations
from django.utils import timezone


def forwards(apps, schema_editor):
    """Datos 1.4.0 → 1.5.0. No borra ni renumera nada:
    - Órdenes ya aprobadas o enviadas: «emitida por / el» se completa con quien las aprobó (la aprobación de
      1.4.0 equivalía a la emisión). El estado almacenado «approved» se muestra ahora como «Emitida».
    - Solicitudes «Recibida» (todo lo aprobado ya ingresó) pasan a «Finalizada» automáticamente, como hace
      1.5.0 al confirmar la última recepción. Se deja un evento en su línea de tiempo."""
    Order = apps.get_model("purchasing", "PurchaseOrder")
    Request = apps.get_model("purchasing", "PurchaseRequest")
    Event = apps.get_model("purchasing", "PurchaseRequestEvent")
    for o in Order.objects.filter(approved_by__isnull=False, issued_by__isnull=True):
        o.issued_by_id, o.issued_at = o.approved_by_id, o.approved_at
        o.save(update_fields=["issued_by", "issued_at"])
    now = timezone.now()
    for req in Request.objects.filter(status="received"):
        req.status, req.completed_automatically, req.closed_at = "completed", True, now
        req.save(update_fields=["status", "completed_automatically", "closed_at"])
        Event.objects.create(request=req, action="completed_auto", from_status="received", to_status="completed",
                             detail="Finalizada automáticamente al actualizar a la versión 1.5.0: todo lo aprobado "
                                    "ya había sido recibido.")


def backwards(apps, schema_editor):
    Request = apps.get_model("purchasing", "PurchaseRequest")
    Event = apps.get_model("purchasing", "PurchaseRequestEvent")
    ids = Event.objects.filter(action="completed_auto", detail__contains="versión 1.5.0").values_list("request_id",
                                                                                                    flat=True)
    Request.objects.filter(pk__in=list(ids), status="completed").update(status="received",
                                                                        completed_automatically=False, closed_at=None)


class Migration(migrations.Migration):
    dependencies = [("purchasing", "0006_v150_oc_flow")]
    operations = [migrations.RunPython(forwards, backwards)]

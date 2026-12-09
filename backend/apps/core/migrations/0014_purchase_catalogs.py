from django.db import migrations


def forwards(apps, schema_editor):
    from apps.core.defaults import ensure_purchase_catalogs

    ensure_purchase_catalogs(apps.get_model("core", "OptionList"), apps.get_model("core", "OptionItem"),
                             apps.get_model("core", "NotificationTemplate"))


class Migration(migrations.Migration):
    """Motivos de rechazo de compras y las reglas de notificación iniciales (no modifica las existentes)."""

    dependencies = [("core", "0013_notification_templates_email_queue")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

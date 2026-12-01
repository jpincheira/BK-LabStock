from django.db import migrations


def mark_done(apps, schema_editor):
    """Las instalaciones existentes ya están en marcha: no se les muestra el asistente."""
    Section = apps.get_model("core", "Section")
    SystemSetting = apps.get_model("core", "SystemSetting")
    if Section.objects.exists():
        SystemSetting.objects.update_or_create(key="setup_wizard_done", defaults={"value": True})


class Migration(migrations.Migration):
    dependencies = [("core", "0011_attachment_record")]
    operations = [migrations.RunPython(mark_done, migrations.RunPython.noop)]

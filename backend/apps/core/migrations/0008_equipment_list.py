from django.db import migrations


def create_list(apps, schema_editor):
    OptionList = apps.get_model("core", "OptionList")
    OptionList.objects.get_or_create(code="equipos", defaults={"name": "Equipos y metodologías", "is_system": True})


class Migration(migrations.Migration):
    dependencies = [("core", "0007_attachment")]
    operations = [migrations.RunPython(create_list, migrations.RunPython.noop)]

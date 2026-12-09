"""1.2.0 · Paso 2 de 3: copia los valores antiguos a las nuevas relaciones y al registro de migración.
Calcula el mismo plan que `manage.py analizar_migracion_catalogo`."""
from django.db import migrations


def forwards(apps, schema_editor):
    from apps.catalog.legacy import apply_plan, build_plan

    with schema_editor.connection.cursor() as cursor:
        plan = build_plan(cursor)
    apply_plan(plan, {name: apps.get_model(app, name) for app, name in [
        ("catalog", "Brand"), ("catalog", "SupplierBrand"), ("catalog", "Product"), ("catalog", "ProductSupplier"),
        ("core", "OptionList"), ("core", "OptionItem"), ("catalog", "CatalogMigrationRecord")]})


class Migration(migrations.Migration):
    dependencies = [("catalog", "0005_brands_and_relations")]
    # Sin reversión automática: para volver atrás se restaura el respaldo previo a la actualización.
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]

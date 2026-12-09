"""1.2.0 · Paso 3 de 3: retira los campos reemplazados. Sus valores quedaron en el registro de migración."""
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0006_migrate_legacy_catalog")]

    operations = [
        migrations.RemoveConstraint("product", "product_temp_range_valid"),
        migrations.RemoveField("product", "manufacturer"),
        migrations.RemoveField("product", "brand"),
        migrations.RemoveField("product", "reorder_point"),
        migrations.RemoveField("product", "lead_time_days"),
        migrations.RemoveField("product", "temp_min"),
        migrations.RemoveField("product", "temp_max"),
        migrations.RemoveField("product", "compatible_equipment"),
        migrations.RemoveField("product", "criticality"),
        migrations.RenameField("product", "brand_ref", "brand"),
        migrations.AddConstraint(
            "productsupplier",
            models.UniqueConstraint(condition=models.Q(is_preferred=True), fields=("product",),
                                    name="uniq_preferred_supplier_per_product"),
        ),
    ]

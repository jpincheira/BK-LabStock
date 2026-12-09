"""1.2.0 · Paso 1 de 3: marcas, relación proveedor–marca y nuevas relaciones del catálogo.
Los campos antiguos siguen existiendo hasta el paso 3, después de copiar sus valores."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0004_product_custom_supplier_custom"),
        ("core", "0012_setup_wizard_existing"),
        ("inventory", "0010_location_custom_lot_custom_physicalinventory_custom_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField("category", "position", models.PositiveIntegerField(default=0, verbose_name="orden")),
        migrations.AddField("unitofmeasure", "position", models.PositiveIntegerField(default=0, verbose_name="orden")),
        migrations.AlterModelOptions("category", {"ordering": ["position", "name"]}),
        migrations.AlterModelOptions("unitofmeasure", {"ordering": ["position", "name"]}),
        migrations.CreateModel(
            name="Brand",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=150, verbose_name="nombre de la marca")),
                ("normalized_name", models.CharField(editable=False, max_length=150, unique=True)),
                ("description", models.TextField(blank=True, verbose_name="descripción")),
                ("website", models.URLField(blank=True, verbose_name="sitio web")),
                ("country", models.CharField(blank=True, max_length=80, verbose_name="país de origen")),
                ("notes", models.TextField(blank=True, verbose_name="observaciones")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="SupplierBrand",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("brand", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_links", to="catalog.brand")),
                ("supplier", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="brand_links", to="catalog.supplier")),
            ],
            options={"constraints": [models.UniqueConstraint(fields=("supplier", "brand"), name="uniq_supplier_brand")]},
        ),
        migrations.AddField(
            "supplier", "brands",
            models.ManyToManyField(blank=True, related_name="suppliers", through="catalog.SupplierBrand",
                                   to="catalog.brand", verbose_name="marcas comercializadas"),
        ),
        migrations.AddField(
            "product", "brand_ref",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                              related_name="products", to="catalog.brand", verbose_name="marca"),
        ),
        migrations.AddField(
            "product", "storage_temperature",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                              related_name="products_by_temperature", to="core.optionitem",
                              verbose_name="temperatura de almacenamiento"),
        ),
        migrations.AddField(
            "product", "default_location",
            models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                              related_name="default_for_products", to="inventory.location",
                              verbose_name="ubicación predeterminada"),
        ),
        migrations.AddField(
            "product", "equipment",
            models.ManyToManyField(blank=True, related_name="products_as_equipment", to="core.optionitem",
                                   verbose_name="equipos compatibles"),
        ),
        migrations.AddField(
            "product", "methodologies",
            models.ManyToManyField(blank=True, related_name="products_as_methodology", to="core.optionitem",
                                   verbose_name="metodologías asociadas"),
        ),
        migrations.AlterField(
            "product", "requires_quarantine",
            models.BooleanField(default=False, verbose_name="requiere evaluación y liberación de lote"),
        ),
        migrations.AlterField(
            "product", "storage_conditions",
            models.CharField(blank=True, max_length=200, verbose_name="condiciones especiales de almacenamiento"),
        ),
        migrations.CreateModel(
            name="CatalogMigrationRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("entity", models.CharField(default="product", max_length=60)),
                ("object_repr", models.CharField(blank=True, max_length=255)),
                ("field", models.CharField(max_length=60, verbose_name="campo")),
                ("old_value", models.TextField(blank=True, verbose_name="valor anterior")),
                ("new_value", models.TextField(blank=True, verbose_name="valor nuevo")),
                ("action", models.TextField(blank=True, verbose_name="acción realizada")),
                ("needs_review", models.BooleanField(default=False, verbose_name="requiere revisión")),
                ("review_reason", models.TextField(blank=True, verbose_name="motivo de la revisión")),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("review_notes", models.TextField(blank=True)),
                ("product", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name="migration_records", to="catalog.product")),
                ("reviewed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                  related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-needs_review", "object_repr", "field", "id"]},
        ),
    ]

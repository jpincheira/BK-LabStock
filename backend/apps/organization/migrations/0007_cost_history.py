from django.db import migrations, models


def initialize(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(code__in=["superadmin", "inventory_admin", "supervisor"], is_system=True):
        if "products.view_prices" in role.permissions:
            role.permissions = sorted(set(role.permissions) | {"costs.create", "costs.edit"})
            role.save(update_fields=["permissions"])

    Run = apps.get_model("organization", "LabRun")
    for sheet in apps.get_model("organization", "CostSheet").objects.iterator():
        Run.objects.filter(sheet_id=sheet.pk).update(
            sheet_snapshot={"name": sheet.name, "reference": str(round(sheet.total / sheet.outputs, 2))}
        )


class Migration(migrations.Migration):
    dependencies = [("organization", "0006_lis_pilot"), ("accounts", "0016_v170_organization_permissions")]
    operations = [
        migrations.AddField("labrun", "sheet_snapshot", models.JSONField(null=True, editable=False)),
        migrations.RunPython(initialize, migrations.RunPython.noop),
    ]

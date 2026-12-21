from django.db import migrations


def upgrade(apps, schema_editor):
    from apps.accounts.defaults import SUPPLY_PERMISSIONS
    for role in apps.get_model("accounts", "Role").objects.filter(is_system=True):
        if role.code in SUPPLY_PERMISSIONS:
            role.permissions = sorted(set(role.permissions or []) | set(SUPPLY_PERMISSIONS[role.code]))
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0016_v170_organization_permissions")]
    operations = [migrations.RunPython(upgrade, migrations.RunPython.noop)]

from django.db import migrations


def add_permissions(apps, schema_editor):
    from apps.accounts.defaults import PHASE5_ADDITIONS

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(is_system=True, code__in=PHASE5_ADDITIONS):
        merged = sorted(set(role.permissions or []) | set(PHASE5_ADDITIONS[role.code]))
        if merged != role.permissions:
            role.permissions = merged
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0004_phase4_permissions")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

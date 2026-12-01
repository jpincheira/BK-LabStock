from django.db import migrations


def add_permissions(apps, schema_editor):
    from apps.accounts.defaults import PHASE9_ADDITIONS

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(is_system=True, code__in=PHASE9_ADDITIONS):
        merged = sorted(set(role.permissions or []) | set(PHASE9_ADDITIONS[role.code]))
        if merged != role.permissions:
            role.permissions = merged
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    """Permisos de la recepción por escaneo (1.1.0): se agregan a los roles predeterminados ya instalados."""

    dependencies = [("accounts", "0011_phase8")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

from django.db import migrations


def add_permissions(apps, schema_editor):
    """Versión 1.6.0 (almacenamiento de muestras). Solo los roles predeterminados reciben los permisos nuevos; los
    roles creados por la institución no cambian. No se quita ningún permiso."""
    from apps.accounts.defaults import PHASE12_ADDITIONS

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(code__in=PHASE12_ADDITIONS.keys()):
        merged = sorted(set(role.permissions or []) | set(PHASE12_ADDITIONS[role.code]))
        if merged != sorted(role.permissions or []):
            role.permissions = merged
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0014_v150_permissions")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

from django.db import migrations


def add_permissions(apps, schema_editor):
    """Versión 1.7.0 (organización del laboratorio). Cada rol recibe los permisos nuevos que equivalen a lo que ya
    podía hacer (ver ubicaciones, administrar ubicaciones o equipos, ejecutar transferencias). No se quita ninguno."""
    from apps.accounts.defaults import ORGANIZATION_ALL, phase13_additions

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.all():
        add = ORGANIZATION_ALL if role.code == "superadmin" else phase13_additions(role.permissions)
        merged = sorted(set(role.permissions or []) | set(add))
        if merged != sorted(role.permissions or []):
            role.permissions = merged
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0015_v160_samples_permissions")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

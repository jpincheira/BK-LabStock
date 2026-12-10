from django.db import migrations


def add_permissions(apps, schema_editor):
    """Versión 1.5.0. A todos los roles (también los creados por la institución) y a los permisos adicionales de
    cada usuario se les agregan los permisos nuevos equivalentes a los que ya tenían. No se quita ninguno."""
    from apps.accounts.defaults import PHASE11_ALL, phase11_additions

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.all():
        add = PHASE11_ALL if role.code == "superadmin" else phase11_additions(role.permissions)
        merged = sorted(set(role.permissions or []) | set(add))
        if merged != sorted(role.permissions or []):
            role.permissions = merged
            role.save(update_fields=["permissions"])
    User = apps.get_model("accounts", "User")
    for user in User.objects.exclude(extra_permissions=[]):
        add = phase11_additions(user.extra_permissions)
        if add:
            user.extra_permissions = sorted(set(user.extra_permissions) | set(add))
            user.save(update_fields=["extra_permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0013_phase10_purchase_request_permissions")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

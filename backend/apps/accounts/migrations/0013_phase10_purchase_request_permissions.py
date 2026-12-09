from django.db import migrations

NEW_ALL = ["purchasing.register", "purchasing.request_new_product", "purchasing.edit_own", "purchasing.edit_any",
           "purchasing.delete_draft", "purchasing.submit", "purchasing.view_own", "purchasing.view_section",
           "purchasing.view_all", "purchasing.reject", "purchasing.request_changes", "purchasing.cancel",
           "purchasing.manage_approved", "purchasing.configure_flows", "notifications.configure",
           "purchasing.history"]


def add_permissions(apps, schema_editor):
    """Solicitudes y aprobación de compras (1.3.0). A todos los roles (también los creados por la institución)
    se les agregan los permisos nuevos equivalentes a los que ya tenían; nadie pierde acceso. Los permisos
    adicionales asignados a usuarios individuales se tratan igual. No se quita ningún permiso."""
    from apps.accounts.defaults import phase10_additions

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.all():
        add = NEW_ALL if role.code == "superadmin" else phase10_additions(role.permissions)
        merged = sorted(set(role.permissions or []) | set(add))
        if merged != sorted(role.permissions or []):
            role.permissions = merged
            role.save(update_fields=["permissions"])
    User = apps.get_model("accounts", "User")
    for user in User.objects.exclude(extra_permissions=[]):
        add = phase10_additions(user.extra_permissions)
        if add:
            user.extra_permissions = sorted(set(user.extra_permissions) | set(add))
            user.save(update_fields=["extra_permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0012_phase9_reception_permissions")]
    operations = [migrations.RunPython(add_permissions, migrations.RunPython.noop)]

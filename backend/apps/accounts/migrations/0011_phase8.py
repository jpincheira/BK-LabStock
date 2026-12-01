from django.db import migrations, models


def add_permissions(apps, schema_editor):
    from apps.accounts.defaults import PHASE8_ADDITIONS

    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(is_system=True, code__in=PHASE8_ADDITIONS):
        merged = sorted(set(role.permissions or []) | set(PHASE8_ADDITIONS[role.code]))
        if merged != role.permissions:
            role.permissions = merged
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0010_phase7_permissions")]
    operations = [
        migrations.AddField("user", "extra_permissions", models.JSONField(blank=True, default=list, verbose_name="permisos adicionales")),
        migrations.AddField("user", "revoked_permissions", models.JSONField(blank=True, default=list, verbose_name="permisos revocados")),
        migrations.AddField("user", "custom", models.JSONField(blank=True, default=dict)),
        migrations.RunPython(add_permissions, migrations.RunPython.noop),
    ]

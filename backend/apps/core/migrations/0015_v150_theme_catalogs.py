from django.db import migrations

OLD_PRIMARY = "#0f766e"
OLD_SECONDARY = "#f47230"
NEW_PRIMARY = "#3368c6"


def forwards(apps, schema_editor):
    """Datos 1.4.0 → 1.5.0. No borra nada ni pisa personalizaciones:
    - Color principal: solo si sigue siendo el verde predeterminado anterior se cambia al azul institucional.
      Un color elegido por la institución se conserva (puede aplicarse el tema desde Apariencia).
    - Motivo de ingreso «Compra»: se marca con el comportamiento {"purchase": true} (habilita la OC).
    - Plantilla de correo «Productos pendientes de entrega» para proveedores (no modifica las existentes)."""
    Setting = apps.get_model("core", "SystemSetting")
    row = Setting.objects.filter(pk="primary_color").first()
    if row is not None and str(row.value or "").strip().lower() == OLD_PRIMARY:
        row.value = NEW_PRIMARY
        row.save(update_fields=["value"])
    theme = Setting.objects.filter(pk="theme").first()
    if theme is not None and isinstance(theme.value, dict) \
            and str(theme.value.get("secondary_color") or "").lower() == OLD_SECONDARY:
        value = dict(theme.value)
        value.pop("secondary_color")
        theme.value = value
        theme.save(update_fields=["value"])

    OptionList = apps.get_model("core", "OptionList")
    OptionItem = apps.get_model("core", "OptionItem")
    lst = OptionList.objects.filter(code="motivos_ingreso").first()
    if lst is not None:
        for item in OptionItem.objects.filter(option_list=lst, code="compra"):
            behavior = dict(item.behavior or {})
            if not behavior.get("purchase"):
                behavior["purchase"] = True
                item.behavior = behavior
                item.save(update_fields=["behavior"])

    from apps.core.notification_templates import ensure_templates

    ensure_templates(apps.get_model("core", "NotificationTemplate"))


def backwards(apps, schema_editor):
    """Revertir no restaura el verde: el color queda como esté (no hay pérdida de datos)."""


class Migration(migrations.Migration):
    dependencies = [("core", "0014_purchase_catalogs")]
    operations = [migrations.RunPython(forwards, backwards)]

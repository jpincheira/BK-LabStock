"""Copia los códigos de barras existentes de cada producto a la tabla de códigos múltiples.

No modifica ni borra los campos originales (`manufacturer_barcode`, `internal_barcode`), que siguen
consultándose. Si un mismo código figura en dos productos, no se copia (quedaría asociado de forma ambigua) y
se informa en la consola para que un administrador lo resuelva desde la ficha del producto.
"""
from django.db import migrations


def copy_codes(apps, schema_editor):
    from apps.receiving.barcode import gtin

    Product = apps.get_model("catalog", "Product")
    ProductCode = apps.get_model("receiving", "ProductCode")
    seen, skipped = {}, []
    rows = []
    for p in Product.objects.all().order_by("pk"):
        for field, kind in (("manufacturer_barcode", "gtin"), ("internal_barcode", "internal")):
            code = (getattr(p, field) or "").strip()
            if not code:
                continue
            g = gtin.normalize(code)
            if kind == "gtin" and not (g and gtin.has_valid_check_digit(g)):
                kind = "manufacturer"
            normalized = g if (g and kind in ("gtin", "manufacturer")) else code.upper()
            if normalized in seen:
                if seen[normalized] != p.pk:
                    skipped.append((code, p.pk, seen[normalized], normalized))
                continue
            seen[normalized] = p.pk
            rows.append(ProductCode(product_id=p.pk, code=code, normalized=normalized, kind=kind, packaging="unit",
                                    is_active=True, notes="Copiado del catálogo al actualizar a la versión 1.1.0"))
    # Un código repetido entre productos no se asocia a ninguno de ellos.
    dup = {n for _, _, _, n in skipped}
    ProductCode.objects.bulk_create([r for r in rows if r.normalized not in dup])
    for code, a, b, _ in skipped:
        print(f"\n  Aviso: el código {code} figura en los productos {a} y {b}; no se copió. Resuélvalo en la ficha.")


def remove_copies(apps, schema_editor):
    ProductCode = apps.get_model("receiving", "ProductCode")
    ProductCode.objects.filter(notes="Copiado del catálogo al actualizar a la versión 1.1.0").delete()


class Migration(migrations.Migration):
    dependencies = [("receiving", "0001_initial"), ("catalog", "0004_product_custom_supplier_custom")]
    operations = [migrations.RunPython(copy_codes, remove_copies)]

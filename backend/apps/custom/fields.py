"""Campos personalizados: definición aplicable, validación, cálculo y presentación de valores (36.2–36.4).

Los valores se guardan en la columna JSON `custom` de cada entidad. Esta capa es la única que los escribe,
por lo que la validación de tipo, obligatoriedad, condiciones, fórmulas, permisos y unicidad se aplica
igual desde la interfaz, la API, las importaciones y las automatizaciones.
"""
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.apps import apps as django_apps
from django.db import transaction
from rest_framework import serializers

from . import formula
from .models import ENTITIES, FieldDefinition

ENTITY_MODELS = {
    "product": "catalog.Product", "supplier": "catalog.Supplier", "lot": "inventory.Lot",
    "receipt": "inventory.Receipt", "movement": "inventory.StockMovement", "transfer": "inventory.Transfer",
    "inventory": "inventory.PhysicalInventory", "evaluation": "inventory.QualityEvaluation",
    "location": "inventory.Location", "section": "core.Section", "user": "accounts.User",
    "purchase_order": "purchasing.PurchaseOrder", "purchase_request": "purchasing.PurchaseRequest",
}
ENTITY_LABELS = dict(ENTITIES)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
URL_RE = re.compile(r"^https?://\S+$", re.I)
PHONE_RE = re.compile(r"^[+\d][\d\s().-]{5,}$")
EMPTY = (None, "", [], {})
SENSITIVE = {"password", "totp_secret", "totp_recovery_hashes", "totp_last_step", "key_hash"}


def entity_model(entity):
    if entity.startswith("mod:"):
        return django_apps.get_model("custom.CustomRecord")
    return django_apps.get_model(ENTITY_MODELS[entity])


def valid_entity(entity):
    if entity in ENTITY_MODELS:
        return True
    if entity.startswith("mod:"):
        from .models import CustomModule
        return CustomModule.objects.filter(code=entity[4:]).exists()
    return False


def definitions(entity, section_id=None, category_id=None, include_inactive=False):
    qs = FieldDefinition.objects.filter(entity=entity, archived=False).prefetch_related("sections", "categories", "option_list__items")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    out = []
    for d in qs:
        secs = {s.id for s in d.sections.all()}
        cats = {c.id for c in d.categories.all()}
        if secs and section_id is not None and section_id not in secs:
            continue
        if cats and category_id is not None and category_id not in cats:
            continue
        out.append(d)
    return out


def choices(d):
    if d.option_list_id:
        return [{"value": i.code, "label": i.label, "color": i.color} for i in d.option_list.items.all() if i.is_active]
    return [o if isinstance(o, dict) else {"value": o, "label": str(o)} for o in (d.options or [])]


def can_read(d, user):
    return not d.read_perm or (user is not None and user.has_code(d.read_perm))


def can_edit(d, user):
    if d.field_type in ("formula", "autonumber", "readonly"):
        return False
    return can_read(d, user) and (not d.edit_perm or (user is not None and user.has_code(d.edit_perm)))


def _core_context(instance):
    ctx = {}
    if instance is None:
        return ctx
    for f in instance._meta.concrete_fields:
        if f.name in ("custom", "data") or f.name in SENSITIVE:
            continue
        v = getattr(instance, f.attname, None)
        if isinstance(v, (str, int, float, Decimal, bool, datetime.date)) or v is None:
            ctx[f.attname] = v
    for rel in ("product", "section", "supplier", "category", "lot"):
        obj = getattr(instance, rel, None) if hasattr(type(instance), rel) else None
        if obj is not None:
            for attr in ("name", "code", "sku"):
                if hasattr(obj, attr):
                    ctx[f"{rel}.{attr}"] = getattr(obj, attr)
            for k, v in (getattr(obj, "custom", None) or {}).items():
                ctx[f"{rel}.{k}"] = v
    return ctx


CORE_VARIABLES = {
    "product": ["internal_code", "name", "min_stock", "max_stock", "reference_price", "currency", "has_expiry",
                "requires_quarantine", "tests_per_kit", "category_id", "category.name", "brand_id", "brand.name",
                "storage_temperature_id", "storage_temperature.label"],
    "lot": ["lot_number", "serial_number", "internal_code", "expiry_date", "manufacture_date", "received_at", "unit_price",
            "currency", "quality_status", "product_id", "product.name", "product.internal_code"],
    "receipt": ["number", "received_at", "document_number", "purchase_order_number", "reception_temperature",
                "packaging_ok", "section_id", "supplier_id", "section.name", "supplier.name"],
    "movement": ["type", "quantity", "reason_label", "section_id", "product_id", "lot_id", "product.name", "lot.lot_number"],
    "transfer": ["number", "status", "origin_section_id", "dest_section_id"],
    "supplier": ["name", "tax_id", "email", "phone"],
    "purchase_order": ["number", "status", "currency", "expected_date", "supplier_id", "section_id", "supplier.name"],
    "purchase_request": ["number", "status", "section_id", "section.name"],
    "evaluation": ["number", "status", "lot_id", "lot.lot_number", "product.name"],
    "location": ["code", "name", "type", "section_id", "section.name"],
    "section": ["code", "name", "cost_center"],
    "user": ["username", "email", "first_name", "last_name"],
    "inventory": ["number", "status", "section_id"],
}


def available_variables(entity):
    """Nombres que una fórmula o condición de la entidad puede usar."""
    out = {d.key for d in FieldDefinition.objects.filter(entity=entity, archived=False)}
    if entity.startswith("mod:"):
        out |= {"number", "status", "section_id", "section.name", "estado"}
    else:
        out |= set(CORE_VARIABLES.get(entity, []))
        try:
            model = entity_model(entity)
            out |= {f.attname for f in model._meta.concrete_fields if f.name not in SENSITIVE and f.name != "custom"}
        except LookupError:
            pass
    return out


def build_context(defs, values, instance=None, extra=None):
    ctx = _core_context(instance)
    ctx.update(extra or {})
    for d in defs:
        ctx[d.key] = values.get(d.key)
    return ctx


def _coerce(d, v):
    t = d.field_type
    if v in EMPTY:
        return None
    if t in ("integer", "autonumber"):
        try:
            if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
                raise ValueError
            return int(str(v).strip())
        except (TypeError, ValueError):
            raise serializers.ValidationError("Debe ser un número entero.")
    if t in ("decimal", "percent", "money"):
        try:
            n = Decimal(str(v).strip().replace(",", "."))
        except InvalidOperation:
            raise serializers.ValidationError("Debe ser un número.")
        if t == "percent" and not (0 <= n <= 100):
            raise serializers.ValidationError("El porcentaje debe estar entre 0 y 100.")
        return formula.plain(n)
    if t == "date":
        try:
            return datetime.date.fromisoformat(str(v)[:10]).isoformat()
        except ValueError:
            raise serializers.ValidationError("Fecha inválida (use AAAA-MM-DD).")
    if t == "time":
        try:
            return datetime.time.fromisoformat(str(v)).isoformat(timespec="minutes")
        except ValueError:
            raise serializers.ValidationError("Hora inválida (use HH:MM).")
    if t == "datetime":
        try:
            return datetime.datetime.fromisoformat(str(v).replace("Z", "+00:00")).isoformat()
        except ValueError:
            raise serializers.ValidationError("Fecha y hora inválidas.")
    if t in ("checkbox", "switch"):
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        if s in ("1", "true", "sí", "si", "s", "yes", "verdadero", "x"):
            return True
        if s in ("0", "false", "no", "n", "falso"):
            return False
        raise serializers.ValidationError("Debe ser Sí o No.")
    if t in ("select", "radio"):
        valid = {str(o["value"]) for o in choices(d)}
        if str(v) not in valid:
            raise serializers.ValidationError(f"«{v}» no es una opción válida.")
        return str(v)
    if t == "multiselect":
        items = v if isinstance(v, list) else [x.strip() for x in str(v).split(",") if x.strip()]
        valid = {str(o["value"]) for o in choices(d)}
        bad = [str(x) for x in items if str(x) not in valid]
        if bad:
            raise serializers.ValidationError(f"Opciones no válidas: {', '.join(bad)}.")
        return [str(x) for x in items]
    if t == "email":
        if not EMAIL_RE.match(str(v)):
            raise serializers.ValidationError("Correo electrónico inválido.")
        return str(v).strip()
    if t == "url":
        if not URL_RE.match(str(v)):
            raise serializers.ValidationError("Dirección web inválida (debe comenzar con http:// o https://).")
        return str(v).strip()
    if t == "phone":
        if not PHONE_RE.match(str(v)):
            raise serializers.ValidationError("Teléfono inválido.")
        return str(v).strip()
    if t in ("file", "image"):
        from apps.core.models import Attachment
        try:
            att = Attachment.objects.get(pk=int(v))
        except (TypeError, ValueError, Attachment.DoesNotExist):
            raise serializers.ValidationError("Archivo adjunto inexistente.")
        if t == "image" and not att.content_type.startswith("image/"):
            raise serializers.ValidationError("El archivo debe ser una imagen.")
        return att.pk
    if t == "relation":
        try:
            pk = int(v)
        except (TypeError, ValueError):
            raise serializers.ValidationError("Seleccione un registro.")
        if d.relation_entity and not entity_model(d.relation_entity).objects.filter(pk=pk).exists():
            raise serializers.ValidationError("El registro relacionado no existe.")
        return pk
    if t == "table":
        if not isinstance(v, list):
            raise serializers.ValidationError("Debe ser una lista de filas.")
        cols = [c.get("key") for c in d.table_columns or [] if c.get("key")]
        rows = []
        for row in v:
            if not isinstance(row, dict):
                raise serializers.ValidationError("Cada fila debe tener columnas.")
            rows.append({c: row.get(c) for c in cols} if cols else row)
        return [r for r in rows if any(x not in EMPTY for x in r.values())]
    if t == "signature":
        return v if isinstance(v, dict) else None
    return str(v) if not isinstance(v, str) else v


def _rules(d, v, entity, instance):
    rules = d.validation or {}
    if v in EMPTY:
        return
    if d.field_type in ("integer", "decimal", "percent", "money"):
        n = Decimal(str(v))
        if rules.get("min") not in (None, "") and n < Decimal(str(rules["min"])):
            raise serializers.ValidationError(f"Debe ser mayor o igual a {rules['min']}.")
        if rules.get("max") not in (None, "") and n > Decimal(str(rules["max"])):
            raise serializers.ValidationError(f"Debe ser menor o igual a {rules['max']}.")
    if isinstance(v, str):
        if rules.get("max_length") and len(v) > int(rules["max_length"]):
            raise serializers.ValidationError(f"Máximo {rules['max_length']} caracteres.")
        if rules.get("min_length") and len(v) < int(rules["min_length"]):
            raise serializers.ValidationError(f"Mínimo {rules['min_length']} caracteres.")
        if rules.get("regex"):
            try:
                ok = re.fullmatch(rules["regex"], v)
            except re.error:
                ok = True
            if not ok:
                raise serializers.ValidationError(rules.get("regex_message") or "No cumple el formato requerido.")
    if d.field_type == "date" and (rules.get("min_date") or rules.get("max_date")):
        if rules.get("min_date") and v < rules["min_date"]:
            raise serializers.ValidationError(f"No puede ser anterior a {rules['min_date']}.")
        if rules.get("max_date") and v > rules["max_date"]:
            raise serializers.ValidationError(f"No puede ser posterior a {rules['max_date']}.")
    if rules.get("unique"):
        qs = entity_model(entity).objects.filter(**{f"{_column(entity)}__{d.key}": v})
        if entity.startswith("mod:"):
            qs = qs.filter(module__code=entity[4:])
        if instance is not None and instance.pk:
            qs = qs.exclude(pk=instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Ya existe otro registro con este valor.")


def _column(entity):
    return "data" if entity.startswith("mod:") else "custom"


def clean_values(entity, incoming, instance=None, user=None, section_id=None, category_id=None, extra_ctx=None,
                 partial=False):
    """Valida y normaliza los valores entrantes; devuelve el diccionario completo a guardar.

    Los campos que el usuario no puede editar conservan su valor anterior; los calculados se recalculan;
    los autoincrementales se asignan al crear."""
    incoming = incoming or {}
    if not isinstance(incoming, dict):
        raise serializers.ValidationError({"custom": "Formato inválido."})
    old = dict(getattr(instance, _column(entity), None) or {}) if instance is not None else {}
    defs = definitions(entity, section_id, category_id)
    by_key = {d.key: d for d in defs}
    unknown = sorted(k for k in incoming if k not in by_key)
    if unknown:
        raise serializers.ValidationError({"custom": f"Campos desconocidos: {', '.join(unknown)}."})
    values, errors = dict(old), {}
    for d in defs:
        if d.key in incoming and can_edit(d, user):
            try:
                values[d.key] = _coerce(d, incoming[d.key])
            except serializers.ValidationError as e:
                errors[d.key] = e.detail[0] if isinstance(e.detail, list) else e.detail
        elif instance is None and d.key not in values and d.default not in EMPTY and d.field_type not in ("formula",):
            try:
                values[d.key] = _coerce(d, d.default)
            except serializers.ValidationError:
                pass
    # Campos calculados (en orden: un calculado puede usar otro definido antes).
    for d in defs:
        if d.field_type == "formula" and d.formula:
            try:
                values[d.key] = formula.evaluate(d.formula, build_context(defs, values, instance, extra_ctx))
            except formula.FormulaError:
                values[d.key] = None
    ctx = build_context(defs, values, instance, extra_ctx)
    for d in defs:
        if d.key in errors:
            continue
        try:
            visible = formula.check(d.visible_if, ctx)
        except formula.FormulaError:
            visible = True
        if not visible:
            continue
        try:
            req = d.required or (bool(d.required_if.strip()) and formula.check(d.required_if, ctx))
        except formula.FormulaError:
            req = d.required
        v = values.get(d.key)
        if req and v in EMPTY and d.field_type not in ("formula", "autonumber", "readonly", "checkbox", "switch"):
            if partial and d.key not in incoming and instance is not None:
                continue
            errors[d.key] = "Este campo es obligatorio."
            continue
        try:
            _rules(d, v, entity, instance)
        except serializers.ValidationError as e:
            errors[d.key] = e.detail[0] if isinstance(e.detail, list) else e.detail
    if errors:
        raise serializers.ValidationError({"custom": {k: str(v) for k, v in errors.items()}})
    if instance is None or not getattr(instance, "pk", None):
        for d in defs:
            if d.field_type == "autonumber" and values.get(d.key) in EMPTY:
                values[d.key] = next_autonumber(d)
    return {k: v for k, v in values.items() if v not in (None, "") or k in by_key}


def next_autonumber(d):
    with transaction.atomic():
        locked = FieldDefinition.objects.select_for_update().get(pk=d.pk)
        n = locked.next_number
        locked.next_number = n + 1
        locked.save(update_fields=["next_number"])
    prefix = (d.validation or {}).get("prefix", "")
    width = int((d.validation or {}).get("width") or 0)
    return f"{prefix}{str(n).zfill(width)}" if prefix or width else n


def readable(entity, values, user, section_id=None, category_id=None):
    if not values:
        return {}
    defs = {d.key: d for d in definitions(entity, section_id, category_id, include_inactive=True)}
    return {k: v for k, v in values.items() if k not in defs or can_read(defs[k], user)}


def display_value(d, v):
    """Texto legible para informes, exportaciones y etiquetas."""
    if v in EMPTY:
        return ""
    if d.field_type in ("checkbox", "switch"):
        return "Sí" if v else "No"
    if d.field_type in ("select", "radio", "multiselect"):
        labels = {str(o["value"]): o.get("label", o["value"]) for o in choices(d)}
        items = v if isinstance(v, list) else [v]
        return ", ".join(str(labels.get(str(x), x)) for x in items)
    if d.field_type == "date":
        try:
            return datetime.date.fromisoformat(v).strftime("%d-%m-%Y")
        except (TypeError, ValueError):
            return str(v)
    if d.field_type == "table":
        return f"{len(v)} fila(s)"
    if d.field_type == "signature":
        return f"{v.get('name', '')} {v.get('at', '')[:16]}".strip()
    return str(v)


class CustomFieldsMixin(serializers.Serializer):
    """Agrega `custom` a un serializador de modelo con validación según las definiciones vigentes."""

    custom_entity = None
    custom = serializers.JSONField(required=False)

    def _scope(self, attrs=None):
        attrs = attrs or {}
        inst = self.instance if not isinstance(self.instance, (list, tuple)) else None

        def pick(name):
            if name in attrs:
                v = attrs[name]
                return getattr(v, "pk", v)
            return getattr(inst, f"{name}_id", None) if inst is not None else None

        category = pick("category")
        product = attrs.get("product") or (getattr(inst, "product", None) if inst is not None and hasattr(type(inst), "product") else None)
        if category is None and product is not None:
            category = getattr(product, "category_id", None)
        return pick("section"), category

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "custom" in attrs or self.instance is None:
            request = self.context.get("request")
            section, category = self._scope(attrs)
            attrs["custom"] = clean_values(
                self.custom_entity, attrs.get("custom") or {}, instance=self.instance,
                user=getattr(request, "user", None), section_id=section, category_id=category,
                extra_ctx={k: getattr(v, "pk", v) for k, v in attrs.items() if k != "custom" and not isinstance(v, (list, dict))},
                partial=self.partial,
            )
        return attrs

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if "custom" in data:
            request = self.context.get("request")
            data["custom"] = readable(self.custom_entity, data.get("custom") or {}, getattr(request, "user", None))
        return data


class CustomFieldFilter:
    """Filtro `cf_<clave>=valor` (también `cf_<clave>__gte`, `__lte`, `__contains`) sobre campos personalizados."""

    OPS = {"gte", "lte", "gt", "lt", "contains", "isnull"}

    def filter_queryset(self, request, queryset, view):
        params = {k: v for k, v in request.query_params.items() if k.startswith("cf_")}
        if not params:
            return queryset
        ser = getattr(view, "serializer_class", None)
        entity = getattr(ser, "custom_entity", None) or getattr(view, "custom_entity", None)
        if not entity:
            return queryset
        column = _column(entity)
        defs = {d.key: d for d in definitions(entity)}
        user = request.user
        for raw, value in params.items():
            key, _, op = raw[3:].partition("__")
            d = defs.get(key)
            if d is None or not can_read(d, user):
                continue
            path = f"{column}__{key}"
            if op == "isnull":
                truthy = value.lower() in ("1", "true", "si", "sí")
                queryset = queryset.filter(**{f"{path}__isnull": truthy}) if truthy else queryset.exclude(**{f"{path}__isnull": True})
                continue
            if d.field_type in ("integer", "decimal", "percent", "money", "autonumber"):
                try:
                    val = Decimal(value.replace(",", "."))
                    val = int(val) if val == val.to_integral() else float(val)
                except InvalidOperation:
                    continue
            elif d.field_type in ("checkbox", "switch"):
                val = value.lower() in ("1", "true", "si", "sí")
            else:
                val = value
            if d.field_type == "multiselect" and not op:
                queryset = queryset.filter(**{f"{path}__contains": [val]})
            elif op == "contains" and d.field_type in ("text", "textarea", "richtext", "barcode", "qr", "email", "url", "phone"):
                queryset = queryset.filter(**{f"{path}__icontains": val})
            elif op in self.OPS - {"contains"}:
                queryset = queryset.filter(**{f"{path}__{op}": val})
            else:
                queryset = queryset.filter(**{path: val})
        return queryset

    def get_schema_operation_parameters(self, view):
        return []

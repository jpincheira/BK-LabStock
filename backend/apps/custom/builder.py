"""Fuentes de datos para el diseñador de informes y los tableros (36.11, 36.12).

Cada fuente declara sus columnas disponibles (incluidos los campos personalizados de las entidades
relacionadas) y su alcance por sección; un informe o un widget nunca ve datos fuera de las secciones
del usuario ni columnas de precio sin `products.view_prices`."""
import datetime
from decimal import Decimal

from django.apps import apps as django_apps
from django.db.models import Q
from django.utils import timezone

from apps.core.exceptions import BusinessError

from .fields import definitions, display_value

PRICE = "products.view_prices"
MAX_ROWS = 50000


def _choices(model_label, field):
    model = django_apps.get_model(model_label)
    return dict(model._meta.get_field(field).choices or [])


def _sources():
    q_lot = lambda: _choices("inventory.Lot", "quality_status")  # noqa: E731
    return {
        "stock": {
            "label": "Existencias (lote por ubicación)", "model": "inventory.StockBalance", "perm": "inventory.view",
            "section": "section_id", "category": "product__category_id", "date": None,
            "base": lambda qs: qs.filter(quantity__gt=0),
            "fields": [
                ("section", "Sección", "section__name", "text"), ("product_code", "Código", "product__internal_code", "text"),
                ("product", "Producto", "product__name", "text"), ("category", "Categoría", "product__category__name", "text"),
                ("lot", "Lote", "lot__lot_number", "text"), ("expiry", "Vencimiento", "lot__expiry_date", "date"),
                ("quality", "Estado del lote", "lot__quality_status", "choice", q_lot),
                ("location", "Ubicación", "location__code", "text"), ("quantity", "Cantidad", "quantity", "number"),
                ("unit", "Unidad", "product__unit__name", "text"),
                ("unit_price", "Precio unitario", "lot__unit_price", "number", None, PRICE),
                ("currency", "Moneda", "lot__currency", "text", None, PRICE),
                ("supplier", "Proveedor", "lot__supplier__name", "text"),
            ],
            "custom": [("product", "product__custom", "Producto"), ("lot", "lot__custom", "Lote"),
                       ("section", "section__custom", "Sección"), ("location", "location__custom", "Ubicación")],
        },
        "lots": {
            "label": "Lotes", "model": "inventory.Lot", "perm": "inventory.view",
            "section": "balances__section_id", "category": "product__category_id", "date": "received_at",
            "fields": [
                ("internal_code", "Código interno", "internal_code", "text"), ("product", "Producto", "product__name", "text"),
                ("product_code", "Código de producto", "product__internal_code", "text"),
                ("category", "Categoría", "product__category__name", "text"), ("lot", "Lote", "lot_number", "text"),
                ("expiry", "Vencimiento", "expiry_date", "date"), ("received", "Recepción", "received_at", "date"),
                ("quality", "Estado", "quality_status", "choice", q_lot), ("supplier", "Proveedor", "supplier__name", "text"),
                ("unit_price", "Precio unitario", "unit_price", "number", None, PRICE),
                ("currency", "Moneda", "currency", "text", None, PRICE),
            ],
            "custom": [("lot", "custom", "Lote"), ("product", "product__custom", "Producto")],
        },
        "products": {
            "label": "Productos", "model": "catalog.Product", "perm": "products.view", "section": None,
            "category": "category_id", "date": None,
            "fields": [
                ("code", "Código", "internal_code", "text"), ("name", "Nombre", "name", "text"),
                ("category", "Categoría", "category__name", "text"), ("brand", "Marca", "brand__name", "text"),
                ("catalog_number", "N.º de catálogo", "catalog_number", "text"),
                ("unit", "Unidad", "unit__name", "text"), ("min_stock", "Stock mínimo", "min_stock", "number"),
                ("max_stock", "Stock máximo", "max_stock", "number"),
                ("storage_temperature", "Temperatura de almacenamiento", "storage_temperature__label", "text"),
                ("regulatory_class", "Clasificación IVD/RUO", "regulatory_class", "text"),
                ("reference_price", "Precio de referencia", "reference_price", "number", None, PRICE),
                ("active", "Activo", "is_active", "bool"),
            ],
            "custom": [("product", "custom", "Producto")],
        },
        "movements": {
            "label": "Movimientos", "model": "inventory.StockMovement", "perm": "movements.view",
            "section": "section_id", "category": "product__category_id", "date": "created_at",
            "fields": [
                ("date", "Fecha", "created_at", "datetime"),
                ("type", "Tipo", "type", "choice", lambda: _choices("inventory.StockMovement", "type")),
                ("section", "Sección", "section__name", "text"), ("product", "Producto", "product__name", "text"),
                ("category", "Categoría", "product__category__name", "text"), ("lot", "Lote", "lot__lot_number", "text"),
                ("quantity", "Cantidad", "quantity", "number"), ("reason", "Motivo", "reason_label", "text"),
                ("equipment", "Equipo", "equipment__label", "text"), ("user", "Usuario", "user__username", "text"),
                ("unit_price", "Precio unitario", "unit_price", "number", None, PRICE),
            ],
            "custom": [("movement", "custom", "Movimiento"), ("product", "product__custom", "Producto"),
                       ("lot", "lot__custom", "Lote")],
        },
        "receipts": {
            "label": "Ingresos", "model": "inventory.Receipt", "perm": "receipts.view",
            "section": "section_id", "category": None, "date": "received_at",
            "fields": [
                ("number", "Número", "number", "text"), ("date", "Fecha", "received_at", "date"),
                ("section", "Sección", "section__name", "text"), ("supplier", "Proveedor", "supplier__name", "text"),
                ("document", "Documento", "document_number", "text"), ("po", "Orden de compra", "purchase_order_number", "text"),
                ("user", "Recibido por", "received_by__username", "text"),
            ],
            "custom": [("receipt", "custom", "Ingreso")],
        },
        "purchase_orders": {
            "label": "Órdenes de compra", "model": "purchasing.PurchaseOrder", "perm": "purchasing.view",
            "section": "section_id", "category": None, "date": "created_at",
            "fields": [
                ("number", "Número", "number", "text"), ("supplier", "Proveedor", "supplier__name", "text"),
                ("section", "Sección", "section__name", "text"),
                ("status", "Estado", "status", "choice", lambda: _choices("purchasing.PurchaseOrder", "status")),
                ("expected", "Entrega estimada", "expected_date", "date"), ("date", "Creación", "created_at", "datetime"),
            ],
            "custom": [("purchase_order", "custom", "Orden")],
        },
    }


def module_source(module):
    statuses = {s["key"]: s.get("label", s["key"]) for s in module.statuses or []}
    return {
        "label": f"Módulo: {module.name}", "model": "custom.CustomRecord", "perm": module.perm("view"),
        "section": "section_id", "category": None, "date": "created_at",
        "base": lambda qs: qs.filter(module=module, archived=False),
        "fields": [
            ("number", "Número", "number", "text"), ("status", "Estado", "status", "choice", lambda: statuses),
            ("section", "Sección", "section__name", "text"), ("date", "Creación", "created_at", "datetime"),
            ("user", "Creado por", "created_by__username", "text"),
        ],
        "custom": [(module.entity, "data", "")],
    }


def get_source(code):
    if code.startswith("mod:"):
        from .models import CustomModule
        module = CustomModule.objects.filter(code=code[4:], archived=False).first()
        if module is None:
            raise BusinessError("El módulo de la fuente de datos no existe.")
        return module_source(module)
    src = _sources().get(code)
    if src is None:
        raise BusinessError("Fuente de datos desconocida.")
    return src


def source_list(user):
    from .models import CustomModule
    out = [(k, s) for k, s in _sources().items()]
    out += [(m.entity, module_source(m)) for m in CustomModule.objects.filter(archived=False, is_active=True)]
    return [{"code": k, "label": s["label"], "fields": source_fields(s, user)} for k, s in out
            if user.has_code(s["perm"])]


def source_fields(src, user):
    """Columnas disponibles: {key, label, type, path, defn?}."""
    out = []
    for f in src["fields"]:
        key, label, path, typ = f[:4]
        choices = f[4] if len(f) > 4 else None
        perm = f[5] if len(f) > 5 else None
        if perm and not user.has_code(perm):
            continue
        out.append({"key": key, "label": label, "type": typ, "path": path, "choices": choices})
    for entity, prefix, title in src.get("custom", []):
        for d in definitions(entity, include_inactive=False):
            if not d.in_reports or d.hidden or (d.read_perm and not user.has_code(d.read_perm)):
                continue
            typ = "number" if d.field_type in ("integer", "decimal", "percent", "money", "autonumber") else \
                "date" if d.field_type == "date" else "bool" if d.field_type in ("checkbox", "switch") else "custom"
            key = f"{entity.replace(':', '_')}.{d.key}"
            out.append({"key": key, "label": f"{title}: {d.label}" if title else d.label, "type": typ,
                        "path": f"{prefix}__{d.key}", "defn": d})
    return out


OPS = {"eq": "", "ne": "", "gt": "__gt", "gte": "__gte", "lt": "__lt", "lte": "__lte", "contains": "__icontains",
       "in": "__in", "isnull": "__isnull", "notnull": "__isnull"}


def _apply_filter(qs, f, fields):
    meta = fields.get(f.get("field"))
    op = f.get("op") or "eq"
    if meta is None or op not in OPS:
        return qs
    val = f.get("value")
    if op == "in" and isinstance(val, str):
        val = [v.strip() for v in val.split(",") if v.strip()]
    if meta["type"] == "number" and op not in ("in", "isnull", "notnull", "contains"):
        try:
            val = Decimal(str(val).replace(",", "."))
            val = int(val) if val == val.to_integral() and meta.get("defn") else val
        except Exception:
            return qs
    if meta["type"] == "bool" and op in ("eq", "ne"):
        val = str(val).lower() in ("1", "true", "sí", "si")
    if isinstance(val, str) and val.startswith("hoy"):
        # «hoy», «hoy+30», «hoy-7» para filtros relativos de fecha
        try:
            days = int(val[3:] or 0)
        except ValueError:
            days = 0
        val = timezone.localdate() + datetime.timedelta(days=days)
        if meta.get("defn"):
            val = val.isoformat()
    if op == "isnull":
        return qs.filter(**{f"{meta['path']}__isnull": True})
    if op == "notnull":
        return qs.filter(**{f"{meta['path']}__isnull": False})
    lookup = meta["path"] + OPS[op]
    return qs.exclude(**{lookup: val}) if op == "ne" else qs.filter(**{lookup: val})


def base_queryset(src, user, params=None, filters=()):
    params = params or {}
    if not user.has_code(src["perm"]):
        raise BusinessError("No tiene permiso para consultar esta fuente de datos.")
    model = django_apps.get_model(src["model"])
    qs = model.objects.all()
    if src.get("base"):
        qs = src["base"](qs)
    if src.get("section"):
        from apps.inventory.models import StockBalance, StockMovement
        from apps.organization import rules as R

        ids = user.section_ids()
        if src["section"] == "section_id" and model in (StockBalance, StockMovement):
            # 1.7.0: el stock compartido no tiene sección; su visibilidad la da la autorización del producto.
            if ids is not None:
                qs = qs.filter(R.stock_scope_q(user, movements=model is StockMovement))
            if params.get("section"):
                sid = params["section"]
                qs = qs.filter(Q(consumer_section_id=sid) | Q(consumer_section__isnull=True, section_id=sid)) \
                    if model is StockMovement else qs.filter(R.section_stock_q(sid))
        else:
            if ids is not None:
                qs = qs.filter(**{f"{src['section']}__in": ids})
            if params.get("section"):
                qs = qs.filter(**{src["section"]: params["section"]})
    if params.get("category") and src.get("category"):
        qs = qs.filter(**{src["category"]: params["category"]})
    if src.get("date"):
        suffix = "__date" if src["date"] == "created_at" else ""
        if params.get("date_from"):
            qs = qs.filter(**{f"{src['date']}{suffix}__gte": params["date_from"]})
        if params.get("date_to"):
            qs = qs.filter(**{f"{src['date']}{suffix}__lte": params["date_to"]})
    fields = {f["key"]: f for f in source_fields(src, user)}
    for f in filters or []:
        qs = _apply_filter(qs, f, fields)
    if src.get("section") and "__" in src["section"]:
        qs = qs.distinct()
    return qs, fields


def _fmt(meta, v):
    if v is None:
        return ""
    if meta.get("defn") is not None:
        return display_value(meta["defn"], v)
    t = meta["type"]
    if t == "choice":
        return (meta["choices"]() if callable(meta["choices"]) else meta["choices"] or {}).get(v, v)
    if t == "bool":
        return "Sí" if v else "No"
    if t == "date" and isinstance(v, datetime.date):
        return v
    if t == "datetime" and isinstance(v, datetime.datetime):
        return timezone.localtime(v).strftime("%d-%m-%Y %H:%M")
    return v


def _num(v):
    if v in (None, ""):
        return None
    try:
        return Decimal(str(v))
    except Exception:
        return None


def aggregate(fn, values):
    nums = [n for n in (_num(v) for v in values) if n is not None]
    if fn == "count":
        return len(values)
    if fn == "count_distinct":
        return len({str(v) for v in values if v not in (None, "")})
    if not nums:
        return None
    if fn == "sum":
        return sum(nums)
    if fn == "avg":
        return (sum(nums) / len(nums)).quantize(Decimal("0.01"))
    if fn == "min":
        return min(nums)
    if fn == "max":
        return max(nums)
    raise BusinessError("Función de agregación no válida.")


AGG_LABELS = {"sum": "Suma", "count": "Cantidad de registros", "count_distinct": "Distintos", "avg": "Promedio",
              "min": "Mínimo", "max": "Máximo"}


def run(source, user, *, columns=(), filters=(), group_by="", aggregates=(), order_by="", params=None, limit=MAX_ROWS):
    """Devuelve (encabezados, filas) listos para la vista previa y las exportaciones."""
    src = get_source(source)
    qs, fields = base_queryset(src, user, params, filters)
    if group_by:
        g = fields.get(group_by)
        if g is None:
            raise BusinessError("Campo de agrupación no disponible.")
        aggs = [a for a in aggregates or [] if a.get("fn") == "count" or a.get("field") in fields] or [{"fn": "count"}]
        paths = {g["path"]} | {fields[a["field"]]["path"] for a in aggs if a.get("field") in fields}
        groups = {}
        for row in qs.values(*paths)[:limit * 4]:
            key = _fmt(g, row[g["path"]])
            groups.setdefault(key, []).append(row)
        header = [g["label"]] + [a.get("label") or f"{AGG_LABELS.get(a['fn'], a['fn'])}"
                                 f"{' de ' + fields[a['field']]['label'] if a.get('field') in fields else ''}" for a in aggs]
        rows = []
        for key, items in groups.items():
            rows.append([key] + [aggregate(a["fn"], [r[fields[a["field"]]["path"]] for r in items]
                                           if a.get("field") in fields else items) for a in aggs])
        desc = order_by.startswith("-")
        idx = 1 if order_by.lstrip("-") == "value" else 0
        rows.sort(key=lambda r: (r[idx] is None, r[idx] if idx else str(r[idx])), reverse=desc)
        return header, rows[:limit]
    cols = [fields[c] for c in columns if c in fields] or list(fields.values())[:8]
    if order_by and order_by.lstrip("-") in fields:
        path = fields[order_by.lstrip("-")]["path"]
        qs = qs.order_by(f"-{path}" if order_by.startswith("-") else path)
    else:
        qs = qs.order_by("-pk")
    data = qs.values_list(*[c["path"] for c in cols])[:limit]
    return [c["label"] for c in cols], [[_fmt(c, v) for c, v in zip(cols, row)] for row in data]


def describe_source(source, user):
    src = get_source(source)
    return [{"key": f["key"], "label": f["label"], "type": f["type"]} for f in source_fields(src, user)]

"""Migración del catálogo de la versión 1.1.0 a la 1.2.0 (marcas, proveedores y listas configurables).

El mismo plan sirve a dos usos:

* `manage.py analizar_migracion_catalogo` lo calcula sobre una base aún en 1.1.0, sin modificar nada,
  y lo entrega como planilla para revisarlo antes de actualizar.
* La migración `catalog.0006` lo calcula y lo aplica dentro de la transacción de la actualización.

Se lee la base con SQL directo (las columnas antiguas no existen en los modelos actuales) y todas las
decisiones dudosas quedan como «requiere revisión» en lugar de resolverse por suposición.
"""
import difflib
import json
import re
from decimal import Decimal

from .models import clean_name, normalize_name

# ---------------------------------------------------------------- listas iniciales (datos, no lógica)
# Se crean una sola vez en la base de datos; desde ahí el administrador las cambia en Categorías y listas.
TEMPERATURES = [
    ("temperatura_ambiente", "Temperatura ambiente", None, None),
    ("15_a_25", "15 a 25 °C", 15, 25),
    ("15_a_30", "15 a 30 °C", 15, 30),
    ("2_a_8", "2 a 8 °C", 2, 8),
    ("menos_20", "-20 °C", -25, -15),
    ("menos_80", "-80 °C", -90, -60),
    ("no_controlada", "No requiere temperatura controlada", None, None),
    ("segun_fabricante", "Según indicaciones del fabricante", None, None),
]
EQUIPMENT = ["CFX Opus 96 Dx", "CFX96", "MiSeq", "NextSeq 550Dx", "SeqStudio", "cobas 5800"]
METHODOLOGIES = ["PCR en tiempo real", "PCR convencional", "Secuenciación NGS", "Secuenciación Sanger", "MLPA",
                 "Microarray", "Extracción de ácidos nucleicos", "Electroforesis capilar"]
ENTRY_REASONS = ["Compra", "Donación", "Devolución", "Préstamo", "Ajuste"]

LISTS = {
    "temperaturas_almacenamiento": "Temperaturas de almacenamiento",
    "equipos": "Equipos",
    "metodologias": "Metodologías",
    "motivos_ingreso": "Motivos de ingreso",
}

# Palabras que indican una metodología (y no un equipo) al clasificar el texto libre anterior.
METHOD_HINTS = ("pcr", "secuenci", "extracci", "electrofor", "mlpa", "microarray", "elisa", "inmuno", "cultivo",
                "hibridaci", "western", "citometr", "ngs", "sanger", "metodolog", "tecnica", "técnica", "ensayo",
                "amplificaci", "genotip", "fish")

REMOVED_FIELDS = ("manufacturer", "brand", "reorder_point", "lead_time_days", "temp_min", "temp_max",
                  "compatible_equipment", "criticality")
CRITICALITY = {"low": "Baja", "medium": "Media", "high": "Alta", "critical": "Crítica"}


def slug(text):
    from .models import normalize_name as n
    return re.sub(r"[^a-z0-9]+", "_", n(text)).strip("_")[:60] or "opcion"


def fmt_temp(v):
    if v is None:
        return None
    d = Decimal(str(v))
    return f"{d.normalize():f}".replace(".", ",")


def temp_label(tmin, tmax):
    if tmin is not None and tmax is not None:
        return f"{fmt_temp(tmin)} a {fmt_temp(tmax)} °C" if tmin != tmax else f"{fmt_temp(tmin)} °C"
    if tmax is not None:
        return f"Hasta {fmt_temp(tmax)} °C"
    return f"Desde {fmt_temp(tmin)} °C"


def split_items(text):
    return [clean_name(p) for p in re.split(r"[,;\n\r]+", text or "") if clean_name(p)]


def is_methodology(label):
    n = normalize_name(label)
    return any(h in n for h in METHOD_HINTS)


# ---------------------------------------------------------------- lectura de la base

def _table_columns(cursor, table):
    cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_name = %s", [table])
    return {r[0] for r in cursor.fetchall()}


def _rows(cursor, sql, params=None):
    cursor.execute(sql, params or [])
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, r)) for r in cursor.fetchall()]


def legacy_columns_present(cursor):
    return {"manufacturer", "temp_min", "criticality"} <= _table_columns(cursor, "catalog_product")


def _options(cursor):
    """Opciones existentes por lista: {código de lista: [{id, code, label, behavior}]}."""
    out = {code: [] for code in LISTS}
    if not _table_columns(cursor, "core_optionitem"):
        return out
    for r in _rows(cursor, """SELECT i.id, i.code, i.label, i.behavior, l.code AS list_code
                               FROM core_optionitem i JOIN core_optionlist l ON l.id = i.option_list_id
                               WHERE l.code = ANY(%s)""", [list(LISTS)]):
        b = r["behavior"]
        r["behavior"] = json.loads(b) if isinstance(b, str) else (b or {})
        out[r.pop("list_code")].append(r)
    return out


# ---------------------------------------------------------------- plan

def build_plan(cursor):
    """Calcula qué hará la migración. No escribe en la base."""
    if not legacy_columns_present(cursor):
        raise RuntimeError("La base de datos ya no tiene los campos de la versión 1.1.0: la migración del "
                           "catálogo ya se aplicó.")
    products = _rows(cursor, """SELECT id, internal_code, name, manufacturer, brand, temp_min, temp_max,
                                       compatible_equipment, lead_time_days, reorder_point, min_stock, criticality
                                FROM catalog_product ORDER BY internal_code""")
    links = _rows(cursor, """SELECT ps.id AS link_id, ps.product_id, ps.supplier_id, ps.is_preferred, s.legal_name,
                                    s.trade_name, s.lead_time_days, s.is_active
                             FROM catalog_productsupplier ps JOIN catalog_supplier s ON s.id = ps.supplier_id
                             ORDER BY ps.id""")
    by_product = {}
    for link in links:
        link["supplier_name"] = link["trade_name"] or link["legal_name"]
        by_product.setdefault(link["product_id"], []).append(link)
    options = _options(cursor)
    existing_brands = {}
    if _table_columns(cursor, "catalog_brand"):
        existing_brands = {r["normalized_name"]: r["name"] for r in _rows(cursor, "SELECT name, normalized_name FROM catalog_brand")}

    plan = {"brands": {}, "products": [], "options": [], "supplier_brands": [], "reviews": [], "custom": []}

    # Marcas: una por nombre normalizado; la variante más frecuente es el nombre que se conserva.
    variants = {}
    for p in products:
        text = clean_name(p["brand"]) or clean_name(p["manufacturer"])
        if text:
            variants.setdefault(normalize_name(text), {}).setdefault(text, 0)
            variants[normalize_name(text)][text] += 1
    for key, names in variants.items():
        chosen = existing_brands.get(key) or sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        plan["brands"][key] = {"name": chosen, "variants": sorted(names), "exists": key in existing_brands}
    keys = sorted(plan["brands"])
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            ratio = difflib.SequenceMatcher(None, a, b).ratio()
            if ratio >= 0.85 or (len(a) >= 4 and len(b) >= 4 and (b.startswith(a + " ") or a.startswith(b + " "))):
                plan["reviews"].append({
                    "entity": "brand", "object": f"{plan['brands'][a]['name']} / {plan['brands'][b]['name']}",
                    "field": "brand", "old_value": "", "reason":
                    "Marcas con nombres parecidos: confirme si son la misma y, si corresponde, reasigne los reactivos "
                    "y desactive la sobrante."})
    for key, info in plan["brands"].items():
        if len(info["variants"]) > 1:
            plan["reviews"].append({"entity": "brand", "object": info["name"], "field": "brand",
                                    "old_value": " | ".join(info["variants"]), "consolidated": True,
                                    "reason": "Se consolidaron variantes del mismo nombre en una sola marca."})

    # Opciones de listas que ya existen (para emparejar el texto libre anterior).
    def dkey(lim):
        return tuple(None if v is None else Decimal(str(v)) for v in lim)

    temp_by_limits = {dkey((tmin, tmax)): label for _, label, tmin, tmax in TEMPERATURES
                      if tmin is not None or tmax is not None}
    for o in options["temperaturas_almacenamiento"]:
        lim = (o["behavior"].get("temp_min"), o["behavior"].get("temp_max"))
        if lim != (None, None):
            temp_by_limits[dkey(lim)] = o["label"]
    known_items = {}  # normalizado → (lista, etiqueta)
    for lst in ("equipos", "metodologias"):
        for o in options[lst]:
            known_items[normalize_name(o["label"])] = (lst, o["label"])
    for label in EQUIPMENT:
        known_items.setdefault(normalize_name(label), ("equipos", label))
    for label in METHODOLOGIES:
        known_items.setdefault(normalize_name(label), ("metodologias", label))
    new_options = {}  # (lista, normalizado) → opción nueva

    def new_option(lst, label, limits=None):
        key = (lst, normalize_name(label))
        if key not in new_options:
            new_options[key] = {"list": lst, "label": label, "limits": limits}
            plan["options"].append(new_options[key])
        return new_options[key]

    for p in products:
        repr_ = f"{p['internal_code']} · {p['name']}"
        item = {"id": p["id"], "repr": repr_, "brand": None, "temperature": None, "equipment": [],
                "methodologies": [], "preferred_link": None, "records": []}

        def record(field, old, new="", action="", review=""):
            item["records"].append({"field": field, "old_value": "" if old is None else str(old), "new_value": new,
                                    "action": action, "needs_review": bool(review), "reason": review})

        plinks = by_product.get(p["id"], [])
        brand_text, manufacturer = clean_name(p["brand"]), clean_name(p["manufacturer"])
        # Marca
        if brand_text:
            item["brand"] = plan["brands"][normalize_name(brand_text)]["name"]
            record("brand", p["brand"], item["brand"], "Asociado a la marca del registro maestro.")
        elif manufacturer:
            item["brand"] = plan["brands"][normalize_name(manufacturer)]["name"]
        # Fabricante: nunca se convierte en proveedor.
        if manufacturer:
            if not brand_text:
                record("manufacturer", p["manufacturer"], item["brand"], "El fabricante se usó como marca.",
                       "El reactivo no tenía marca: se propuso el fabricante como marca. Confirme que corresponde."
                       + ("" if plinks else " Además no tiene proveedores: asocie el proveedor que lo vende "
                                            "(el fabricante no se asume como proveedor)."))
            elif not plinks:
                record("manufacturer", p["manufacturer"], "", "Conservado en este registro.",
                       "Tiene fabricante pero ningún proveedor asociado. Asocie el proveedor que lo vende "
                       "(el fabricante no se asume como proveedor).")
            else:
                record("manufacturer", p["manufacturer"], "", "Conservado en este registro.")
        # Proveedores y asociaciones proveedor–marca (relación comercial ya conocida)
        if item["brand"]:
            for link in plinks:
                plan["supplier_brands"].append({"supplier_id": link["supplier_id"], "supplier": link["supplier_name"],
                                                "brand": item["brand"], "product": repr_})
        preferred = [link for link in plinks if link["is_preferred"]]
        if len(preferred) == 1:
            item["preferred_link"] = preferred[0]["link_id"]
        elif len(preferred) > 1:
            item["preferred_link"] = preferred[0]["link_id"]
            record("preferred_supplier", ", ".join(link["supplier_name"] for link in preferred),
                   preferred[0]["supplier_name"], "Se dejó un solo proveedor preferente.",
                   "Tenía más de un proveedor preferente; se dejó el primero. Confirme cuál corresponde.")
        elif len(plinks) == 1:
            item["preferred_link"] = plinks[0]["link_id"]
            record("preferred_supplier", "", plinks[0]["supplier_name"], "Único proveedor: quedó como preferente.")
        elif len(plinks) > 1:
            record("preferred_supplier", "", "", "Sin proveedor preferente.",
                   "Tiene varios proveedores y ninguno preferente: elija uno para las estimaciones de reposición.")
        pref = next((link for link in plinks if link["link_id"] == item["preferred_link"]), None)
        # Temperatura
        tmin, tmax = p["temp_min"], p["temp_max"]
        if tmin is not None or tmax is not None:
            old = f"{fmt_temp(tmin) or '…'} a {fmt_temp(tmax) or '…'} °C"
            label = temp_by_limits.get((tmin, tmax))
            if label:
                item["temperature"] = label
                record("temperature", old, label, "Asociada a una temperatura existente con los mismos límites.")
            else:
                label = temp_label(tmin, tmax)
                new_option("temperaturas_almacenamiento", label, (tmin, tmax))
                temp_by_limits[(tmin, tmax)] = label
                item["temperature"] = label
                record("temperature", old, label, "Se creó una temperatura nueva con esos límites.",
                       "No había una temperatura equivalente; se creó una nueva. Verifique si corresponde a una "
                       "de las opciones habituales.")
        # Equipos y metodologías
        for part in split_items(p["compatible_equipment"]):
            key = normalize_name(part)
            if key in known_items:
                lst, label = known_items[key]
                (item["equipment"] if lst == "equipos" else item["methodologies"]).append(label)
                review = ""
            else:
                lst = "metodologias" if is_methodology(part) else "equipos"
                new_option(lst, part)
                known_items[key] = (lst, part)
                (item["equipment"] if lst == "equipos" else item["methodologies"]).append(part)
                review = (f"Se creó «{part}» en {LISTS[lst]}. Confirme la lista (puede moverse a "
                          f"{LISTS['metodologias' if lst == 'equipos' else 'equipos']} desde Categorías y listas).")
            record("compatible_equipment", part, f"{LISTS[lst]}: {known_items[key][1]}", "Asociado.", review)
        if p["compatible_equipment"] and not split_items(p["compatible_equipment"]):
            record("compatible_equipment", p["compatible_equipment"], "", "Texto sin elementos reconocibles.",
                   "Revise el texto anterior y asocie equipos o metodologías a mano.")
        # Tiempo de reposición (queda en el proveedor)
        if p["lead_time_days"] is not None:
            sup_lead = pref["lead_time_days"] if pref else None
            if pref is None:
                review = "El reactivo no tiene proveedor preferente: el tiempo de reposición quedará «No configurado»."
            elif sup_lead is None:
                review = (f"El proveedor {pref['supplier_name']} no tiene tiempo habitual de entrega: configúrelo "
                          f"(el reactivo tenía {p['lead_time_days']} días).")
            elif sup_lead != p["lead_time_days"]:
                review = (f"El reactivo tenía {p['lead_time_days']} días y el proveedor {pref['supplier_name']} "
                          f"tiene {sup_lead}. Desde ahora se usa el del proveedor.")
            else:
                review = ""
            record("lead_time_days", p["lead_time_days"], "" if sup_lead is None else str(sup_lead),
                   "Retirado del catálogo; se usa el tiempo de entrega del proveedor.", review)
        # Punto de reposición
        if p["reorder_point"] is not None:
            review = ""
            if p["reorder_point"] > (p["min_stock"] or 0):
                review = (f"El punto de reposición ({fmt_temp(p['reorder_point'])}) era mayor que el stock mínimo "
                          f"({fmt_temp(p['min_stock'])}): las alertas y sugerencias avisarán más tarde. "
                          "Ajuste el stock mínimo si corresponde.")
            record("reorder_point", fmt_temp(p["reorder_point"]), f"Stock mínimo {fmt_temp(p['min_stock'])}",
                   "Retirado; se usa el stock mínimo.", review)
        if p["criticality"]:
            record("criticality", CRITICALITY.get(p["criticality"], p["criticality"]), "",
                   "Campo retirado; no controlaba la cuarentena ni la liberación de lotes.")
        plan["products"].append(item)

    plan["custom"] = scan_custom(cursor)
    return plan


CUSTOM_PATTERN = re.compile(r"\b(reorder_point|lead_time_days|criticality|temp_min|temp_max|compatible_equipment|manufacturer)\b")


def scan_custom(cursor):
    """Configuraciones de usuario (fórmulas, automatizaciones, informes, vistas) que nombran campos retirados."""
    sources = [
        ("custom_fielddefinition", "Campo personalizado", "label", ["formula", "visible_if", "required_if"]),
        ("custom_automationrule", "Automatización", "name", ["condition", "params", "actions"]),
        ("custom_reportdefinition", "Informe diseñado", "name", ["columns", "filters", "group_by", "aggregates", "order_by"]),
        ("custom_dashboarddefinition", "Tablero", "name", ["widgets"]),
        ("custom_savedview", "Vista guardada", "name", ["filters", "columns"]),
    ]
    out = []
    for table, kind, name_col, cols in sources:
        present = _table_columns(cursor, table)
        if not present or name_col not in present:
            continue
        cols = [c for c in cols if c in present]
        for r in _rows(cursor, f"SELECT id, {name_col} AS name, {', '.join(cols)} FROM {table}"):
            text = " ".join(json.dumps(r[c], ensure_ascii=False) if not isinstance(r[c], str) else r[c]
                            for c in cols if r[c])
            found = sorted(set(CUSTOM_PATTERN.findall(text)))
            if found:
                out.append({"entity": "custom", "object": f"{kind}: {r['name']}", "field": ", ".join(found),
                            "old_value": text[:500], "reason":
                            "Usa campos retirados del catálogo (en proveedores y ubicaciones «lead_time_days», "
                            "«temp_min» y «temp_max» siguen existiendo). Verifique y corrija la configuración."})
    return out


# ---------------------------------------------------------------- listas configurables

def ensure_lists(OptionList, OptionItem):
    """Crea las listas de la versión 1.2.0 con sus opciones iniciales, sin tocar las que ya existen."""
    lists = {}
    for code, name in LISTS.items():
        lst, created = OptionList.objects.get_or_create(code=code, defaults={"name": name, "is_system": True})
        if code == "equipos" and lst.name == "Equipos y metodologías":
            lst.name = name
            lst.save(update_fields=["name"])
        lists[code] = lst

    def add(lst, code, label, behavior=None):
        if OptionItem.objects.filter(option_list=lst, code=code).exists():
            return
        existing = [normalize_name(x) for x in OptionItem.objects.filter(option_list=lst).values_list("label", flat=True)]
        if normalize_name(label) in existing:
            return
        OptionItem.objects.create(option_list=lst, code=code, label=label, behavior=behavior or {},
                                  position=OptionItem.objects.filter(option_list=lst).count())

    for code, label, tmin, tmax in TEMPERATURES:
        add(lists["temperaturas_almacenamiento"], code, label,
            {k: v for k, v in (("temp_min", tmin), ("temp_max", tmax)) if v is not None})
    for label in EQUIPMENT:
        add(lists["equipos"], slug(label), label)
    for label in METHODOLOGIES:
        add(lists["metodologias"], slug(label), label)
    for label in ENTRY_REASONS:
        add(lists["motivos_ingreso"], slug(label), label)
    return lists


# ---------------------------------------------------------------- aplicación (dentro de la migración)

def apply_plan(plan, models):
    """`models` = dict de modelos históricos (Brand, SupplierBrand, Product, ProductSupplier, OptionList,
    OptionItem, CatalogMigrationRecord)."""
    Brand, SupplierBrand, Product = models["Brand"], models["SupplierBrand"], models["Product"]
    ProductSupplier, OptionList, OptionItem = models["ProductSupplier"], models["OptionList"], models["OptionItem"]
    Record = models["CatalogMigrationRecord"]

    lists = ensure_lists(OptionList, OptionItem)
    brands = {}
    for key, info in plan["brands"].items():
        brand = Brand.objects.filter(normalized_name=key).first()
        if brand is None:
            brand = Brand.objects.create(name=info["name"], normalized_name=key)
        brands[normalize_name(info["name"])] = brand

    def option(lst_code, label, limits=None):
        lst = lists[lst_code]
        for o in OptionItem.objects.filter(option_list=lst):
            if normalize_name(o.label) == normalize_name(label):
                return o
        behavior = {}
        if limits:
            behavior = {k: float(v) for k, v in zip(("temp_min", "temp_max"), limits) if v is not None}
        code, n = slug(label), 1
        while OptionItem.objects.filter(option_list=lst, code=code).exists():
            n += 1
            code = f"{slug(label)[:55]}_{n}"
        return OptionItem.objects.create(option_list=lst, code=code, label=label, behavior=behavior,
                                         position=OptionItem.objects.filter(option_list=lst).count())

    for o in plan["options"]:
        option(o["list"], o["label"], o["limits"])
    for sb in plan["supplier_brands"]:
        SupplierBrand.objects.get_or_create(supplier_id=sb["supplier_id"], brand=brands[normalize_name(sb["brand"])])

    for item in plan["products"]:
        product = Product.objects.get(pk=item["id"])
        if item["brand"]:
            product.brand_ref = brands[normalize_name(item["brand"])]
        if item["temperature"]:
            product.storage_temperature = option("temperaturas_almacenamiento", item["temperature"])
        product.save(update_fields=["brand_ref", "storage_temperature"])
        product.equipment.set([option("equipos", label) for label in item["equipment"]])
        product.methodologies.set([option("metodologias", label) for label in item["methodologies"]])
        ProductSupplier.objects.filter(product=product).update(is_preferred=False)
        if item["preferred_link"]:
            ProductSupplier.objects.filter(pk=item["preferred_link"]).update(is_preferred=True)
        for r in item["records"]:
            Record.objects.create(product=product, entity="product", object_repr=item["repr"][:255], field=r["field"],
                                  old_value=r["old_value"], new_value=r["new_value"], action=r["action"],
                                  needs_review=r["needs_review"], review_reason=r["reason"])
    for r in plan["reviews"] + plan["custom"]:
        Record.objects.create(entity=r["entity"], object_repr=r["object"][:255], field=r["field"],
                              old_value=r.get("old_value", ""), action="Consolidado." if r.get("consolidated") else "",
                              needs_review=not r.get("consolidated"), review_reason=r["reason"])


# ---------------------------------------------------------------- informe

FIELD_LABELS = {"brand": "Marca", "manufacturer": "Fabricante", "temperature": "Temperatura (mín./máx.)",
                "compatible_equipment": "Equipos o metodologías", "lead_time_days": "Tiempo de reposición (días)",
                "reorder_point": "Punto de reposición", "criticality": "Criticidad",
                "preferred_supplier": "Proveedor preferente"}


def plan_summary(plan):
    recs = [r for p in plan["products"] for r in p["records"]]
    return {
        "Reactivos analizados": len(plan["products"]),
        "Marcas que se crearán": sum(1 for b in plan["brands"].values() if not b["exists"]),
        "Marcas con variantes consolidadas": sum(1 for b in plan["brands"].values() if len(b["variants"]) > 1),
        "Asociaciones proveedor–marca": len({(s["supplier_id"], normalize_name(s["brand"])) for s in plan["supplier_brands"]}),
        "Opciones nuevas en listas": len(plan["options"]),
        "Reactivos con algo que revisar": sum(1 for p in plan["products"] if any(r["needs_review"] for r in p["records"])),
        "Puntos de revisión manual": sum(1 for r in recs if r["needs_review"])
        + sum(1 for r in plan["reviews"] if not r.get("consolidated")) + len(plan["custom"]),
    }


def write_workbook(path, summary, rows, brands=None, options=None, supplier_brands=None, title="Migración del catálogo"):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([])
    for k, v in summary.items():
        ws.append([k, v])
    ws.column_dimensions["A"].width = 45

    def sheet(name, header, data, widths):
        s = wb.create_sheet(name)
        s.append(header)
        for c in s[1]:
            c.font = Font(bold=True)
        for row in data:
            s.append(row)
        for i, w in enumerate(widths):
            s.column_dimensions[chr(65 + i)].width = w
        s.freeze_panes = "A2"
        return s

    rev = sheet("Detalle", ["Requiere revisión", "Registro", "Campo", "Valor anterior", "Valor nuevo", "Acción", "Motivo"],
                rows, [10, 45, 24, 30, 30, 40, 70])
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for row in rev.iter_rows(min_row=2):
        if row[0].value == "Sí":
            for c in row:
                c.fill = yellow
    if brands is not None:
        sheet("Marcas", ["Marca", "Variantes encontradas", "Ya existía"], brands, [40, 60, 12])
    if options is not None:
        sheet("Opciones nuevas", ["Lista", "Opción", "Límites (°C)"], options, [32, 45, 20])
    if supplier_brands is not None:
        sheet("Proveedor–marca", ["Proveedor", "Marca", "Reactivo que la origina"], supplier_brands, [40, 40, 50])
    wb.save(path)


def plan_to_workbook(plan, path):
    rows = []
    for p in plan["products"]:
        for r in p["records"]:
            rows.append(["Sí" if r["needs_review"] else "No", p["repr"], FIELD_LABELS.get(r["field"], r["field"]),
                         r["old_value"], r["new_value"], r["action"], r["reason"]])
    for r in plan["reviews"] + plan["custom"]:
        rows.append(["No" if r.get("consolidated") else "Sí", r["object"], FIELD_LABELS.get(r["field"], r["field"]),
                     r.get("old_value", ""), "", "Consolidado." if r.get("consolidated") else "", r["reason"]])
    rows.sort(key=lambda r: (r[0] != "Sí", r[1]))
    brands = [[b["name"], " | ".join(b["variants"]), "Sí" if b["exists"] else "No"] for b in plan["brands"].values()]
    options = [[LISTS[o["list"]], o["label"],
                "" if not o["limits"] else f"{fmt_temp(o['limits'][0]) or '…'} a {fmt_temp(o['limits'][1]) or '…'}"]
               for o in plan["options"]]
    sbs = sorted({(s["supplier"], s["brand"]): s["product"] for s in plan["supplier_brands"]}.items())
    write_workbook(path, plan_summary(plan), rows, sorted(brands), options, [[k[0], k[1], v] for k, v in sbs],
                   title="Análisis previo de la migración del catálogo (no se modificó nada)")

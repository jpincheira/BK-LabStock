"""Importación masiva desde Excel o CSV.

La vista previa y la importación real ejecutan exactamente el mismo código dentro de una transacción;
la vista previa (y cualquier importación con errores) se revierte completa, de modo que nunca queda
una carga parcial inconsistente.
"""
import csv
import datetime
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from openpyxl import Workbook, load_workbook

from apps.catalog.models import Brand, Category, Product, ProductSupplier, Supplier, UnitOfMeasure, normalize_name
from apps.core.exceptions import BusinessError
from apps.core.models import Section

MAX_ROWS = 5000
MAX_BYTES = 5 * 1024 * 1024


class RowError(Exception):
    pass


def norm(text):
    text = unicodedata.normalize("NFD", str(text or "").strip().lower())
    return re.sub(r"[^a-z0-9]+", "", "".join(c for c in text if unicodedata.category(c) != "Mn"))


def to_decimal(value, label, required=False, minimum=None):
    if value in (None, ""):
        if required:
            raise RowError(f"{label}: valor obligatorio.")
        return None
    try:
        text = str(value).strip().replace(" ", "")
        if "," in text and "." in text:
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", ".")
        number = Decimal(text)
    except InvalidOperation:
        raise RowError(f"{label}: «{value}» no es un número.")
    if minimum is not None and number < minimum:
        raise RowError(f"{label}: debe ser mayor o igual que {minimum}.")
    return number


def to_int(value, label):
    number = to_decimal(value, label, minimum=0)
    if number is not None and number != number.to_integral_value():
        raise RowError(f"{label}: debe ser un número entero.")
    return None if number is None else int(number)


def to_bool(value, default=False):
    if value in (None, ""):
        return default
    return norm(value) in ("1", "si", "s", "true", "verdadero", "x", "yes")


def to_date(value, label, required=False):
    if value in (None, ""):
        if required:
            raise RowError(f"{label}: fecha obligatoria.")
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise RowError(f"{label}: «{value}» no es una fecha válida (use DD-MM-AAAA).")


def text(value, label, required=False, max_length=None):
    value = "" if value is None else str(value).strip()
    if isinstance(value, str) and re.fullmatch(r"\d+\.0", value):
        value = value[:-2]  # Excel entrega códigos numéricos como 123.0
    if required and not value:
        raise RowError(f"{label}: valor obligatorio.")
    if max_length and len(value) > max_length:
        raise RowError(f"{label}: máximo {max_length} caracteres.")
    return value


class F:
    def __init__(self, key, label, required=False, example="", aliases=()):
        self.key, self.label, self.required, self.example, self.aliases = key, label, required, example, aliases


# ------------------------------------------------------------------ importadores por entidad

def custom_columns(entity):
    """Columnas de los campos personalizados editables de la entidad (clave «cf.<identificador>»)."""
    if not entity:
        return []
    from apps.custom.fields import definitions
    return [F(f"cf.{d.key}", d.label, False, "") for d in definitions(entity)
            if d.field_type not in ("formula", "autonumber", "readonly", "file", "image", "table", "signature")]


def all_fields(cls):
    return list(cls.fields) + custom_columns(getattr(cls, "custom_entity", None))


class Importer:
    title = ""
    fields = []
    supports_update = False
    custom_entity = None

    def __init__(self, user, update_existing=False):
        self.user, self.update_existing = user, update_existing
        self.created = self.updated = 0
        self.seen = set()
        self.fields = all_fields(type(self))
        self._row = {}

    def unique(self, key, label):
        if key in self.seen:
            raise RowError(f"{label} repetido dentro del archivo.")
        self.seen.add(key)

    def row(self, r):
        raise NotImplementedError

    def finish(self):
        """Paso final tras procesar todas las filas (lanza BusinessError si algo falla)."""

    def save(self, obj):
        if self.custom_entity:
            from rest_framework.exceptions import ValidationError as DRFValidationError
            from apps.custom.fields import clean_values
            incoming = {k[3:]: v for k, v in self._row.items() if k.startswith("cf.") and v not in (None, "")}
            incoming = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in incoming.items()}
            try:
                obj.custom = clean_values(self.custom_entity, incoming, instance=obj if obj.pk else None, user=self.user,
                                          section_id=getattr(obj, "section_id", None),
                                          category_id=getattr(obj, "category_id", None), partial=bool(obj.pk))
            except DRFValidationError as exc:
                detail = exc.detail.get("custom", exc.detail) if isinstance(exc.detail, dict) else exc.detail
                raise RowError("; ".join(f"{k}: {v}" for k, v in detail.items()) if isinstance(detail, dict) else str(detail))
        try:
            obj.full_clean()
        except ValidationError as exc:
            raise RowError("; ".join(f"{k}: {' '.join(v)}" for k, v in exc.message_dict.items()))
        obj.save()


class CategoryImporter(Importer):
    title = "Categorías"
    fields = [F("name", "Nombre", True, "Reactivos"), F("parent", "Categoría superior", example="")]

    def row(self, r):
        name = text(r["name"], "Nombre", True, 120)
        parent = None
        if r.get("parent"):
            parent = Category.objects.filter(name__iexact=text(r["parent"], "Categoría superior"), parent=None).first()
            if parent is None:
                raise RowError(f"Categoría superior «{r['parent']}» no existe (debe ir antes en el archivo).")
        self.unique((norm(name), parent.pk if parent else None), "Categoría")
        if Category.objects.filter(name__iexact=name, parent=parent).exists():
            raise RowError("La categoría ya existe.")
        Category.objects.create(name=name, parent=parent)
        self.created += 1


class SupplierImporter(Importer):
    custom_entity = "supplier"
    title = "Proveedores"
    supports_update = True
    fields = [F("legal_name", "Razón social", True, "Proveedor Ejemplo SpA"), F("trade_name", "Nombre comercial"),
              F("tax_id", "RUT", example="76.123.456-7"), F("contact_name", "Contacto"),
              F("email", "Correo electrónico", example="ventas@ejemplo.cl", aliases=("correo", "email")),
              F("phone", "Teléfono"), F("address", "Dirección"),
              F("lead_time_days", "Tiempo de entrega (días)", example="15", aliases=("tiempo de entrega",)),
              F("brands", "Marcas comercializadas", example="QIAGEN; Bio-Rad", aliases=("marcas",))]

    def row(self, r):
        legal = text(r["legal_name"], "Razón social", True, 200)
        tax_id = text(r.get("tax_id"), "RUT", max_length=20)
        self.unique(norm(tax_id) or norm(legal), "Proveedor")
        existing = (Supplier.objects.filter(tax_id=tax_id).first() if tax_id
                    else Supplier.objects.filter(legal_name__iexact=legal).first())
        if existing and not self.update_existing:
            raise RowError("El proveedor ya existe (active «Actualizar existentes» para modificarlo).")
        obj = existing or Supplier()
        obj.legal_name, obj.tax_id = legal, tax_id
        for key in ("trade_name", "contact_name", "email", "phone", "address"):
            if r.get(key) not in (None, ""):
                setattr(obj, key, text(r[key], key))
        if r.get("lead_time_days") not in (None, ""):
            obj.lead_time_days = to_int(r["lead_time_days"], "Tiempo de entrega")
        brands = [find_brand(name, allow=set()) for name in split_list(r.get("brands"))]
        self.save(obj)
        if brands:
            obj.brands.add(*brands)  # agrega; las marcas ya asociadas se conservan
        self.updated += bool(existing)
        self.created += not existing


def split_list(value):
    """Valores múltiples en una celda, separados por punto y coma (o salto de línea)."""
    return [x.strip() for x in re.split(r"[;\n]+", str(value or "")) if x.strip()]


def find_brand(name, allow=()):
    brand = Brand.objects.filter(normalized_name=normalize_name(name)).first()
    if brand is None:
        raise RowError(f"La marca «{name}» no existe. Créela en Abastecimiento → Marcas o en la importación de marcas.")
    if not brand.is_active and brand.pk not in allow:
        raise RowError(f"La marca «{brand.name}» está inactiva.")
    return brand


def find_supplier(name, allow=()):
    key = normalize_name(name)
    found = [s for s in Supplier.objects.all()
             if key in (normalize_name(s.trade_name), normalize_name(s.legal_name), normalize_name(s.tax_id))]
    if not found:
        raise RowError(f"El proveedor «{name}» no existe. Regístrelo en Abastecimiento → Proveedores.")
    if len(found) > 1:
        raise RowError(f"«{name}» coincide con más de un proveedor; use el RUT.")
    if not found[0].is_active and found[0].pk not in allow:
        raise RowError(f"El proveedor «{found[0]}» está inactivo.")
    return found[0]


def find_option(list_code, label, allow=()):
    from apps.core.models import OptionItem

    key = normalize_name(label)
    item = next((o for o in OptionItem.objects.filter(option_list__code=list_code)
                 if normalize_name(o.label) == key or normalize_name(o.code) == key), None)
    if item is None:
        raise RowError(f"«{label}» no existe en la lista {list_code.replace('_', ' ')}. Agréguelo en Categorías y listas.")
    if not item.is_active and item.pk not in allow:
        raise RowError(f"«{item.label}» está inactiva en Categorías y listas.")
    return item


class BrandImporter(Importer):
    title = "Marcas"
    supports_update = True
    fields = [F("name", "Nombre de la marca", True, "QIAGEN", aliases=("marca", "nombre")),
              F("description", "Descripción"), F("website", "Sitio web", example="https://www.qiagen.com"),
              F("country", "País de origen", example="Alemania", aliases=("pais",)), F("notes", "Observaciones"),
              F("suppliers", "Proveedores", example="Proveedor Ejemplo SpA", aliases=("proveedores asociados",))]

    def row(self, r):
        name = text(r["name"], "Nombre de la marca", True, 150)
        self.unique(normalize_name(name), "Marca")
        existing = Brand.objects.filter(normalized_name=normalize_name(name)).first()
        if existing and not self.update_existing:
            raise RowError(f"La marca ya existe como «{existing.name}» (active «Actualizar existentes» para modificarla).")
        obj = existing or Brand(name=name)
        for key in ("description", "website", "country", "notes"):
            if r.get(key) not in (None, ""):
                setattr(obj, key, text(r[key], key))
        suppliers = [find_supplier(n) for n in split_list(r.get("suppliers"))]
        obj.normalized_name = normalize_name(obj.name)
        self.save(obj)
        if suppliers:
            obj.suppliers.add(*suppliers)
        self.updated += bool(existing)
        self.created += not existing


class LocationImporter(Importer):
    custom_entity = "location"
    title = "Ubicaciones"
    fields = [F("code", "Código", True, "BM-REF01"), F("name", "Nombre", True, "Refrigerador 01"),
              F("section_code", "Código de sección", True, "BM", aliases=("seccion",)),
              F("type", "Tipo", example="Refrigerador"), F("parent_code", "Código de ubicación superior"),
              F("temp_min", "Temperatura mínima", example="2"), F("temp_max", "Temperatura máxima", example="8")]

    def row(self, r):
        from apps.inventory.models import Location

        code = text(r["code"], "Código", True, 40)
        self.unique(norm(code), "Código")
        if Location.objects.filter(code__iexact=code).exists():
            raise RowError("Ya existe una ubicación con ese código.")
        section = Section.objects.filter(code__iexact=text(r["section_code"], "Código de sección", True)).first()
        if section is None:
            raise RowError(f"La sección «{r['section_code']}» no existe.")
        if not self.user.can_access_section(section.id):
            raise RowError("No tiene acceso a esa sección.")
        kind = Location.Type.SHELF
        if r.get("type"):
            types = {norm(label): value for value, label in Location.Type.choices} | {v: v for v in Location.Type.values}
            kind = types.get(norm(r["type"]))
            if kind is None:
                raise RowError(f"Tipo «{r['type']}» no reconocido.")
        parent = None
        if r.get("parent_code"):
            parent = Location.objects.filter(code__iexact=text(r["parent_code"], "Ubicación superior")).first()
            if parent is None or parent.section_id != section.id:
                raise RowError("La ubicación superior no existe en esa sección (debe ir antes en el archivo).")
        self.save(Location(code=code, name=text(r["name"], "Nombre", True, 120), section=section, type=kind,
                           parent=parent, temp_min=to_decimal(r.get("temp_min"), "Temperatura mínima"),
                           temp_max=to_decimal(r.get("temp_max"), "Temperatura máxima")))
        self.created += 1


class ReferenceIndex:
    """Índice por archivo. Los códigos tienen prioridad sobre los nombres."""
    def __init__(self, records, label):
        self.label = label
        self.codes, self.names = {}, {}
        for record in records:
            self.codes.setdefault(record.code.casefold(), []).append(record)
            self.names.setdefault(normalize_name(record.name), []).append(record)

    def resolve(self, value):
        matches = self.codes.get(value.casefold()) or self.names.get(normalize_name(value))
        if not matches:
            raise RowError(f"{self.label} «{value}» no existe.")
        if len(matches) > 1:
            raise RowError(f"{self.label} «{value}» es ambigua. Use un código único.")
        if not matches[0].is_active:
            raise RowError(f"{self.label} «{value}» está inactiva.")
        return matches[0]


class ProductImporter(Importer):
    custom_entity = "product"
    title = "Productos"
    supports_update = True
    fields = [
        F("internal_code", "Identificador interno", True, "RX-0001", aliases=("codigo", "codigo interno")),
        F("name", "Nombre", True, "Kit PCR SARS-CoV-2"), F("unit_code", "Unidad de medida", True, "kit", aliases=("unidad",)),
        F("description", "Descripción", example="Kit para detección de ARN"),
        F("sections", "Secciones", example="BM; MIC", aliases=("seccion", "section_code", "codigo de seccion")),
        F("locations", "Ubicaciones", example="BM-REF01; MIC-CONG01",
          aliases=("ubicacion", "location_code", "codigo de ubicacion", "default_location", "ubicacion predeterminada")),
        F("category", "Categoría", example="Reactivos"),
        F("subcategory", "Subcategoría", aliases=("sub categoria",)),
        F("brand", "Marca", example="QIAGEN"),
        F("suppliers", "Proveedores", example="Proveedor Ejemplo SpA", aliases=("proveedores asociados",)),
        F("preferred_supplier", "Proveedor preferente"),
        F("catalog_number", "Referencia", aliases=("numero de catalogo", "ref")),
        F("manufacturer_barcode", "Código de barras del fabricante", aliases=("gtin", "ean", "codigo de barras")),
        F("min_stock", "Stock mínimo", example="2"), F("max_stock", "Stock máximo"),
        F("reference_price", "Precio de referencia", aliases=("precio",)), F("currency", "Moneda", example="CLP"),
        F("tests_per_kit", "Determinaciones por kit"),
        F("storage_temperature", "Temperatura de almacenamiento", example="2 a 8 °C", aliases=("temperatura",)),
        F("equipment", "Equipos compatibles", example="CFX96; MiSeq", aliases=("equipos",)),
        F("methodologies", "Metodologías asociadas", example="PCR en tiempo real", aliases=("metodologias",)),
        F("stability_after_opening_days", "Estabilidad tras apertura (días)"),
        F("has_expiry", "Controla vencimiento (sí/no)", example="sí"),
        F("requires_quarantine", "Requiere evaluación y liberación de lote (sí/no)", example="no",
          aliases=("ingresa en cuarentena (si/no)", "requiere evaluacion")),
    ]

    def assignments(self, obj, row):
        from rest_framework.exceptions import ValidationError as DRFValidationError
        from apps.catalog.serializers import validate_product_locations
        from apps.inventory.models import Location

        sections = extras = None
        for key in ("sections", "locations"):
            raw = str(row[key] if row.get(key) is not None else "").strip()
            if not raw:
                continue
            tokens = split_list(raw.replace(",", ";"))
            if not tokens:
                raise RowError("Indique códigos o nombres entre los separadores.")
            if key == "sections":
                if any(normalize_name(t) in ("todas", "todos", "*") for t in tokens):
                    if len(tokens) != 1:
                        raise RowError("Use «Todas» sin combinarla con otras secciones.")
                    sections = []
                    continue
                if not hasattr(self, "section_index"):
                    self.section_index = ReferenceIndex(Section.objects.all(), "La sección")
                sections = list(dict.fromkeys(self.section_index.resolve(t) for t in tokens))
                if any(not self.user.can_access_section(s.pk) for s in sections):
                    raise RowError("Sin acceso a una de las secciones indicadas.")
            else:
                if not hasattr(self, "location_index"):
                    records = Location.objects.select_related("storage_unit", "compartment")
                    self.location_index = ReferenceIndex(records, "La ubicación")
                locations = list(dict.fromkeys(self.location_index.resolve(t) for t in tokens))
                obj.default_location, *extras = locations

        if sections is not None or extras is not None:
            final_sections = sections if sections is not None else (list(obj.sections.all()) if obj.pk else [])
            final_extras = extras if extras is not None else (list(obj.additional_locations.all()) if obj.pk else [])
            try:
                validate_product_locations(final_sections, obj.default_location, final_extras, self.user)
            except DRFValidationError as exc:
                raise RowError(str(next(iter(exc.detail.values())))) from exc
        return sections, extras

    def row(self, r):
        from apps.catalog.serializers import check_brand_suppliers

        code = text(r["internal_code"], "Identificador interno", True, 40)
        self.unique(norm(code), "Identificador interno")
        existing = Product.objects.filter(internal_code__iexact=code).first()
        if existing and not self.update_existing:
            raise RowError("El producto ya existe (active «Actualizar existentes» para modificarlo).")
        obj = existing or Product(internal_code=code)
        description = text(r.get("description"), "Descripción")
        if description:
            obj.description = description
        obj.name = text(r["name"], "Nombre", True, 200)
        unit_text = text(r["unit_code"], "Unidad de medida", True)
        unit = next((u for u in UnitOfMeasure.objects.all() if norm(unit_text) in (norm(u.code), norm(u.name))), None)
        if unit is None:
            raise RowError(f"La unidad «{unit_text}» no existe. Créela en Categorías y listas.")
        obj.unit = unit
        if r.get("category"):
            cat = Category.objects.filter(name__iexact=text(r["category"], "Categoría"), parent__isnull=True).first() \
                or Category.objects.filter(name__iexact=text(r["category"], "Categoría")).first()
            if cat is None:
                raise RowError(f"La categoría «{r['category']}» no existe.")
            obj.category = cat
        if r.get("subcategory"):
            sub = Category.objects.filter(name__iexact=text(r["subcategory"], "Subcategoría"),
                                          parent=obj.category).first() if obj.category_id else None
            if sub is None:
                raise RowError(f"La subcategoría «{r['subcategory']}» no existe dentro de la categoría indicada.")
            obj.category = sub
        for key in ("catalog_number", "manufacturer_barcode"):
            if r.get(key) not in (None, ""):
                setattr(obj, key, text(r[key], key))
        for key, label in (("min_stock", "Stock mínimo"), ("max_stock", "Stock máximo"),
                           ("reference_price", "Precio de referencia")):
            if r.get(key) not in (None, ""):
                setattr(obj, key, to_decimal(r[key], label, minimum=0))
        for key, label in (("tests_per_kit", "Determinaciones por kit"),
                           ("stability_after_opening_days", "Estabilidad tras apertura")):
            if r.get(key) not in (None, ""):
                setattr(obj, key, to_int(r[key], label))
        if r.get("currency"):
            currency = text(r["currency"], "Moneda").upper()
            if currency not in ("CLP", "USD", "EUR"):
                raise RowError("Moneda: use CLP, USD o EUR.")
            obj.currency = currency
        if r.get("has_expiry") not in (None, ""):
            obj.has_expiry = to_bool(r["has_expiry"], True)
        if r.get("requires_quarantine") not in (None, ""):
            obj.requires_quarantine = to_bool(r["requires_quarantine"])
        # Relaciones con los registros maestros: se buscan por nombre; nunca se crean desde aquí.
        if r.get("brand") not in (None, ""):
            obj.brand = find_brand(text(r["brand"], "Marca"), allow={existing.brand_id} if existing else set())
        if r.get("storage_temperature") not in (None, ""):
            obj.storage_temperature = find_option("temperaturas_almacenamiento", text(r["storage_temperature"], "Temperatura"),
                                                  allow={existing.storage_temperature_id} if existing else set())
        current = set(existing.suppliers.values_list("pk", flat=True)) if existing else set()
        suppliers = None
        if r.get("suppliers") not in (None, ""):
            suppliers = [find_supplier(n, allow=current) for n in split_list(r["suppliers"])]
        preferred = find_supplier(text(r["preferred_supplier"], "Proveedor preferente"), allow=current) \
            if r.get("preferred_supplier") not in (None, "") else None
        final = suppliers if suppliers is not None else (list(existing.suppliers.all()) if existing else [])
        if preferred is not None and preferred not in final:
            final = final + [preferred]
            suppliers = final
        error = check_brand_suppliers(obj.brand if obj.brand_id else None, final)
        if error:
            raise RowError(error)
        equipment = [find_option("equipos", n) for n in split_list(r.get("equipment"))] if r.get("equipment") else None
        methods = [find_option("metodologias", n) for n in split_list(r.get("methodologies"))] if r.get("methodologies") else None
        sections, extras = self.assignments(obj, r)
        self.save(obj)
        if sections is not None:
            obj.sections.set(sections)
        if extras is not None:
            obj.additional_locations.set(extras)
        if suppliers is not None:
            ProductSupplier.objects.filter(product=obj).exclude(supplier__in=suppliers).delete()
            for s in suppliers:
                ProductSupplier.objects.get_or_create(product=obj, supplier=s)
        if preferred is not None:
            ProductSupplier.objects.filter(product=obj).update(is_preferred=False)
            ProductSupplier.objects.filter(product=obj, supplier=preferred).update(is_preferred=True)
        if equipment is not None:
            obj.equipment.set(equipment)
        if methods is not None:
            obj.methodologies.set(methods)
        self.updated += bool(existing)
        self.created += not existing


class PriceImporter(Importer):
    title = "Precios de referencia"
    fields = [F("internal_code", "Identificador interno", True, "RX-0001", aliases=("codigo",)),
              F("reference_price", "Precio de referencia", True, "125000", aliases=("precio",)),
              F("currency", "Moneda", example="CLP")]

    def row(self, r):
        code = text(r["internal_code"], "Identificador interno", True)
        self.unique(norm(code), "Identificador interno")
        product = Product.objects.filter(internal_code__iexact=code).first()
        if product is None:
            raise RowError("El producto no existe.")
        product.reference_price = to_decimal(r["reference_price"], "Precio de referencia", True, 0)
        if r.get("currency"):
            currency = text(r["currency"], "Moneda").upper()
            if currency not in ("CLP", "USD", "EUR"):
                raise RowError("Moneda: use CLP, USD o EUR.")
            product.currency = currency
        product.save(update_fields=["reference_price", "currency", "updated_at"])
        self.updated += 1


class StockImporter(Importer):
    title = "Stock inicial (lotes y existencias)"
    fields = [F("internal_code", "Identificador interno del producto", True, "RX-0001", aliases=("codigo", "producto")),
              F("lot_number", "Número de lote", True, "24A77", aliases=("lote",)),
              F("expiry_date", "Fecha de vencimiento", example="31-12-2027", aliases=("vencimiento",)),
              F("quantity", "Cantidad", True, "5"),
              F("location_code", "Código de ubicación", True, "BM-REF01", aliases=("ubicacion",)),
              F("unit_price", "Precio unitario", aliases=("precio",))]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.by_section = {}

    def row(self, r):
        from apps.inventory.models import Location

        product = Product.objects.filter(internal_code__iexact=text(r["internal_code"], "Producto", True)).first()
        if product is None:
            raise RowError(f"El producto «{r['internal_code']}» no existe.")
        if not product.is_active:
            raise RowError("El producto está inactivo.")
        location = Location.objects.select_related("section").filter(
            code__iexact=text(r["location_code"], "Ubicación", True)).first()
        if location is None:
            raise RowError(f"La ubicación «{r['location_code']}» no existe.")
        if not self.user.can_access_section(location.section_id):
            raise RowError("No tiene acceso a la sección de esa ubicación.")
        lot_number = text(r["lot_number"], "Número de lote", True, 80)
        self.unique((product.pk, norm(lot_number), location.pk), "Producto, lote y ubicación")
        expiry = to_date(r.get("expiry_date"), "Fecha de vencimiento", required=product.has_expiry)
        quantity = to_decimal(r["quantity"], "Cantidad", True)
        if quantity <= 0:
            raise RowError("Cantidad: debe ser mayor que cero.")
        previous = product.lots.filter(lot_number=lot_number).first()
        if previous and previous.expiry_date and expiry and previous.expiry_date != expiry:
            raise RowError(f"El lote ya existe con vencimiento {previous.expiry_date:%d-%m-%Y}.")
        other = next((i for items in self.by_section.values() for i in items
                      if i["product"].pk == product.pk and i["lot_number"] == lot_number
                      and i["expiry_date"] != expiry), None)
        if other:
            raise RowError("El mismo lote aparece en el archivo con otra fecha de vencimiento.")
        self.by_section.setdefault(location.section, []).append({
            "product": product, "location": location, "lot_number": lot_number, "expiry_date": expiry,
            "quantity": quantity, "unit_price": to_decimal(r.get("unit_price"), "Precio unitario", minimum=0)})
        self.created += 1

    def finish(self):
        from apps.inventory import services

        for section, items in self.by_section.items():
            services.register_receipt(user=self.user, section=section, items=items,
                                      notes="Carga de stock inicial por importación masiva")


class LotImporter(Importer):
    custom_entity = "lot"
    title = "Lotes (sin existencias)"
    fields = [F("internal_code", "Identificador interno del producto", True, "RX-0001", aliases=("codigo", "producto")),
              F("lot_number", "Número de lote", True, "24A77", aliases=("lote",)),
              F("expiry_date", "Fecha de vencimiento", example="31-12-2027", aliases=("vencimiento",)),
              F("manufacture_date", "Fecha de fabricación", aliases=("fabricacion",)),
              F("supplier", "Proveedor (RUT o razón social)", aliases=("proveedor",)),
              F("quality_status", "Estado de calidad", example="Aprobado", aliases=("estado", "calidad")),
              F("unit_price", "Precio unitario", aliases=("precio",)),
              F("notes", "Observaciones")]

    def row(self, r):
        from apps.inventory.models import Lot

        product = Product.objects.filter(internal_code__iexact=text(r["internal_code"], "Producto", True)).first()
        if product is None:
            raise RowError(f"El producto «{r['internal_code']}» no existe.")
        lot_number = text(r["lot_number"], "Número de lote", True, 80)
        self.unique((product.pk, norm(lot_number)), "Producto y lote")
        if product.lots.filter(lot_number=lot_number).exists():
            raise RowError("El lote ya existe.")
        supplier = None
        if r.get("supplier"):
            ref = text(r["supplier"], "Proveedor")
            supplier = (Supplier.objects.filter(tax_id__iexact=ref).first()
                        or Supplier.objects.filter(legal_name__iexact=ref).first()
                        or Supplier.objects.filter(trade_name__iexact=ref).first())
            if supplier is None:
                raise RowError(f"El proveedor «{ref}» no existe.")
        status = Lot.Quality.QUARANTINE if product.requires_quarantine else Lot.Quality.APPROVED
        if r.get("quality_status"):
            labels = {norm(label): value for value, label in Lot.Quality.choices} | {norm(v): v for v in Lot.Quality.values}
            status = labels.get(norm(r["quality_status"]))
            if status is None:
                raise RowError("Estado de calidad no válido (Aprobado, En cuarentena, Pendiente de evaluación, "
                               "En evaluación, Rechazado o Retirado).")
        price = to_decimal(r.get("unit_price"), "Precio unitario", minimum=0)
        if price is not None and not self.user.has_code("products.view_prices"):
            raise RowError("No tiene permiso para registrar precios.")
        lot = Lot(product=product, lot_number=lot_number, supplier=supplier, quality_status=status,
                  expiry_date=to_date(r.get("expiry_date"), "Fecha de vencimiento", required=product.has_expiry),
                  manufacture_date=to_date(r.get("manufacture_date"), "Fecha de fabricación"),
                  unit_price=price, currency=product.currency, notes=text(r.get("notes"), "Observaciones") or "")
        self.save(lot)
        lot.internal_code = f"L{lot.pk:07d}"
        lot.save(update_fields=["internal_code"])
        self.created += 1


class UserImporter(Importer):
    title = "Usuarios"
    supports_update = True
    fields = [F("username", "Nombre de usuario", True, "mperez", aliases=("usuario",)),
              F("email", "Correo electrónico", example="mperez@institucion.cl", aliases=("correo", "email")),
              F("first_name", "Nombre", example="María"), F("last_name", "Apellido", example="Pérez"),
              F("roles", "Roles (separados por coma)", example="Usuario operador", aliases=("rol", "roles")),
              F("sections", "Secciones (códigos separados por coma)", example="BM, MIC", aliases=("seccion", "secciones")),
              F("password", "Contraseña inicial", aliases=("clave", "contrasena"))]

    def row(self, r):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.password_validation import validate_password
        from django.core.validators import validate_email

        from apps.accounts.models import Role

        User = get_user_model()
        username = text(r["username"], "Nombre de usuario", True, 150)
        if not re.fullmatch(r"[\w.@+-]+", username):
            raise RowError("Nombre de usuario: solo letras, números y . @ + - _")
        self.unique(username.lower(), "Usuario")
        existing = User.objects.filter(username__iexact=username).first()
        if existing and not self.update_existing:
            raise RowError("El usuario ya existe (active «Actualizar existentes» para modificarlo).")
        if existing and existing.is_superuser and not self.user.is_superuser:
            raise RowError("Solo un superadministrador puede modificar esta cuenta.")
        user = existing or User(username=username)
        email = text(r.get("email"), "Correo", max_length=254)
        if email:
            try:
                validate_email(email)
            except ValidationError:
                raise RowError("Correo electrónico no válido.")
            user.email = email
        for key in ("first_name", "last_name"):
            if r.get(key):
                setattr(user, key, text(r[key], key, max_length=150))
        roles = []
        for name in [x.strip() for x in str(r.get("roles") or "").split(",") if x.strip()]:
            role = Role.objects.filter(name__iexact=name).first() or Role.objects.filter(code__iexact=name).first()
            if role is None:
                raise RowError(f"El rol «{name}» no existe.")
            if role.code == "superadmin" and not self.user.is_superuser:
                raise RowError("Solo un superadministrador puede asignar ese rol.")
            roles.append(role)
        sections = []
        for code in [x.strip() for x in str(r.get("sections") or "").split(",") if x.strip()]:
            section = Section.objects.filter(code__iexact=code).first()
            if section is None:
                raise RowError(f"La sección «{code}» no existe.")
            sections.append(section)
        password = str(r.get("password") or "")
        if password:
            try:
                validate_password(password, user)
            except ValidationError as exc:
                raise RowError("Contraseña: " + " ".join(exc.messages))
            user.set_password(password)
        elif not existing:
            user.set_unusable_password()  # el administrador asigna la contraseña desde Usuarios
        user.save()
        if roles:
            user.roles.set(roles)
        if sections:
            user.sections.set(sections)
            if user.default_section_id is None:
                user.default_section = sections[0]
                user.save(update_fields=["default_section"])
        self.updated += bool(existing)
        self.created += not existing


ENTITIES = {"categories": CategoryImporter, "brands": BrandImporter, "suppliers": SupplierImporter, "locations": LocationImporter,
            "products": ProductImporter, "prices": PriceImporter, "stock": StockImporter, "lots": LotImporter,
            "users": UserImporter}
# Permiso adicional exigido por entidad (además de imports.run).
ENTITY_PERMS = {"categories": "catalogs.manage", "brands": "suppliers.manage", "suppliers": "suppliers.manage", "locations": "locations.manage",
                "products": "products.manage", "prices": "products.manage", "stock": "receipts.create",
                "lots": "lots.manage", "users": "users.manage"}


# ------------------------------------------------------------------ lectura de archivos

def read_file(upload):
    if upload.size > MAX_BYTES:
        raise BusinessError("El archivo supera los 5 MB.")
    name = (upload.name or "").lower()
    data = upload.read()
    if name.endswith(".xlsx"):
        try:
            ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
            table = [list(row) for row in ws.iter_rows(values_only=True)]
        except Exception:
            raise BusinessError("No fue posible leer el archivo Excel. Guárdelo como .xlsx e intente nuevamente.")
    elif name.endswith(".csv"):
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = data.decode("latin-1")
        first = content.split("\n", 1)[0]
        delimiter = ";" if first.count(";") >= first.count(",") else ","
        table = list(csv.reader(io.StringIO(content), delimiter=delimiter))
    else:
        raise BusinessError("Formato no admitido: use un archivo .xlsx o .csv.")
    table = [row for row in table if any(c not in (None, "") for c in row)]
    if not table:
        raise BusinessError("El archivo está vacío.")
    headers = [str(h).strip() if h is not None else "" for h in table[0]]
    if len(table) - 1 > MAX_ROWS:
        raise BusinessError(f"El archivo supera las {MAX_ROWS} filas.")
    rows = [dict(zip(headers, row + [None] * (len(headers) - len(row)))) for row in table[1:]]
    return headers, rows


def suggest_mapping(importer, headers):
    by_norm = {norm(h): h for h in headers if h}
    mapping = {}
    for f in importer.fields:
        for candidate in (f.label, f.key, *f.aliases):
            if norm(candidate) in by_norm:
                mapping[f.key] = by_norm[norm(candidate)]
                break
    return mapping


def run(entity, upload, *, user, mapping=None, commit=False, update_existing=False):
    cls = ENTITIES[entity]
    headers, rows = read_file(upload)
    importer = cls(user, update_existing=update_existing and cls.supports_update)
    mapping = {k: v for k, v in (mapping or suggest_mapping(importer, headers)).items() if v in headers}
    missing = [f.label for f in importer.fields if f.required and f.key not in mapping]
    result = {"entity": entity, "headers": headers, "mapping": mapping, "total": len(rows), "errors": [],
              "missing_columns": missing, "committed": False, "preview": [
                  {f.key: ("••••" if f.key == "password" and row.get(mapping.get(f.key)) else export_text(row.get(mapping.get(f.key))))
                   for f in importer.fields if f.key in mapping}
                  for row in rows[:10]]}
    if missing:
        return result
    with transaction.atomic():
        for number, raw in enumerate(rows, start=2):  # la fila 1 es el encabezado
            values = {f.key: raw.get(mapping[f.key]) if f.key in mapping else None for f in importer.fields}
            try:
                with transaction.atomic():
                    importer._row = values
                    importer.row(values)
            except RowError as exc:
                result["errors"].append({"row": number, "message": str(exc)})
            except BusinessError as exc:
                result["errors"].append({"row": number, "message": exc.message})
        if not result["errors"]:
            try:
                with transaction.atomic():
                    importer.finish()
            except BusinessError as exc:
                result["errors"].append({"row": None, "message": exc.message})
        result.update(created=importer.created, updated=importer.updated, valid=len(rows) - len(result["errors"]))
        if commit and not result["errors"]:
            result["committed"] = True
        else:
            transaction.set_rollback(True)  # vista previa o archivo con errores: no se guarda nada
    return result


def export_text(value):
    if value is None:
        return ""
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime("%d-%m-%Y")
    return str(value)


def template(entity, fmt="xlsx"):
    fields = all_fields(ENTITIES[entity])
    headers = [f.label + (" *" if f.required else "") for f in fields]
    example = [f.example for f in fields]
    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        writer.writerow([f.label for f in fields])
        writer.writerow(example)
        return ("﻿" + buf.getvalue()).encode("utf-8")
    wb = Workbook()
    ws = wb.active
    ws.title = "Datos"
    ws.append([f.label for f in fields])
    ws.append(example)
    notes = wb.create_sheet("Instrucciones")
    notes.append(["Columna", "Obligatoria", "Ejemplo"])
    for f in fields:
        notes.append([f.label, "Sí" if f.required else "No", f.example])
    notes.append([])
    notes.append(["Reemplace la fila de ejemplo de la hoja «Datos». Las fechas van como DD-MM-AAAA."])
    if entity == "products":
        notes.append(["Secciones: códigos o nombres separados por ; o Todas para uso general."])
        notes.append(["Ubicaciones: códigos o nombres separados por ;. La primera es la predeterminada. No se crea stock."])
        notes.append(["Al actualizar, una lista sustituye la anterior y una celda vacía la conserva."])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()

"""Tabla de identificadores de aplicación (AI) GS1.

Fuente: GS1 General Specifications, sección 3 («Application Identifier definitions») y tabla 7.8.4-2
(«AIs with predefined length»). Para cada AI se indica:

- ``fixed``: longitud fija del dato (sin contar el AI) o ``None`` si es variable.
- ``max``: longitud máxima del dato.
- ``kind``: ``N`` numérico, ``X`` alfanumérico (juego de caracteres 82), ``D`` fecha AAMMDD (numérica),
  ``N+X`` prefijo numérico seguido de alfanumérico.
- ``field``: nombre interno cuando el dato tiene significado para la recepción.
- ``weight``: frecuencia de uso en etiquetas de reactivos e insumos de laboratorio. Solo se usa para
  ordenar las interpretaciones posibles cuando faltan separadores; nunca para elegir una sin confirmación.

Los AI cuyo primer par de dígitos está en ``PREDEFINED_LENGTH_PREFIXES`` no necesitan separador FNC1 después
de su dato. Todos los demás deben terminar con FNC1 (GS) salvo que sean el último elemento del código.
"""

PREDEFINED_LENGTH_PREFIXES = {
    "00": 20, "01": 16, "02": 16, "03": 16, "04": 18, "11": 8, "12": 8, "13": 8, "14": 8, "15": 8, "16": 8,
    "17": 8, "18": 8, "19": 8, "20": 4, "31": 10, "32": 10, "33": 10, "34": 10, "35": 10, "36": 10, "41": 16,
}


def _ai(title, fixed=None, max_len=None, kind="X", field=None, weight=0, check_digit=False):
    return {"title": title, "fixed": fixed, "max": fixed if fixed else max_len, "kind": kind, "field": field,
            "weight": weight, "check_digit": check_digit}


AI = {
    "00": _ai("Código seriado de contenedor de envío (SSCC)", 18, kind="N", field="sscc", weight=2, check_digit=True),
    "01": _ai("GTIN del producto", 14, kind="N", field="gtin", weight=6, check_digit=True),
    "02": _ai("GTIN de productos contenidos", 14, kind="N", field="content_gtin", weight=2, check_digit=True),
    "03": _ai("GTIN de producto hecho a pedido", 14, kind="N", field="mto_gtin", weight=0, check_digit=True),
    "10": _ai("Número de lote", max_len=20, field="lot", weight=4),
    "11": _ai("Fecha de fabricación", 6, kind="D", field="manufacture_date", weight=4),
    "12": _ai("Fecha de vencimiento de pago", 6, kind="D", field="due_date", weight=0),
    "13": _ai("Fecha de envasado", 6, kind="D", field="pack_date", weight=1),
    "15": _ai("Fecha de consumo preferente", 6, kind="D", field="best_before", weight=2),
    "16": _ai("Fecha límite de venta", 6, kind="D", field="sell_by", weight=1),
    "17": _ai("Fecha de vencimiento", 6, kind="D", field="expiry_date", weight=6),
    "20": _ai("Variante interna del producto", 2, kind="N", field="variant", weight=0),
    "21": _ai("Número de serie", max_len=20, field="serial", weight=3),
    "22": _ai("Variante del producto de consumo", max_len=20, field="consumer_variant", weight=-1),
    "235": _ai("Número de serie extendido de terceros (TPX)", max_len=28, weight=-2),
    "240": _ai("Identificación adicional del producto", max_len=30, field="additional_id", weight=2),
    "241": _ai("Número de pieza del cliente", max_len=30, field="customer_part", weight=1),
    "242": _ai("Variante de producto hecho a pedido", max_len=6, kind="N", weight=-2),
    "243": _ai("Número de componente del empaque", max_len=20, weight=-1),
    "250": _ai("Número de serie secundario", max_len=30, field="secondary_serial", weight=1),
    "251": _ai("Referencia de la entidad de origen", max_len=30, field="source_ref", weight=0),
    "253": _ai("Identificador global de tipo de documento (GDTI)", max_len=30, kind="N+X", weight=-2),
    "254": _ai("Extensión del GLN", max_len=20, weight=-2),
    "255": _ai("Número global de cupón (GCN)", max_len=25, kind="N", weight=-2),
    "30": _ai("Cantidad variable", max_len=8, kind="N", field="var_count", weight=0),
    "37": _ai("Cantidad de artículos contenidos", max_len=8, kind="N", field="count", weight=1),
    "400": _ai("Número de orden de compra del cliente", max_len=30, field="order_number", weight=0),
    "401": _ai("Número global de identificación de consignación (GINC)", max_len=30, weight=-2),
    "402": _ai("Número global de identificación de envío (GSIN)", 17, kind="N", weight=-2),
    "403": _ai("Código de ruta", max_len=30, weight=-2),
    "410": _ai("GLN de destino", 13, kind="N", weight=-1),
    "411": _ai("GLN de facturación", 13, kind="N", weight=-1),
    "412": _ai("GLN del proveedor", 13, kind="N", weight=-1),
    "413": _ai("GLN de destino final", 13, kind="N", weight=-1),
    "414": _ai("GLN de ubicación física", 13, kind="N", weight=-1),
    "415": _ai("GLN de la parte que factura", 13, kind="N", weight=-2),
    "416": _ai("GLN del lugar de producción", 13, kind="N", weight=-2),
    "417": _ai("GLN de la parte", 13, kind="N", weight=-2),
    "420": _ai("Código postal de destino", max_len=20, weight=-2),
    "421": _ai("Código postal de destino con país", max_len=12, kind="N+X", weight=-2),
    "422": _ai("País de origen", 3, kind="N", field="origin_country", weight=-1),
    "423": _ai("País de procesamiento inicial", max_len=15, kind="N", weight=-2),
    "424": _ai("País de procesamiento", 3, kind="N", weight=-2),
    "425": _ai("País de desensamblado", max_len=15, kind="N", weight=-2),
    "426": _ai("País de procesamiento completo", 3, kind="N", weight=-2),
    "427": _ai("Subdivisión del país de origen", max_len=3, weight=-2),
    "7001": _ai("Número de stock OTAN (NSN)", 13, kind="N", weight=-2),
    "7003": _ai("Fecha y hora de vencimiento", 10, kind="N", weight=-1),
    "7004": _ai("Potencia activa", max_len=4, kind="N", weight=-2),
    "7006": _ai("Fecha de primera congelación", 6, kind="D", weight=-2),
    "7007": _ai("Fecha o período de cosecha", max_len=12, kind="N", weight=-2),
    "7020": _ai("Número de renovación", max_len=20, weight=-2),
    "7021": _ai("Estado funcional", max_len=20, weight=-2),
    "7022": _ai("Estado de revisión", max_len=20, weight=-2),
    "7023": _ai("Identificador global de activo individual de un ensamblaje", max_len=30, weight=-2),
    "7240": _ai("Número de protocolo", max_len=20, weight=-2),
    "8001": _ai("Productos en rollo", 14, kind="N", weight=-2),
    "8002": _ai("Identificador de teléfono celular", max_len=20, weight=-2),
    "8003": _ai("Identificador global de activo retornable (GRAI)", max_len=30, kind="N+X", weight=-2),
    "8004": _ai("Identificador global de activo individual (GIAI)", max_len=30, weight=-2),
    "8005": _ai("Precio por unidad de medida", 6, kind="N", weight=-2),
    "8006": _ai("Identificación de componente de un artículo (ITIP)", 18, kind="N", weight=-2),
    "8007": _ai("Número de cuenta bancaria (IBAN)", max_len=34, weight=-2),
    "8008": _ai("Fecha y hora de producción", max_len=12, kind="N", weight=-2),
    "8009": _ai("Indicador de sensor óptico", max_len=50, weight=-2),
    "8010": _ai("Identificador de componente/pieza (CPID)", max_len=30, weight=-2),
    "8011": _ai("Número de serie del CPID", max_len=12, kind="N", weight=-2),
    "8012": _ai("Versión de software", max_len=20, weight=-2),
    "8013": _ai("Número global de modelo (GMN)", max_len=25, weight=-2),
    "8017": _ai("Número global de relación de servicio (proveedor)", 18, kind="N", weight=-2),
    "8018": _ai("Número global de relación de servicio (receptor)", 18, kind="N", weight=-2),
    "8019": _ai("Instancia de relación de servicio", max_len=10, kind="N", weight=-2),
    "8020": _ai("Número de referencia de pago", max_len=25, weight=-2),
    "8026": _ai("ITIP de pieza contenida", 18, kind="N", weight=-2),
    "8110": _ai("Cupón (Norteamérica)", max_len=70, weight=-3),
    "8111": _ai("Puntos de fidelización", 4, kind="N", weight=-3),
    "8112": _ai("Cupón sin papel (Norteamérica)", max_len=70, weight=-3),
    "8200": _ai("URL de empaque extendido", max_len=70, weight=-3),
    "90": _ai("Información acordada entre socios comerciales", max_len=30, field="internal", weight=0),
}

# 91–99: información interna de la empresa (hasta 90 caracteres).
for _n in range(91, 100):
    AI[str(_n)] = _ai(f"Información interna de la empresa ({_n})", max_len=90, field="internal", weight=0)

# 310n–369n: medidas comerciales y logísticas (6 dígitos, n = posición del punto decimal).
_MEASURES = {
    "310": "Peso neto (kg)", "311": "Longitud (m)", "312": "Ancho (m)", "313": "Profundidad (m)",
    "314": "Área (m²)", "315": "Volumen neto (l)", "316": "Volumen neto (m³)", "320": "Peso neto (lb)",
    "330": "Peso bruto (kg)", "335": "Volumen bruto (l)", "336": "Volumen bruto (m³)",
}
for _base, _title in _MEASURES.items():
    for _d in range(10):
        AI[f"{_base}{_d}"] = _ai(f"{_title}, {_d} decimales", 6, kind="N", field="measure", weight=-1)

# 390n–393n: importes. 7030–7039: aprobación de procesador.
for _d in range(10):
    AI[f"390{_d}"] = _ai(f"Importe a pagar, {_d} decimales", max_len=15, kind="N", weight=-3)
    AI[f"392{_d}"] = _ai(f"Precio a pagar, {_d} decimales", max_len=15, kind="N", weight=-3)
    AI[f"703{_d}"] = _ai(f"Número de aprobación del procesador ({_d})", max_len=30, kind="N+X", weight=-3)

for _n in range(710, 717):
    AI[str(_n)] = _ai("Número nacional de reembolso sanitario (NHRN)", max_len=20, weight=-2)

CSET82 = set("!\"%&'()*+,-./0123456789:;<=>?ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghijklmnopqrstuvwxyz")


def lookup(code):
    """Devuelve (ai, definición) para el AI con que empieza `code`, probando 2, 3 y 4 dígitos."""
    for size in (2, 3, 4):
        ai = code[:size]
        if len(ai) == size and ai in AI:
            return ai, AI[ai]
    return None, None


def needs_fnc1(ai):
    return ai[:2] not in PREDEFINED_LENGTH_PREFIXES

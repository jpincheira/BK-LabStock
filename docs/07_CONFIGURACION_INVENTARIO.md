# 07. Configuración inicial del inventario

Siga el orden: cada elemento depende del anterior.

## 7.1 Secciones

**Catálogo → Secciones** (permiso `sections.manage`) → **Nueva**. Código corto (`HEM`, `BQ`, `MIC`, `BM`) y
nombre. Pueden anidarse (sección superior). Las secciones se desactivan, no se eliminan.

## 7.2 Ubicaciones

**Catálogo → Ubicaciones** → **Nueva**. Código único y legible (`HEM-REF01`), nombre, sección, tipo
(bodega, refrigerador, congelador, estante…), ubicación superior (p. ej. una repisa dentro de un
refrigerador) y rango de temperatura. Al recibir un producto cuyo rango de almacenamiento no calza con
el de la ubicación, el sistema advierte. Cada ubicación puede tener su etiqueta con QR.

## 7.3 Categorías, unidades y listas

**Catálogo → Categorías y listas** (permiso `catalogs.manage`):

- **Categorías y subcategorías** (Reactivos → Hematología, Controles, Calibradores, Insumos…).
- **Unidades de medida** (kit, caja, frasco, mL, unidad…).
- **Motivos de egreso**: los que se eligen al consumir o dar de baja. Los usados en movimientos históricos
  se desactivan, no se eliminan.

**Conversiones entre unidades.** En la ficha del producto, *Unidades alternativas* define equivalencias con
la unidad base (p. ej. 1 caja = 10 kits). Al ingresar o consumir puede elegirse la unidad alternativa y el
sistema convierte a la unidad base; el stock y los movimientos siempre se guardan en la unidad base.

## 7.4 Proveedores

**Abastecimiento → Proveedores** → **Nuevo**: razón social, RUT, contacto, correo, teléfono y tiempo de
entrega (días), que se usa en la predicción de reposición.

## 7.5 Productos

**Catálogo → Catálogo de reactivos** → **Nuevo producto**. Campos principales:

| Grupo | Campos | Para qué sirven |
|---|---|---|
| Identificación | Identificador interno (obligatorio), nombre, categoría, fabricante, marca, referencia, **código de barras del fabricante (GTIN/EAN)** | El GTIN permite consumir leyendo el código de la caja |
| Presentación y stock | Unidad, presentación, unidades por caja, determinaciones por kit, **stock mínimo**, máximo, punto de reposición, tiempo de reposición, criticidad, precio de referencia y moneda | Alertas de stock bajo, sugerencias de compra, valorización |
| Almacenamiento y estabilidad | Condiciones, temperaturas, **estabilidad tras apertura y tras reconstitución (días)**, controla vencimiento, **ingresa en cuarentena** | Vencimiento efectivo después de abrir; bloqueo hasta liberar |
| Asociaciones | Secciones autorizadas (vacío = todas), proveedores, observaciones | |

## 7.6 Lotes, vencimientos y precios

Los lotes se crean al **registrar un ingreso** (Operación → Ingresos → **Nuevo ingreso**): sección,
proveedor, documento, temperatura de recepción y, por cada línea, producto, ubicación, número de lote,
vencimiento, cantidad y precio unitario. Un ingreso se guarda completo o no se guarda.
Si el producto requiere cuarentena, el lote queda bloqueado hasta su liberación (vea el manual de usuario).

## 7.7 Carga del inventario inicial

### Opción A: importación masiva (recomendada para muchos productos)

**Administración → Importación masiva** (permiso `imports.run`). Tipos disponibles, en este orden:

1. **Categorías** (Nombre, Categoría superior)
2. **Proveedores** (Razón social, Nombre comercial, RUT, Contacto, Correo, Teléfono, Dirección, Tiempo de entrega)
3. **Ubicaciones** (Código, Nombre, Código de sección, Tipo, Código de ubicación superior, Temperaturas)
4. **Productos** (Identificador interno, Nombre, Unidad de medida, Categoría, Fabricante, Marca, Referencia,
   Código de barras, Stock mínimo/máximo, Punto y tiempo de reposición, Precio, Moneda, Determinaciones,
   Estabilidad tras apertura, Temperaturas, Controla vencimiento sí/no, Cuarentena sí/no)
5. **Precios de referencia** (Identificador interno, Precio, Moneda)
6. **Stock inicial** (Identificador del producto, Número de lote, Vencimiento DD-MM-AAAA, Cantidad,
   Código de ubicación, Precio unitario)

Procedimiento: elija el tipo → **Descargar plantilla** (Excel con encabezados y una fila de ejemplo) →
complete y guarde como `.xlsx` o `.csv` → **Subir** → revise la **asignación de columnas** (reconoce
encabezados similares) → **Vista previa**, que muestra los errores por fila → **Importar**. Si una sola
fila tiene errores no se guarda nada; corrija el archivo y repita. El stock inicial entra como ingreso
y queda en el libro de movimientos.

### Opción B: ingresos manuales

Un ingreso por documento o por sección desde **Ingresos**.

### Migración desde planillas Excel u otros sistemas (incluido InvenTree)

1. Exporte del sistema anterior a CSV/Excel (en InvenTree: *Parts* y *Stock* → Export).
2. Copie las columnas en las plantillas de LabStock (no cambie los encabezados).
3. Importe en el orden de 7.7 A, primero en una **instalación de pruebas**.
4. Verifique (7.8) y recién entonces repita en producción.

## 7.8 Verificar la consistencia

- **Operación → Inventario**: filtre por sección y compare los totales con el conteo físico o la planilla original.
- **Informes → Inventario actual** y **Inventario valorizado**: exporte a Excel y contraste.
- **Movimientos**: cada línea importada aparece como ingreso con su usuario y fecha.
- Realice un **inventario físico** inicial (manual de usuario) para partir con existencias verificadas.

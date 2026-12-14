# 07. Configuración inicial del inventario

Siga el orden: cada elemento depende del anterior.

## 7.1 Secciones

**Organización del laboratorio → Secciones** (permiso `sections.manage`) → **Nueva**. Código corto (`HEM`, `BQ`, `MIC`, `BM`) y
nombre. Pueden anidarse (sección superior). Las secciones se desactivan, no se eliminan.

## 7.2 Ubicaciones

Desde la versión 1.7.0 las ubicaciones se administran en **Organización del laboratorio**
([capítulo 29](29_ORGANIZACION_DEL_LABORATORIO.md)): registre cada refrigerador, congelador, bodega o armario
en **Unidades de almacenamiento → Nueva unidad** (código único y legible, p. ej. `REF-01`; tipo; modalidad de
uso general, compartido o exclusivo; finalidad; rango de temperatura) y sus estantes o cajones en
**Ubicaciones y compartimentos**. La sección indica quién usa un producto; la ubicación, dónde está. Al
recibir un producto cuyo rango de almacenamiento no calza con el de la ubicación, el sistema advierte (o lo
impide, según la política). Cada unidad y compartimento puede tener su etiqueta con código de barras.

## 7.3 Categorías, unidades y listas

**Catálogo → Categorías y listas** (permiso `catalogs.manage`). Todas las listas funcionan igual: buscar,
**Agregar**, **Modificar**, ordenar con ↑ ↓, **Desactivar** y **Reactivar**, **Registros asociados**
(qué reactivos o movimientos usan la opción) y **Eliminar**, que solo se permite si la opción no tiene
registros asociados. Una opción desactivada no se ofrece en registros nuevos, pero los existentes la
conservan. No se aceptan nombres repetidos (sin distinguir mayúsculas, tildes ni espacios).

- **Categorías y subcategorías** (Reactivos → Hematología, Controles, Calibradores, Insumos…). La
  subcategoría del reactivo se elige entre las hijas de la categoría.
- **Unidades de medida** (kit, caja, frasco, mL, unidad…).
- **Temperaturas de almacenamiento**: 8 opciones iniciales (Temperatura ambiente, 15 a 25 °C, 15 a 30 °C,
  2 a 8 °C, -20 °C, -80 °C, No requiere temperatura controlada, Según indicaciones del fabricante). Cada
  una puede tener límites mínimo y máximo en °C, que se usan para advertir si un lote se guarda en una
  ubicación con otra temperatura.
- **Equipos** y **Metodologías**: se asignan a los reactivos (varios de cada uno) y se ofrecen al registrar
  un consumo. **Mover a Metodologías** (o a Equipos) traslada una opción mal clasificada junto con sus
  reactivos.
- **Motivos de ingreso** (Compra, Donación, Devolución, Préstamo, Ajuste): opcionales al recibir.
- **Motivos de egreso**: los que se eligen al consumir o dar de baja.

**Conversiones entre unidades.** En la ficha del producto, *Unidades alternativas* define equivalencias con
la unidad base (p. ej. 1 caja = 10 kits). Al ingresar o consumir puede elegirse la unidad alternativa y el
sistema convierte a la unidad base; el stock y los movimientos siempre se guardan en la unidad base.

## 7.4 Proveedores y marcas

**Abastecimiento → Proveedores** → **Nuevo**: razón social, nombre comercial, RUT, contacto, correo,
teléfono, **tiempo habitual de entrega (días)** y **Marcas comercializadas**. El tiempo de entrega del
proveedor preferente es el tiempo de reposición de cada reactivo; si está vacío se muestra «No
configurado» y la predicción no calcula fecha de pedido. La tabla muestra la columna «Marcas
comercializadas» y se puede filtrar por marca; **Ficha** reúne datos, marcas y reactivos del proveedor.

**Abastecimiento → Marcas** → **Nueva marca**: nombre (único), descripción, sitio web, país de origen,
observaciones y proveedores que la comercializan. La relación proveedor–marca se edita desde cualquiera
de los dos lados y es la misma. No se puede quitar a un proveedor una marca que usan sus reactivos: primero
cambie esos reactivos. Una marca o proveedor desactivado deja de ofrecerse, pero los reactivos existentes
lo conservan; solo se elimina si no tiene registros asociados.

La marca identifica a quien fabrica o firma el producto; el proveedor es a quien se le compra. Un
fabricante no se registra como proveedor salvo que también venda directamente.

## 7.5 Productos

**Catálogo → Catálogo de reactivos** → **Nuevo producto**. El formulario tiene cinco grupos:

| Grupo | Campos | Para qué sirven |
|---|---|---|
| Información general | Identificador interno (obligatorio), nombre, nombre comercial, referencia, **código de barras del fabricante (GTIN/EAN)**, categoría y subcategoría, estado | El GTIN permite recibir y consumir leyendo la caja |
| Información comercial | **Marca**, **proveedores asociados**, **proveedor preferente**, precio de referencia y moneda | Al elegir la marca solo se ofrecen los proveedores que la comercializan, y al elegir proveedores solo sus marcas. Quien administra proveedores puede crear la marca o asociarla al proveedor desde el mismo formulario. Bajo el preferente se ve el tiempo de reposición |
| Presentación y almacenamiento | Unidad, presentación, unidades por presentación, determinaciones, **temperatura de almacenamiento**, condiciones especiales, estabilidad tras apertura y reconstitución, **ubicación habitual**, controla vencimiento y anticipación de alerta | La ubicación habitual se propone al recibir; la temperatura advierte ubicaciones incompatibles |
| Control de inventario | **Stock mínimo** y máximo, secciones autorizadas (vacío = todas), **requiere evaluación y liberación de lote** | Bajo el mínimo el reactivo requiere reposición; con evaluación, cada lote ingresa en cuarentena hasta liberarlo |
| Información técnica | **Equipos compatibles**, **metodologías asociadas**, clase regulatoria, observaciones | Filtros del catálogo e informes de consumo por equipo |

Filtros del catálogo (varios valores a la vez): marca, proveedor, proveedor preferente, categoría,
subcategoría, sección, temperatura, equipo, metodología y estado. El buscador encuentra por código,
nombre, referencia, marca y proveedor.

## 7.6 Lotes, vencimientos y precios

Los lotes se crean al **registrar un ingreso** (Operación → Ingresos → **Nuevo ingreso**): sección,
proveedor, documento, temperatura de recepción y, por cada línea, producto, ubicación, número de lote,
vencimiento, cantidad y precio unitario. Un ingreso se guarda completo o no se guarda.
Si el producto requiere cuarentena, el lote queda bloqueado hasta su liberación (vea el manual de usuario).

## 7.7 Carga del inventario inicial

### Opción A: importación masiva (recomendada para muchos productos)

**Administración → Importación masiva** (permiso `imports.run`). Tipos disponibles, en este orden:

1. **Categorías** (Nombre, Categoría superior)
2. **Marcas** (Nombre, Descripción, Sitio web, País de origen, Observaciones, Proveedores)
3. **Proveedores** (Razón social, Nombre comercial, RUT, Contacto, Correo, Teléfono, Dirección, Tiempo de
   entrega, Marcas separadas por punto y coma)
4. **Ubicaciones** (Código, Nombre, Código de sección, Tipo, Código de ubicación superior, Temperaturas)
5. **Productos** (Identificador interno, Nombre, Unidad de medida, Categoría, Subcategoría, Marca,
   Proveedores, Proveedor preferente, Referencia, Código de barras, Stock mínimo/máximo, Precio, Moneda,
   Determinaciones, Temperatura de almacenamiento, Equipos compatibles, Metodologías asociadas,
   Estabilidad tras apertura, Controla vencimiento sí/no, Requiere evaluación y liberación de lote sí/no).
   Marca, proveedores, temperatura, equipos y metodologías deben existir; una fila con una marca que el
   proveedor no comercializa se rechaza con su motivo.
6. **Precios de referencia** (Identificador interno, Precio, Moneda)
7. **Stock inicial** (Identificador del producto, Número de lote, Vencimiento DD-MM-AAAA, Cantidad,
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

# LabStock Manager — Arquitectura y plan (Fase 1)

Documento exigido por la sección 35 de la especificación: lo que se presenta antes de programar.
El estado real de avance está en [ESTADO.md](ESTADO.md).

## 1. Arquitectura propuesta

```
Navegador (React + TypeScript + Tailwind)
        │  HTTP(S), cookies de sesión + CSRF
        ▼
Caddy (proxy inverso; sirve la interfaz y deriva /api)
        ▼
Django 5.2 LTS + Django REST Framework (Gunicorn)
   ├── apps.core       secciones, configuración, listas de opciones, auditoría
   ├── apps.accounts   usuarios, roles, catálogo de permisos, acceso
   ├── apps.catalog    categorías, unidades, proveedores, productos
   ├── apps.inventory  ubicaciones, lotes, saldos, movimientos, ingresos, consumo
   ├── apps.samples    almacenamiento de muestras: racks, posiciones, escaneo, trazabilidad (1.6.0); sus tablas de
   │                   niveles, equipos y compartimentos son la estructura física central desde la 1.7.0
   └── apps.organization  organización del laboratorio: reglas de uso, árbol, contenido, duplicados, «Acerca de» (1.7.0; rediseñada en 1.7.1)
        ▼                         ▼
PostgreSQL 16 (datos)       Redis 7 (caché, bloqueo de accesos; cola de Celery en fases siguientes)
```

- Solo Caddy publica un puerto. PostgreSQL y Redis quedan en la red interna de Docker.
- Cada aplicación Django es un módulo con sus modelos, API y reglas; las fases siguientes agregan
  aplicaciones (`quality`, `purchasing`, `counts`, `customization`…) sin tocar las existentes.
- Toda variación de stock pasa por un único servicio transaccional (`apps/inventory/services.py`).
- La recepción por escaneo (`apps/receiving`) trabaja sobre borradores que no tocan el stock; al confirmar
  llama a ese mismo servicio dentro de una sola transacción. El intérprete de códigos
  (`apps/receiving/barcode/`: GS1, GTIN y reglas propietarias) es Python puro y no accede a la base de datos.
  Los módulos futuros (transferencias, conteos, módulos personalizados) deben usarlo; no escriben saldos.
- **Sección y ubicación son independientes (1.7.0).** La sección dice quién usa o administra; la ubicación,
  dónde está. La estructura física (niveles → unidad de almacenamiento → compartimentos) es única y la
  comparten inventario y muestras. `inventory.Location` es la «dirección de stock» enlazada a una unidad o
  compartimento. Un saldo sin sección es stock compartido (lo consumen las secciones autorizadas en
  `Product.sections`); con sección, está reservado. Cada consumo registra su `consumer_section`. Las reglas
  efectivas (herencia que solo restringe) están en `apps/organization/rules.py`. Modelo de datos y API: 29.16 y
  29.17.
- El almacenamiento de muestras (`apps/samples`, 1.6.0) es independiente del inventario: las muestras no son
  productos ni lotes y no mueven saldos. Sus reglas están en `apps/samples/services.py` (asignación de
  posiciones, sesiones de escaneo con bloqueo del rack, traslados, retiros, conservación y descarte); la
  geometría de racks (`apps/samples/geometry.py`) es Python puro. La ubicación de una muestra se deriva de
  su posición → rack → compartimento → equipo → niveles, por lo que trasladar un rack actualiza todas sus
  muestras. Detalle en el capítulo 28.

## 2. Modelo de base de datos

Implementado (núcleo):

| Entidad | Propósito | Restricciones clave |
|---|---|---|
| `User`, `Role` | Usuarios, roles con lista de permisos, secciones accesibles | usuario único; rol `superadmin` protegido |
| `Section` | Secciones y subsecciones | código único; jerarquía sin ciclos |
| `SystemSetting` | Configuración institucional (clave → JSON) | — |
| `OptionList`, `OptionItem` | Listas administrables (motivos de egreso) | código único por lista; se desactivan, no se borran |
| `AuditLog` | Auditoría con valor anterior y nuevo | solo inserción (ORM + disparador SQL) |
| `Category`, `UnitOfMeasure`, `Supplier` | Catálogos | RUT único cuando existe |
| `Product`, `ProductSupplier` | Catálogo maestro | identificador interno único; `min_stock ≥ 0`; rango de temperatura válido |
| `Location` | Ubicaciones jerárquicas por sección | código único; padre de la misma sección |
| `Lot` | Lote de un producto, estado de calidad, fechas | único por (producto, n.º de lote) |
| `StockBalance` | Saldo por lote y ubicación | único por (lote, ubicación); **`quantity ≥ 0` (CHECK)** |
| `StockMovement` | Libro de movimientos | solo inserción; `balance_after = balance_before + quantity` (CHECK); clave de idempotencia única; una sola reversión por movimiento |
| `Receipt`, `ReceiptItem` | Recepciones | cantidad > 0 |
| `ConsumptionSession` | Sesión de consumo por escáner | — |
| `ProductCode` | Códigos de cada producto (GTIN, alternativos, interno, propietario) con presentación | un código activo pertenece a un solo producto; un GTIN principal por producto |
| `BarcodeFormatRule`, `BarcodeFormatRuleVersion` | Formatos propietarios de fabricantes y su historial | versión incremental; ejemplos obligatorios |
| `BarcodeInterpretation` | Lectura elegida y recordada para un código ambiguo | única por código normalizado |
| `ReceptionDraft`, `ReceptionLine` | Borrador de recepción por escaneo y sus filas | clave de confirmación única (idempotencia); la fila se enlaza a su `ReceiptItem` al confirmar |
| `ScanEvent`, `ReceptionLog` | Cada lectura individual y la bitácora del borrador | único por (borrador, n.º) y (borrador, id. de cliente) |

Relación central: `Product 1—N Lot 1—N StockBalance N—1 Location N—1 Section`, y
`StockMovement` referencia producto, lote, sección, ubicación, usuario, motivo y, si corresponde,
el movimiento que revierte. La suma de movimientos de un lote en una ubicación es siempre igual a su saldo.

Pendiente de modelar (fases 3–5): `StockItems` (unidades individuales), `OpenedReagents`, `Transfers`,
`QualityEvaluations`, `LotReleases`, `PurchaseRequests/Orders`, `PhysicalInventories`, `StockAdjustments`,
`Notifications`, `Currencies/ExchangeRates`, `Attachments` y las entidades de personalización de la sección 36.20.

## 3. Matriz de roles y permisos

Los permisos son códigos `módulo.acción`. Cada endpoint declara el permiso que exige y se deniega por
defecto. El frontend usa los mismos códigos solo para ocultar lo que el usuario no puede hacer.

| Permiso | Superadmin | Adm. inventario | Supervisor | Operador | Compras | Auditor |
|---|:-:|:-:|:-:|:-:|:-:|:-:|
| Ver dashboard, productos, existencias | ✔ | ✔ | ✔ | ✔ | ✔ | ✔ |
| Ver precios y costos | ✔ | ✔ | ✔ | | ✔ | ✔ |
| Crear y modificar productos / catálogos | ✔ | ✔ | | | | |
| Registrar ingresos | ✔ | ✔ | ✔ | | | |
| Ver y continuar borradores de recepción ajenos; autorizar serie repetida | ✔ | ✔ | ✔ | | | |
| Administrar formatos de códigos de barras | ✔ | ✔ | | | | |
| Registrar consumos | ✔ | ✔ | ✔ | ✔ | | |
| Dar de baja (vencimiento, deterioro, pérdida) | ✔ | ✔ | ✔ | | | |
| Continuar pese a advertencia FEFO | ✔ | ✔ | ✔ | | | |
| Ver movimientos | ✔ | ✔ | ✔ | ✔ | | ✔ |
| Revertir movimientos | ✔ | ✔ | ✔ | | | |
| Modificar lotes | ✔ | ✔ | ✔ | | | |
| Modificar fechas de vencimiento | ✔ | ✔ | | | | |
| Liberar, rechazar o retirar lotes | ✔ | | ✔ | | | |
| Administrar ubicaciones | ✔ | ✔ | | | | |
| Ver / administrar proveedores | ✔ | ✔ | ver | | ✔ | ver |
| Administrar secciones, usuarios, configuración | ✔ | | | | | |
| Ver usuarios y auditoría | ✔ | | | | | ✔ |

Además del permiso, cada usuario solo ve y opera las **secciones** que tiene asignadas (o todas).
Los roles son editables y pueden crearse nuevos desde *Usuarios y permisos*.
Pendiente: permisos por ubicación, categoría, producto, registro y campo (sección 36.15).

## 4. Mapa de navegación

- **Operación:** Dashboard · Consumos · Ingresos · Inventario · Lotes y vencimientos · Movimientos
- **Catálogo:** Catálogo de reactivos · Proveedores · Ubicaciones · Secciones · Categorías y listas
- **Administración:** Usuarios y permisos · Auditoría · Configuración

El menú solo muestra módulos implementados. Se agregarán, al construirlos: Transferencias, Reactivos
abiertos, Control de calidad, Inventario físico, Solicitudes y órdenes de compra, Estadísticas, Informes,
Notificaciones y el centro de Administración del sistema (personalización).

## 5. Principales flujos de trabajo

**Ingreso.** Sección → proveedor y documento → uno o más ítems (producto, lote, vencimiento, cantidad,
ubicación) → transacción única: crea o reutiliza el lote, lo deja *aprobado* o *en cuarentena* según el
producto, suma el saldo y escribe un movimiento por ítem. Si algo falla, no se registra nada.

**Consumo por escáner.** Código → se resuelve a lote (código interno, GS1 con GTIN + lote, o código del
producto). Si es inequívoco y está activado el descuento automático, se descuenta; si no, el usuario elige
entre los candidatos ordenados por rotación. Antes de descontar se verifica: acceso a la sección, estado de
calidad, vencimiento efectivo, existencia de un lote que deba salir antes (FEFO/FIFO), escaneo duplicado y
stock suficiente bajo bloqueo de fila.

**Liberación de lote.** *Cuarentena / pendiente / en evaluación* → *aprobado*, *rechazado* o *retirado*,
con permiso específico y registro en auditoría. Rechazado y retirado bloquean el consumo.

**Corrección.** Un movimiento no se edita ni se borra: se revierte con otro compensatorio y justificación.

## 6. Plan de desarrollo

| Fase | Contenido | Estado |
|---|---|---|
| 1 | Arquitectura, modelo, permisos, navegación | Hecho (este documento) |
| 2 | Autenticación, usuarios y permisos, secciones, productos, lotes, ubicaciones, ingresos, egresos, inventario, auditoría | Hecho y probado |
| 3 | Etiquetas, transferencias, reactivos abiertos por unidad, alertas y notificaciones, inventario físico | Hecho y probado (falta correo y conversiones de unidades) |
| 4 | Evaluación y liberación de lotes, compras | Hecho y probado (falta evaluación de proveedores, cotizaciones y adjuntos) |
| 5 | Estadísticas, predicción, informes, importación, respaldos, tokens de API, personalización (sección 36) | Hecho y probado salvo el motor de personalización, que sigue pendiente |
| 6 | Seguridad (2FA, HTTPS), scripts de Windows, documentación 01–20, centro de ayuda, validación | Hecho y probado salvo los scripts de Windows (sin probar) y los recorridos guiados |

## 7. Decisiones técnicas y justificación

- **Django 5.2 LTS** (soporte hasta 2028) y **PostgreSQL 16**: transacciones, `SELECT … FOR UPDATE`,
  restricciones CHECK y disparadores, que son la base de la integridad del inventario.
- **Saldo + libro de movimientos en la misma transacción.** El saldo permite bloquear y validar rápido;
  el libro da la trazabilidad. Restricciones en la base de datos garantizan que no diverjan.
- **Inmutabilidad en dos capas.** El ORM rechaza modificar o borrar movimientos y auditoría, y un disparador
  de PostgreSQL lo rechaza también para quien entre por SQL.
- **Sesión con cookie HttpOnly + CSRF** en lugar de tokens en el navegador: el token nunca queda al alcance
  de JavaScript. Los tokens de alcance limitado para integraciones se agregan en la fase 5.
- **Sin eliminación física** de catálogos, usuarios ni opciones: se desactivan para conservar el historial.
- **Cantidades decimales (3 decimales) con `Decimal`**, nunca coma flotante.
- **Vencido y agotado son estados derivados** (de la fecha efectiva y del saldo), no valores guardados,
  para que no puedan quedar desactualizados.
- **Filtros en la URL y recordados por pantalla**: sobreviven a recargar, navegar y a la actualización
  automática del dashboard.

### 7.1 Capas visuales y ventanas modales (1.7.1)

**Una sola jerarquía de capas.** Los valores de `z-index` se definen una vez, como variables en
`frontend/src/index.css`, y Tailwind los expone con nombre (`tailwind.config.js`). De menor a mayor:

| Capa | Variable / clase | Valor | Qué contiene |
|------|------------------|-------|--------------|
| Base | (sin `z-index`) | auto | Contenido principal, tarjetas, tablas y **gráficos**; barra lateral (`sticky`) y barra superior |
| Resaltes | `--z-raised` / `z-raised` | 10 | Posición de rack destacada |
| Fijos | `--z-sticky` / `z-sticky` | 20 | Menús cortos de una fila; reservada para elementos fijos que deban quedar sobre su contenido |
| Desplegables | `--z-dropdown` / `z-dropdown` | 30 | Menús desplegables y listas de sugerencias |
| Ventanas de trabajo | `--z-overlay` / `z-overlay` | 40 | `Modal` (formularios) y asistente de puesta en marcha |
| Recorrido | `--z-tour` / `z-tour` | 45 | Elemento destacado por un recorrido guiado |
| Emergentes | `--z-popover` / `z-popover` | 50 | Notificaciones, avisos, selectores abiertos dentro de una ventana, tarjeta del recorrido |
| Modal global | `--z-modal` / `z-modal` | 60 | `ModalLayer`: fondo oscuro y, dentro, la ventana |

Las clases numéricas que ya existían (`z-10` … `z-50`) coinciden con estos valores; el código nuevo debe usar los
nombres. No se usan valores «muy altos» para ganar una disputa de capas: si algo queda debajo de lo que debería,
la causa es un **contexto de apilamiento**, no un número pequeño.

**Por qué un portal.** Un `z-index` solo compite dentro del contexto de apilamiento de su antecesor. La barra
lateral es `position: sticky`, lo que crea un contexto propio en la capa base; hasta la 1.7.0 «Acerca de» se
dibujaba dentro de ella, así que su `z-50` no salía de ese contexto y cualquier elemento posicionado del
contenido que viniera después en el documento (el contenedor `position: relative` de los gráficos, sus
tooltips) se pintaba encima. Además heredaba el color de texto de la barra lateral. Subir el número no lo
resolvía. (Desde la 1.9.0 el acceso «Acerca de» es una opción más del menú, tras «Ayuda»; la ventana sigue
dibujándose en el portal.)

**`ModalLayer`** (`frontend/src/components/ModalLayer.tsx`) dibuja la ventana con `createPortal` en
`document.body`, de modo que compite en la raíz del documento. El portal conserva los contextos de React
(sesión, personalización, consultas) y hereda el tema y las variables CSS, que viven en `<html>`. Mientras
está abierta: el resto de `<body>` queda `inert` (sin clics, sin foco —tampoco el que piden por programa los
campos de escaneo— y fuera del árbol de accesibilidad), la página no se desplaza, Tab y Shift+Tab circulan
dentro de la ventana, las teclas que no van dirigidas a ella se descartan (una lectura de código de barras no
llega a la pantalla de fondo) y Escape o un clic en el fondo la cierran devolviendo el foco a quien la abrió.
La ventana crea su propio contexto (`isolation: isolate`), donde pueden vivir sus tooltips o menús.

**Otras ventanas.** `Modal` (`ui.tsx`) y el asistente de puesta en marcha se dibujan dentro de `<main>`, que no
crea contexto de apilamiento, por lo que no sufren la superposición; sí carecen de `inert` y de retención del
foco. Pueden migrarse a `ModalLayer` sin cambiar su contenido; se dejó fuera del alcance de la 1.7.1.

## 8. Riesgos y limitaciones identificados

- **Alcance.** La especificación completa (en especial la plataforma Low-Code de la sección 36 y los 20
  manuales de la sección 37) equivale a varios meses de trabajo de un equipo. Se entrega por fases
  verificables; lo no construido se declara como pendiente, no se simula.
- **Personalización vs. integridad.** Campos, flujos y módulos configurables no deben poder saltarse las
  reglas del inventario. Se resolverá con metadatos (JSONB) sobre un núcleo relacional protegido.
- **Apertura por lote.** Hoy la fecha de apertura es del lote completo. El control por frasco o kit
  individual requiere `StockItems`/`OpenedReagents` (fase 3).
- **Vencimiento efectivo en consultas.** Los filtros de listas usan la fecha de vencimiento original; el
  bloqueo de consumo sí usa la fecha efectiva. Se unificará al modelar reactivos abiertos.
- **Monedas.** Los valores se muestran por moneda, sin conversión, hasta implementar tipos de cambio.
- **Cumplimiento ISO 15189:2022.** El software aporta trazabilidad y controles; no garantiza por sí solo
  el cumplimiento. Antes de usarlo con datos reales debe ejecutarse la validación de la sección 37.21.
- **HTTPS y Windows.** La instalación verificada es Linux con Docker, por HTTP y por HTTPS con autoridad
  interna. Los scripts PowerShell existen pero no se han ejecutado en Windows.

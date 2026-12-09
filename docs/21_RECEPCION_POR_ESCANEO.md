# 21. Recepción de productos por escaneo (tutorial)

Desde la versión 1.1.0, **Operación → Ingresos → Registrar ingreso** abre una pantalla de recepción
pensada para el lector de códigos de barras: cada lectura suma una unidad a una lista de trabajo
(borrador) que se puede revisar, corregir y guardar, y el stock solo cambia al pulsar
**Confirmar ingreso**. El ingreso manual sigue disponible en la misma pantalla.

## 21.1 Antes de empezar

- El lector debe estar en modo teclado con sufijo **Enter** (vea [08_CODIGOS_DE_BARRAS.md](08_CODIGOS_DE_BARRAS.md)).
  Para GS1 conviene que transmita el separador FNC1 como carácter **GS**; si el lector lo envía como
  `Ctrl+]`, la pantalla lo reconoce igual.
- Permiso necesario: `receipts.create`. Para asociar códigos nuevos a un producto: `products.manage`.
  Para autorizar un número de serie repetido: `receipts.authorize_serial`. Para ver y continuar
  borradores de otras personas: `receipts.manage_drafts`. Para crear formatos propietarios:
  `barcodes.manage`.

## 21.2 Recibir productos paso a paso

1. **Ingresos → Registrar ingreso.** Se crea un borrador con número `REC-000001` y se abre la pantalla.
2. En **Datos de la recepción** elija la **sección de destino**, la **ubicación predeterminada**, el
   proveedor y, si corresponde, la **orden de compra** (con **Cargar pendientes** se agregan las líneas
   pendientes de la orden). Los datos se guardan solos.
3. Con el cursor en el **campo de escaneo** (grande, arriba), lea el primer envase. El campo se limpia y
   conserva el foco: lea el siguiente. **Enter procesa el código; nunca confirma el ingreso.**
4. Cada lectura muestra un recuadro de color y un sonido:
   - verde: reconocido y correcto;
   - amarillo: reconocido con advertencias (por ejemplo, vence pronto);
   - rojo: requiere acción (código no reconocido, producto desconocido, lote o vencimiento faltante).
   El botón de altavoz activa o silencia el sonido.
5. Las lecturas del mismo producto, lote, vencimiento, presentación y ubicación se agrupan en una fila
   cuya cantidad aumenta de uno en uno. Un lote o vencimiento distinto abre otra fila.
6. Revise la tabla **Productos recibidos**. La última fila escaneada queda resaltada. Con **Columnas**
   elige qué columnas ver; la preferencia se recuerda en ese equipo.
7. Pulse **Confirmar ingreso** (botón de la pantalla, no Enter). Aparece el resumen: productos, unidades,
   lotes, advertencias y filas que impiden confirmar. Confirme de nuevo en el resumen.
8. Al terminar se muestra «Ingreso confirmado» y el enlace **Comprobante de recepción (PDF)**.

**Resultado esperado:** se crea un ingreso por sección, con sus lotes y movimientos, en una sola
operación (todo o nada). Un doble clic o una conexión lenta no duplican el ingreso.

## 21.3 Contadores y botones

Arriba de la tabla se ven **Escaneos**, **Unidades**, **Productos** y **Lotes**, y la tarjeta
**Último producto escaneado**. Botones:

| Botón | Qué hace |
|---|---|
| Deshacer último escaneo | Resta la última lectura contada (queda en el historial como «deshecha») |
| Agregar producto manualmente | Abre el formulario de línea sin escanear |
| Guardar borrador | Guarda y vuelve a Ingresos; el borrador aparece en «Recepciones pendientes» |
| Limpiar recepción | Vacía la lista (pide confirmación; las lecturas siguen en el historial) |
| Descartar borrador | Anula el borrador sin registrar nada |
| + / − / Editar / Eliminar fila | Ajustan o corrigen cada fila |

En **Editar** se cambian producto, lote, vencimiento, fabricación, serie, cantidad, ubicación, precio y
observaciones, y se ve el **código original escaneado**, la interpretación y los **escaneos
individuales** de la fila (cada uno puede eliminarse). Nada de esto modifica el catálogo.

## 21.4 Estados de validación de cada fila

| Estado | Significado | ¿Permite confirmar? |
|---|---|---|
| Correcto | Producto identificado y datos completos | Sí |
| Correcto con advertencias | Por ejemplo, vence pronto, GTIN no asociado al producto, exceso sobre la orden | Sí (el exceso pide justificación) |
| Pendiente de revisión | El código admite varias lecturas o falta revisar la interpretación | No |
| Producto no reconocido | El código se interpretó pero el producto no está en el catálogo | No |
| Código no reconocido | No se pudo interpretar el código | No |
| Error de validación | Falta lote o vencimiento, producto vencido o inactivo, GTIN escaneado inválido, etc. | No |

## 21.5 Qué hacer con un código ambiguo («Elegir lectura»)

En GS1 sin separadores, un lote de largo variable puede «tragarse» los datos que siguen. LabStock
**nunca adivina**: si hay más de una lectura posible, la fila queda *Pendiente de revisión* y solo
muestra los datos comunes a todas. Pulse **Elegir lectura**, compare las opciones (lote, vencimiento,
fabricación, referencia) con lo impreso en el envase y elija **Usar esta interpretación**. Quien tenga
`products.manage` puede marcar que se **recuerde** la elección para ese código exacto. Si ninguna opción
sirve, use **Completar a mano**.

## 21.6 Producto no reconocido

El diálogo muestra lo que se pudo extraer del código y ofrece:

- **Buscar un producto existente** y, con permiso, **asociar el código** a ese producto (con su tipo y
  presentación) para que la próxima lectura lo reconozca.
- **Crear un producto nuevo en el catálogo** (pestaña nueva) y luego asociarlo.
- **Registrar como pendiente de identificación** para resolverlo después (impide confirmar hasta resolverlo).
- **Corregir el código escaneado** si la lectura salió mal (el original se conserva).
- **Cancelar la lectura**.

## 21.7 Duplicados y números de serie

- Si el lector manda dos veces el mismo código en menos de «Recepción: lectura doble del lector»
  (Configuración → Reglas de inventario, 700 ms por omisión), la segunda lectura se ignora y queda en el historial.
- Un número de serie ya recibido (en este borrador o en ingresos anteriores) **no se cuenta**: aparece
  el diálogo de serie repetida. Solo quien tiene `receipts.authorize_serial` puede contarlo con
  justificación.
- Cada lectura lleva un identificador único: si la red falla, la pantalla la guarda en el equipo y la
  reenvía al recuperar la conexión sin contarla dos veces.

## 21.8 Borradores pendientes

Un borrador se guarda en el servidor con cada lectura: si se cierra el navegador o se corta la luz, se
continúa desde **Ingresos → Recepciones pendientes**. Cada persona ve sus borradores; quien tiene
`receipts.manage_drafts` ve todos.

## 21.9 Formatos propietarios de fabricantes

Algunos fabricantes imprimen códigos que no siguen GS1 (por ejemplo `116470?2500013959`: lote `116470`
y referencia `2500013959`). Para que LabStock los entienda, cree una regla en
**Administración → Formatos de códigos** (permiso `barcodes.manage`).

1. **Nueva regla.** Indique fabricante, nombre y prioridad (la menor se prueba primero).
2. Elija el **modo**:
   - **Posiciones**: cada dato ocupa posiciones fijas (desde–hasta, contando desde 1 e incluyendo el prefijo).
   - **Separador**: el código se divide por un carácter (por ejemplo `*`); cada dato es un número de segmento.
   - **Expresión regular**: con grupos con nombre `gtin`, `ref`, `lot`, `expiry`, `mfg`, `serial`;
     por ejemplo `R(?P<ref>\d{5})L(?P<lot>\w+)E(?P<expiry>\d{4})`.
3. Restrinja a qué códigos aplica: prefijo, sufijo, largo mínimo y máximo, o una expresión regular de filtro.
4. Si hay fechas, elija el **formato de fecha** (`YYMMDD`, `DDMMYYYY`, `MMYY`, …). Sin día se usa el
   último día del mes.
5. Agregue al menos un **código de ejemplo** real. El **simulador** muestra al instante qué datos extrae.
6. **Validar** comprueba que todos los ejemplos se interpreten, que los campos no se superpongan y que la
   regla no contradiga otra con la misma prioridad. Luego **Guardar**.
7. Marque **Antes de GS1** solo si los códigos del fabricante podrían confundirse con GS1.

Ejemplo para `116470?2500013959`: modo Posiciones, largo 17 a 17, filtro `\d{6}.\d{10}`, lote 1–6,
referencia 8–17.

Cada cambio crea una **versión** nueva (botón **Versiones**). Las recepciones guardan la regla y la
versión usada, así que modificar o desactivar una regla no altera ingresos anteriores. El simulador
independiente, al final de la página, prueba cualquier código contra todas las reglas activas.

## 21.10 Códigos de cada producto

En **Catálogo → Productos → Códigos** se administran los códigos de un producto: GTIN principal, GTIN
alternativos, código del fabricante, interno, de proveedor o propietario, con su presentación (unidad,
caja, kit, pack). Un código activo no puede pertenecer a dos productos. El GTIN se valida con su dígito de
control. Un código ya usado en ingresos confirmados no se elimina: se desactiva.

## 21.11 Trazabilidad

En **Ingresos** (detalle) y en **Movimientos** (ingresos), el botón de código escaneado muestra el código
original, cómo se interpretó, la regla aplicada, quién lo leyó y cuándo. La auditoría registra cada
lectura, corrección, autorización y la confirmación.

## 21.12 Advertencias

- Una lectura cuenta siempre **1 unidad** de la presentación escaneada. Si el código corresponde a una
  caja, la conversión a unidades base la hace el sistema solo con un factor configurado en el producto.
- Un apóstrofo tipográfico (’) o un `?` en lugar de un guion suelen indicar el idioma de teclado del
  lector mal configurado: la pantalla lo advierte.
- Si el producto exige cuarentena, los lotes ingresan *En cuarentena* igual que en el ingreso manual.

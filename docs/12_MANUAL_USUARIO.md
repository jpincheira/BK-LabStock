# 12. Manual de usuario (operación diaria)

Cada procedimiento indica **dónde**, **pasos**, **resultado esperado** y **advertencias**. Lo que ve cada
persona depende de su rol y de sus secciones; si falta un menú, pida el permiso al administrador.

Reglas que el sistema aplica siempre:

- El stock **nunca** queda negativo, ni con dos personas consumiendo a la vez.
- Los movimientos **no se editan ni se borran**: se corrigen con una reversión justificada.
- No se puede consumir un lote **vencido**, **en cuarentena/sin liberar**, **rechazado** o **retirado**.
- Todo queda registrado: quién, cuándo, qué, stock anterior y posterior.

## 12.1 Registrar el ingreso de un reactivo (y un lote nuevo)

**Dónde:** Operación → Ingresos → **Registrar ingreso**. El tutorial completo, con lector de códigos,
códigos ambiguos, productos no reconocidos y formatos de fabricantes, está en
[21_RECEPCION_POR_ESCANEO.md](21_RECEPCION_POR_ESCANEO.md).

1. En **Datos de la recepción**: sección de destino, ubicación predeterminada, proveedor, **motivo de
   ingreso** (opcional: Compra, Donación, Devolución, Préstamo, Ajuste), n.º de factura o guía, orden de
   compra si corresponde (**Cargar pendientes** trae sus líneas), fecha, temperatura, condiciones de
   transporte y embalaje. Si el reactivo tiene **ubicación habitual**, se propone para sus filas.
2. **Lea cada envase** con el lector en el campo de escaneo: cada lectura suma 1 unidad y se agrupa por
   producto, lote, vencimiento, presentación y ubicación. Sin lector, use **Agregar producto
   manualmente** (producto, lote, vencimiento, cantidad, ubicación y precio).
3. Corrija las filas en rojo o azul (**Editar**, **Elegir lectura**, **Identificar**).
4. **Confirmar ingreso** → revise el resumen → **Confirmar ingreso**.

**Resultado esperado:** el lote aparece en Inventario y en Lotes y vencimientos, con un movimiento de
ingreso, y queda disponible el comprobante PDF. Si el producto exige cuarentena, el lote queda *En
cuarentena* y no se puede consumir hasta liberarlo (12.9). Mientras no confirme, la lista es un
borrador: puede cerrarla y continuarla desde **Recepciones pendientes**.

**Advertencias:** Enter solo procesa la lectura; nunca confirma. El sistema avisa si el lote viene
vencido o vence pronto, o si la temperatura de la ubicación no calza con la del producto. El ingreso se
guarda completo o no se guarda.

Ejemplo: 5 kits de «Control hematológico nivel normal», lote HC7781, vence 26-02-2027, en HEM-REF01.

## 12.2 Registrar un consumo

**Dónde:** Operación → Consumos.

1. Compruebe la **sección consumidora** (franja superior): es la sección a cuyo nombre se descuenta. Si
   pertenece a una sola sección, ya está elegida; si pertenece a varias, se propone la predeterminada y puede
   cambiarla. Queda activa durante toda la sesión de escaneo (ver [29](29_ORGANIZACION_DEL_LABORATORIO.md)
   §29.7). Elija el motivo (p. ej. *Consumo rutinario*). Si corresponde, indique el **equipo o la
   metodología** (la lista los muestra agrupados) para los informes de consumo por equipo.
2. Lea la etiqueta o el código del fabricante, o escríbalo y presione Enter.
3. Si el código corresponde a varios lotes, elija uno (aparecen en orden de rotación).

**Resultado esperado:** confirmación verde con sonido, el producto en la lista de la sesión y 1 unidad
menos. La lista se puede descargar en CSV o limpiar (limpiar no borra movimientos).

**Advertencias:**

- Si existe un lote que debería usarse antes (FEFO/FIFO), aparece una advertencia. Solo con permiso
  puede continuar, escribiendo una justificación.
- Si lee el mismo código dos veces en pocos segundos, se pide confirmar el duplicado.
- Si el descuento automático está desactivado, confirme cada lectura.

## 12.3 Consumir por código de barras

Es el mismo procedimiento de 12.2 con el lector (vea [08](08_CODIGOS_DE_BARRAS.md)). El código GS1 del
fabricante identifica el lote exacto; la etiqueta interna de LabStock también.

## 12.4 Registrar la apertura de un reactivo

**Dónde:** Operación → Reactivos abiertos → **Registrar apertura**.

1. Sección y unidad que se abre (lote).
2. Contenido inicial y su unidad (p. ej. 5 mL, o vacío para usar las determinaciones por kit del producto).
3. Fecha de apertura (no puede ser futura) y observaciones.

**Resultado esperado:** se descuenta 1 unidad del stock cerrado y se crea un envase abierto `AB-n` con su
**vencimiento efectivo** (el menor entre el vencimiento del lote y la apertura + estabilidad del producto).

## 12.5 Registrar consumos parciales

**Dónde:** Reactivos abiertos → en la fila del envase **Registrar uso** → cantidad (p. ej. 1,5 mL).

**Resultado esperado:** el remanente baja (p. ej. 3,5 / 5 mL) y queda en el historial del envase.
Al abrir el detalle del envase, **Marcar terminado** cuando se acabe; si se descarta antes, escriba el motivo en Observaciones y pulse **Descartar**.

## 12.6 Registrar una reconstitución

**Dónde:** Reactivos abiertos → detalle del envase → **Registrar reconstitución hoy**. El vencimiento efectivo
pasa a considerar la *estabilidad tras reconstitución* del producto. Un envase vencido queda bloqueado.

## 12.7 Transferir reactivos entre secciones

**Dónde:** Operación → Transferencias → **Solicitar transferencia**: origen, destino (sección o
ubicación), lote y cantidad.

Flujo: *Solicitada* → **Aprobar** o **Rechazar** (supervisor) → **Despachar** (origen) → **Recibir**
(destino). Mientras está *En tránsito* el stock no figura en ninguna ubicación, para no duplicarlo. Puede
cancelarse antes del despacho.

## 12.8 Control de calidad de un lote

**Dónde:** Operación → Control de calidad. Para lotes sin liberar: registre metodología, lote de
referencia, criterios y resultados, y **Enviar a revisión**. El supervisor revisa y libera o rechaza.
Mientras está en evaluación, el lote solo puede consumirse con el motivo «Evaluación de reactivo». El
informe se descarga en PDF con espacio para firmas.

## 12.9 Liberar, rechazar o retirar un lote

**Dónde:** Lotes y vencimientos → lote → cambio de estado (permiso `lots.release`).

- **Liberar (aprobado):** permite consumirlo.
- **Rechazar:** bloquea su consumo (p. ej. falló el control de calidad).
- **Retirar:** bloquea su consumo y el de sus envases abiertos (p. ej. alerta del fabricante).

Se pide motivo; queda en auditoría y en la trazabilidad del lote.

## 12.10 Registrar un reactivo vencido (baja)

**Dónde:** Consumos, eligiendo el motivo de baja (*Vencimiento*, *Deterioro*, *Pérdida*…), con permiso
`consumption.dispose`. El lote vencido no puede consumirse para uso normal, pero sí darse de baja.

## 12.11 Corregir un movimiento incorrecto

**Dónde:** Operación → Movimientos → fila → **Revertir** → escriba la justificación → **Revertir movimiento**.

**Resultado esperado:** se crea un movimiento compensatorio y el stock vuelve al valor anterior. El
movimiento original sigue visible. Cada movimiento puede revertirse una sola vez. Requiere
`movements.reverse`.

## 12.12 Realizar un inventario físico y conciliar diferencias

**Dónde:** Operación → Inventario físico → **Iniciar conteo**: alcance (general, sección, categoría,
ubicación, equipo, producto o lote) y si es **ciego** (sin mostrar el stock esperado).

1. **Escanee** cada unidad (o escriba la cantidad en la fila). Si el código no trae el lote, elija la fila;
   agregue los lotes encontrados que no estaban en el sistema. Use **Deshacer** o el historial de lecturas
   para corregir.
2. Marque **Confirmar 0** en los lotes que no están: «no contado» y «cero» son distintos.
3. **Finalizar conteo**: justifique cada diferencia. El supervisor **aprueba o rechaza cada ítem**: solo
   los aprobados generan ajustes auditables.

Los movimientos hechos durante el conteo se consideran al ajustar. Detalle en el documento 25.

## 12.13 Generar solicitudes de compra

**Dónde:** Abastecimiento → Mis solicitudes de compra → **Nueva solicitud**. El sistema sugiere productos
bajo su **stock mínimo** (**Sugerir por stock mínimo**), con el proveedor preferente y su tiempo de entrega, explicando el cálculo y descontando lo pendiente de recibir. Indique la
justificación y guarde un borrador o **envíela para aprobación**. El aprobador que corresponda según los
flujos configurados recibe un aviso en la campana y por correo, y aprueba (total o parcialmente),
rechaza con un motivo o pide correcciones desde **Solicitudes por aprobar**. Compras genera las
**órdenes de compra** con lo autorizado desde **Solicitudes aprobadas**: la orden queda **Emitida** sin
otra aprobación (salvo que exceda lo aprobado) → enviada al proveedor → recepción parcial o completa. Al
recibir, elija el motivo **Compra** y la orden: verá los productos esperados y lo pendiente. La solicitud
se **finaliza automáticamente** al recibir todo lo aprobado. El paso a paso está en los documentos 23 y 24.

## 12.14 Consultar estadísticas

**Dónde:** Análisis → Estadísticas. Consumo diario, semanal y mensual; por sección, categoría, usuario
y motivo; rotación, cobertura, clasificación ABC y XYZ, pérdidas, y la **predicción** por producto
(consumo promedio, fecha de agotamiento, fecha y cantidad de pedido sugeridas). El tiempo de reposición
es el tiempo de entrega del **proveedor preferente**; si no está configurado, la columna *Reposición*
dice «No configurado», no se calcula fecha de pedido y el reactivo «Requiere reposición» cuando está bajo
su stock mínimo. Cada indicador muestra
su fórmula. La predicción no genera compras por sí sola. **Exportar datos** descarga lo mostrado.

## 12.15 Exportar informes

**Dónde:** Análisis → Informes. Elija el informe (inventario, valorizado, vencimientos, bajo mínimo,
ingresos, egresos, consumos, pérdidas, transferencias, ajustes, trazabilidad por lote, evaluaciones,
inventario físico, solicitudes, auditoría), aplique filtros, revise la vista previa y exporte a **PDF,
Excel o CSV**. El PDF incluye encabezado institucional, filtros, usuario, fecha y espacio de firmas.

**Enviar listados por correo:** aún no disponible en la aplicación. Exporte el archivo y envíelo con su
correo habitual.

## 12.16 Historial de movimientos

**Dónde:** Operación → Movimientos. Filtre por producto, lote, sección, tipo, usuario o fechas; cada fila
muestra stock anterior y posterior. Exportación CSV. La trazabilidad completa de un lote está en
Lotes y vencimientos → lote.

## 12.17 Alertas y notificaciones

La campana (arriba a la derecha) muestra cuántas hay sin leer. **Operación → Notificaciones** lista:
vencidos y por vencer, stock bajo o agotado, lotes sin liberar o bloqueados con stock, transferencias
pendientes y reactivos abiertos por vencer. Se generan cada hora, sin repetirse, para las personas con
acceso a la sección. **Marcar leída** cuando las haya atendido.

## 12.18 Tareas, tableros y vistas guardadas

- **Operación → Tareas** reúne lo que le asignaron (a mano o por una automatización). **Completar** la
  cierra; **Reabrir** la devuelve a pendientes. Puede crear tareas para usted.
- **Operación → Mis tableros** muestra los tableros que diseñó usted o que compartió el laboratorio
  ([11.7](11_PERSONALIZACION.md#117-tableros)).
- En los listados, **Columnas** elige qué columnas ver y **Vistas** guarda una combinación de filtros con un
  nombre para volver a ella ([11.10](11_PERSONALIZACION.md#1110-vistas-guardadas-y-columnas)).
- Si el laboratorio agregó campos o módulos propios, aparecen en los formularios y en el grupo **Módulos**
  del menú. El botón con la brújula (arriba) repite el recorrido guiado de la pantalla.

## 12.19 Menú lateral (1.9.0)

- Cada grupo del menú (**Operación**, **Almacenamiento de muestras**, **Análisis** …) se **expande o contrae**
  con un clic en su nombre. Los grupos son independientes y el sistema **recuerda** cuáles dejó abiertos, aunque
  cambie de página, recargue o vuelva a abrir la aplicación.
- Al ir a una página, su grupo se abre solo. **Contraer todo** (arriba del menú) cierra todos los grupos.
- El botón ☰ sigue reduciendo el menú a iconos. En ese modo, el icono de cada grupo lo abre o cierra, y cada
  opción muestra su nombre al pasar el cursor. Reducir el menú no cambia qué grupos están abiertos.
- **Acerca de** es la última opción del menú, inmediatamente después de **Ayuda**; con el menú expandido muestra
  debajo la versión instalada.

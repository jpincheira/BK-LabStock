# 25. Inventario físico por escaneo (versión 1.5.0)

## 25.1 Crear un inventario

**Inventarios → Nuevo inventario.** Elija el **alcance**: general (todas las secciones), sección,
categoría, ubicación de almacenamiento, equipo, producto o lote. El sistema congela la lista de lotes y
ubicaciones esperados con su stock al iniciar.

- **Conteo ciego** (recomendado, activado por defecto): quien cuenta no ve el stock teórico ni las
  diferencias hasta finalizar. Solo quien puede aprobar inventarios lo ve durante el conteo.

## 25.2 Contar escaneando

1. Abra el inventario y escanee cada unidad en el campo **Escanear**. Cada lectura suma 1 a la fila del
   **lote** correspondiente.
2. Si el código no indica el lote y hay varios lotes posibles, el sistema **pide elegir la fila**: nunca
   asigna el lote por fecha de vencimiento.
3. Si un código corresponde a varios productos, se pide elegir el producto.
4. **Hallazgos:** un lote o producto que no estaba registrado en la ubicación se informa y puede agregarse
   como ítem no esperado (con lote, vencimiento y cantidad).
5. **Deshacer** quita su última lectura; el **historial de lecturas** permite eliminar una lectura puntual
   (queda registrada).
6. Las lecturas repetidas por reintento de red no se cuentan dos veces.
7. También puede escribir la cantidad directamente en la fila, o **«Confirmar 0»** si el lote no está.

**No contado** y **contado en cero** son estados distintos: «No contado» significa que nadie revisó la
fila; «0» significa que se revisó y no hay unidades.

## 25.3 Estados de cada fila

No contado · Conforme · Faltante · Sobrante · Cero confirmado (contado 0 y teórico 0).

## 25.4 Movimientos durante el conteo

Si se registran consumos o ingresos del mismo lote y ubicación mientras se cuenta, el sistema los
considera: compara lo contado con el **teórico al momento del conteo**, y el ajuste se calcula contra ese
valor (no contra el stock al iniciar). El resumen indica las filas con movimientos simultáneos.

## 25.5 Finalizar y aprobar

1. **Finalizar conteo.** Si quedan filas sin contar, elija: volver a contarlas, **considerarlas en 0** o
   **excluirlas** del inventario. Cada diferencia necesita una **justificación**.
2. **Aprobar por ítem** (permiso `counts.approve`): cada diferencia se **aprueba** (genera el ajuste) o se
   **rechaza** (sin ajuste; exige una observación). Los ajustes quedan como movimientos inmutables con su
   auditoría.
3. **Exportar** a Excel o PDF (con firmas) desde el inventario.

También puede **reabrir** un inventario en revisión o **cancelarlo** mientras está en curso.

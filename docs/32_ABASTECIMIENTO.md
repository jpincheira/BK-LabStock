# 32. Reposición interna y planificación de compras

La reposición mantiene existencias en cada sección. La planificación indica cuándo conviene emitir una orden de compra para todo el laboratorio. Una sección puede necesitar reposición aunque el laboratorio tenga cobertura suficiente.

## 32.1 Puesta en marcha

1. Aplique las migraciones junto con la actualización del servidor, la interfaz y el proceso de tareas. El despliegue con Docker Compose ya incluye Celery Beat en el servicio de trabajo. Compruebe que esté activo y que la zona horaria del servidor corresponda al laboratorio.
2. En **Organización del laboratorio → Unidades de almacenamiento**, edite la **Función de abastecimiento**. Las unidades existentes conservan el valor **Independiente**. La clasificación se aplica también a sus compartimentos. No mueve existencias.
3. Clasifique las bodegas centrales y los refrigeradores, congeladores y bodegas a temperatura ambiente de cada sección. Revise su finalidad, rango de temperatura, secciones autorizadas y responsables. Una central puede servir a varias secciones. Asigne las satélites a las secciones que las usarán.
4. En cuanto exista una central activa, los ingresos por compra se registrarán en ubicaciones centrales. Complete la clasificación antes de ingresar compras. El consumo habitual y su escaneo excluyen la central. Con una regla activa, el producto se consume desde los destinos asignados a la sección.
5. En **Abastecimiento → Reposición interna → Avisos**, confirme horario, canales y personas. Verifique las direcciones de correo y la configuración SMTP antes de activar el circuito con datos reales.
6. En **Reglas de stock → Nueva regla**, elija la sección, el producto, el origen central y el destino exacto. Si elige como origen una unidad completa, la preparación busca en sus compartimentos. Defina el mínimo y el objetivo en la unidad de inventario del catálogo. Guarde la regla. Un destino vacío puede generar su primera solicitud de inmediato.

**Ejemplo.** Biología Molecular fija un mínimo de 3 kits y un objetivo de 6. Quedan 3 y se consume 1. El sistema solicita 4. Si se usa otro antes del despacho, actualiza la misma solicitud a 5. En una regla manual, el usuario elige la cantidad desde **Reglas de stock**.

## 32.2 Trabajo diario

| Momento | Acción | Efecto en el inventario |
| --- | --- | --- |
| Consumo | La sección registra el egreso habitual. | Baja el saldo local y se evalúa la regla. Solo los egresos de uso alimentan la demanda. |
| Preparación | En **Pendientes**, filtre por origen, sección o temperatura. Exporte la lista o abra **Preparar**. | Se reserva stock disponible del primer lote vigente y aprobado que vence antes (FEFO). El saldo físico sigue en central. |
| Despacho | Verifique el lote y pulse **Despachar**. | Se descuenta de la central y queda en tránsito. |
| Recepción | En **Por recibir**, confirme la cantidad efectivamente recibida. | Se incorpora a la satélite, con el lote original y reservado a la sección. |
| Diferencia | Reciba una parte o registre la devolución con motivo al devolver físicamente el material. | La cantidad en tránsito disminuye. Una devolución vuelve al origen. Queda visible lo pendiente. |

Se puede verificar el código interno de lote o un código GS1 con producto y lote en las operaciones de entrega. Si hay varios lotes, prepare primero el disponible con vencimiento más próximo y continúe con el siguiente. Libere una preparación para retirar la reserva antes de despachar.

Abra el número de solicitud para ver cantidades, lotes, usuarios, fechas y motivos. **Historial** conserva los cierres. Para cancelar, resuelva las preparaciones y los despachos e indique el motivo. Cancelar una solicitud automática pasa la regla a manual para evitar su recreación inmediata. Edítela para reanudar la reposición automática.

## 32.3 Avisos

El resumen de bodega viene habilitado de lunes a viernes a las **17:30** en la zona horaria del laboratorio. Puede cambiar los días y la hora. Mientras no haya actividad, no se envían resúmenes vacíos. Los cambios de stock se registran al ocurrir, incluso si desactiva las notificaciones.

- **Pendiente de preparar** se puede incluir en el corte diario o desactivar. Solo se solicita lo que falta preparar y se excluyen las cantidades reservadas, despachadas y recibidas.
- Los otros eventos admiten las opciones desactivado, diario, semanal e inmediato. El resumen semanal se integra al diario el día seleccionado. Los avisos inmediatos se procesan por minuto y pueden llegar fuera del horario de corte.
- De inicio se incluyen también faltantes en central, devoluciones, mínimos manuales y alertas de compra. Los productos ajenos al circuito conservan los avisos anteriores de inventario. Los avisos individuales de preparación, despacho, recepción y stock local agotado quedan desactivados.
- Elija aplicación, correo o ambos por evento. El sistema reúne los avisos en un resumen por destinatario y canal. Una necesidad pendiente puede volver a figurar al día siguiente. Después del corte no se envía un segundo resumen ese día.
- Sin selección explícita se consideran los responsables de la unidad central o de la sección según el evento. Si no hay responsables, se usan los permisos correspondientes. Las alertas de compra requieren el permiso de planificación. Seleccionar usuarios o roles acota el reparto y conserva los controles de acceso.

## 32.4 Planificación de compras

En **Abastecimiento → Planificación de compras → Revisar**, elija la modalidad por producto. Configure el plazo en la ficha del proveedor preferente, o del único proveedor si corresponde.

| Modalidad | Funcionamiento |
| --- | --- |
| Manual | Se conserva el mínimo del catálogo. |
| Sugerencias | Guarde los parámetros, revise los umbrales y pulse **Aceptar sugerencia**. El mínimo aceptado sirve para calcular la cantidad sugerida de compra. La alerta se basa en la cobertura actual. Cambiar la configuración requiere revisar nuevamente la sugerencia. |
| Automático | El sistema recalcula los umbrales con el consumo y el plazo vigentes. Conserva el mínimo manual de respaldo. |

De inicio se examinan los últimos **90 días corridos** y se exigen **30 días de observación y 5 egresos**. Son parámetros por producto. Se divide el consumo registrado en las ubicaciones clasificadas como satélites entre los días desde el primer egreso del período, incluidos los días sin movimiento. Se excluyen traslados, bajas y egresos revertidos. Si falta historial, demanda positiva o plazo, rige el mínimo manual. Al clasificar una ubicación existente, revise si sus egresos históricos representan el uso de la sección.

La proyección suma las existencias centrales y satélites utilizables, más el tránsito interno vigente una sola vez. Excluye las unidades independientes, los lotes vencidos y los que no se han liberado. El modo manual y el respaldo por falta de datos conservan las ubicaciones independientes. La cobertura física es el total dividido por el consumo diario.

El plazo se puede tomar de la ficha del proveedor, del promedio histórico redondeado hacia arriba o del mayor plazo observado. Se mide desde la emisión hasta la última recepción registrada de ese producto por orden. Si no hay observaciones se usa la ficha. Puede añadir días de liberación interna.

**Ejemplo con consumo de 2 kits por día, proveedor de 15 días y anticipación de 5 días**, sin entregas pendientes ni plazo adicional de liberación.

| Existencias | Cobertura | Indicación |
| --- | --- | --- |
| 41 kits | 20,5 días | Normal |
| 40 kits | 20 días | Amarillo. Quedan 5 días para emitir la OC. |
| 30 kits | 15 días | Amarillo. Emitir la OC hoy. |
| 24 kits | 12 días | Rojo. Faltan 6 kits para cubrir el plazo. |

El sistema compara la demanda con el plazo sin redondear los días de cobertura. Presenta los umbrales en unidades enteras redondeadas hacia arriba. El rojo muestra el déficit y el ritmo de consumo compatible con las existencias. Es una estimación para coordinar un adelanto, redistribución o revisión por la jefatura.

Las órdenes emitidas con saldo pendiente y fecha de llegada actual o futura se incorporan en su fecha prevista, sumando la liberación interna. Un pedido tardío no elimina una interrupción anterior. Los borradores y las entregas sin fecha o atrasadas no aumentan la cobertura prevista. Si ya se pidió suficiente cantidad, revise la entrega antes de volver a comprar.

**Solicitar compra** abre el formulario habitual con el producto seleccionado. Se mantienen los permisos y las aprobaciones. Ningún cálculo emite una orden ni modifica el mínimo manual del catálogo.

## 32.5 Permisos

La clasificación de bodegas requiere permiso para modificar las restricciones de almacenamiento. La administración de inventario puede gestionar reglas, preparar, despachar, recibir y consultar la planificación. Los operadores y supervisores pueden recibir en sus secciones. Compras puede consultar la planificación. Para cambiar una política de compra se necesita además administrar productos. La configuración de avisos requiere administrar la configuración. Los roles personalizados se pueden ajustar en la administración de permisos.

Antes de habilitar una nueva sección, compruebe el circuito con un producto de prueba. Verifique que el total de planificación se conserve al despachar y recibir, que el consumo lo reduzca y que el responsable pueda ver los pedidos de la sección.

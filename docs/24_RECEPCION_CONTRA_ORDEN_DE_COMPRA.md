# 24. Órdenes de compra y recepción contra la orden (versión 1.5.0)

Este capítulo describe el circuito completo **solicitud aprobada → orden de compra → recepción → cierre**.
Complementa [21_RECEPCION_POR_ESCANEO.md](21_RECEPCION_POR_ESCANEO.md) (lectura de códigos) y
[23_SOLICITUDES_Y_APROBACION_DE_COMPRAS.md](23_SOLICITUDES_Y_APROBACION_DE_COMPRAS.md) (aprobación).

## 24.1 Estados de la orden de compra

| Estado | Significado |
|---|---|
| **Borrador** | En preparación; puede editarse libremente. |
| **Pendiente de autorización** | Necesita autorización (orden directa o que excede lo aprobado). |
| **Emitida** | Aprobada para comprar; aún no enviada al proveedor. |
| **Enviada al proveedor** | Se envió (por correo desde el sistema o por otro medio y se marcó como enviada). |
| **Recepción parcial** | Se recibió parte de lo pedido. |
| **Recepción completa** | Se recibió todo lo pendiente (o el resto se canceló formalmente). |
| **Cancelada** | Anulada antes de recibir; las solicitudes vuelven a «En gestión de compras». |

## 24.2 Sin segunda aprobación

Una orden generada desde **solicitudes aprobadas** queda **Emitida** de inmediato: la solicitud ya fue
aprobada y no se vuelve a pedir aprobación. Se registra quién la emitió y cuándo, y la trazabilidad
solicitud ↔ orden (cada línea muestra la solicitud de origen).

La orden vuelve a **Pendiente de autorización** si:

- pide **más unidades** que las aprobadas en las solicitudes, o
- el **precio** supera el estimado de la solicitud más la tolerancia configurada.

Los motivos se muestran en la orden. Autoriza quien tenga el permiso **«Autorizar órdenes de compra»**
(`purchasing.authorize_orders`) o «Aprobar compras».

### Órdenes directas (sin solicitud)

En **Administración → Flujos de aprobación de compras → Órdenes directas** se elige:

- **Siempre requieren autorización** (predeterminado, conserva el comportamiento anterior);
- **Solo sobre un importe** (indique el monto); o
- **Nunca** (emisión directa).

## 24.3 Recepción integrada con la orden

En **Ingresos** (recepción por escaneo):

1. Elija el **motivo «Compra»**. Solo con este motivo se habilita el selector de **orden de compra**
   (búsqueda por número, proveedor, fecha o producto; primero las parcialmente recibidas). Si cambia el
   motivo con productos ya registrados, el sistema pide confirmación y quita la orden.
2. Al elegir la orden se completan el proveedor y la tabla de **productos esperados**: pedido, cancelado,
   recibido antes, esta recepción, pendiente y estado (Pendiente, Parcial, Completo, Excede lo solicitado,
   Con discrepancias, No incluido en la orden). La tabla se actualiza con cada lectura.
3. **Escanee** los productos. Escanear no modifica existencias: el stock cambia solo al **confirmar**.
4. Discrepancias detectadas:
   - **Producto que no está en la orden** (o de otra marca o referencia): la fila queda bloqueada. Un
     usuario con **«Autorizar excepciones de recepción»** puede autorizarla con una justificación; ese
     producto se ingresa en un comprobante aparte, sin asociarlo a la orden.
   - **Cantidad superior a la pedida**: se advierte en la fila. Al confirmar se exige la autorización de un
     usuario que pueda aprobar compras y una **justificación del exceso**.
5. **Recepciones parciales:** confirme lo recibido; la orden queda en «Recepción parcial» y la siguiente
   recepción muestra lo recibido antes y lo pendiente. Se admiten varias entregas.

### Compras sin orden

**Configuración → Recepción → Ingresos por compra sin orden**: *permitir*, *solo con permiso*
(`receipts.without_order`, predeterminado) o *no permitir*. Los demás motivos no se ven afectados.

## 24.4 Notificar productos pendientes al proveedor

Botón **«Notificar productos pendientes al proveedor»** (en la orden y en la recepción). Muestra un
borrador editable con destinatarios (contactos del proveedor), asunto, texto y la tabla de pendientes; la
persona lo revisa y lo envía. Opcionalmente adjunta el PDF de la orden. Cada envío queda en el historial
de comunicaciones de la orden y en la auditoría. Si el mismo aviso se envió hace poco, el sistema pide
confirmar antes de repetirlo. Requiere el permiso **«Notificar a proveedores»**.

Los contactos se administran en **Maestros → Proveedores → Contactos** (nombre, cargo, correo, teléfono y
si recibe los avisos por defecto). La plantilla del correo es editable en **Plantillas de notificación**.

## 24.5 Cancelar pendientes y cierre de la solicitud

- **Cancelar pendientes** (en la orden): da de baja formalmente las unidades que no llegarán, con motivo.
- **Finalización automática:** cuando se recibe la última unidad aprobada, considerando todas las órdenes
  (de uno o varios proveedores), la solicitud pasa a **Finalizada** por el sistema y se avisa al solicitante.
- **Cierre administrativo:** si no se recibirá todo, un usuario con **«Cerrar solicitudes»** la cierra con
  justificación. Antes debe cancelar formalmente lo pendiente en las órdenes. Queda registrado qué no se
  recibió.
- **Reapertura:** si se **anula una recepción** de una solicitud finalizada automáticamente, la solicitud
  se reabre con el estado que corresponde.

## 24.6 Permisos nuevos

| Permiso | Para qué | Roles que lo reciben al actualizar |
|---|---|---|
| `purchasing.authorize_orders` | Autorizar órdenes que lo requieren | Quienes ya podían aprobar compras |
| `purchasing.notify_suppliers` | Enviar avisos de pendientes | Quienes gestionaban órdenes |
| `purchasing.close_requests` | Cierre administrativo de solicitudes | Quienes gestionaban solicitudes aprobadas |
| `receipts.authorize_exceptions` | Autorizar productos fuera de la orden | Aprobadores de compras y de series |
| `receipts.without_order` | Ingresar compras sin orden | Quienes ya registraban ingresos |
| `receipts.annul` | Anular recepciones | Quienes registraban ingresos y revertían movimientos |

Nadie pierde acceso al actualizar: los permisos nuevos se derivan de los que cada rol ya tenía.

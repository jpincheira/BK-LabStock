# 10. Correo electrónico

LabStock envía por correo las alertas, un resumen semanal de consumo, los informes (a pedido o
programados), las órdenes de compra a los proveedores y los mensajes de las automatizaciones. Todo envío
queda en el **registro de correos** (Configuración → Correo electrónico), con su resultado y el error si
falló. Si el correo no está configurado, el sistema sigue funcionando: las alertas se entregan en el
centro de notificaciones (campana).

## 10.1 Configurar el servidor SMTP

Configuración → **Correo electrónico** (permiso `settings.manage`). También se ofrece en el asistente de
puesta en marcha.

| Dato | Ejemplos |
|---|---|
| Servidor y puerto | Google Workspace / Gmail `smtp.gmail.com`, 587 · Microsoft 365 `smtp.office365.com`, 587 · servidor institucional |
| Seguridad | **STARTTLS** (puerto 587), **SSL/TLS** (puerto 465) o ninguna (solo en redes internas confiables) |
| Usuario y contraseña | Para Gmail con verificación en dos pasos use una **contraseña de aplicación**. En Microsoft 365 el administrador debe permitir «SMTP AUTH» para el buzón |
| Remitente | p. ej. `inventario@bklab.cl` y el nombre visible «Inventario BK» |

1. Complete los datos y marque **Activar el envío**.
2. Pulse **Guardar** y luego **Enviar prueba** (a su propio correo o a la dirección que indique).
3. Revise el resultado en el registro de correos.

Campos de la versión 1.3.0 (solicitudes de compra): **Dirección pública del sistema** (base de los
enlaces de los correos; los enlaces exigen iniciar sesión), **Destinatarios adicionales de compras** y
**Enviar por correo las notificaciones de solicitudes de compra**. Las plantillas se editan en
Administración → Plantillas de notificación (23.10).

La contraseña se guarda **cifrada** (con una clave derivada de `SECRET_KEY`) y nunca se vuelve a mostrar
ni aparece en los registros. Para cambiarla, escriba la nueva; para quitarla, use «Borrar contraseña».

> Si cambia `SECRET_KEY` en `.env`, la contraseña guardada deja de poder descifrarse: vuelva a escribirla.

## 10.2 Qué se envía y a quién

| Envío | Destinatarios | Cuándo |
|---|---|---|
| Alertas (vencimientos, stock bajo, lotes bloqueados, transferencias, reactivos abiertos, consumo inusual) | Cada usuario que lo elija en **Seguridad de la cuenta → Correo**: al generarse (revisión cada hora) o un resumen diario | Cada hora, a los 5 minutos; el resumen a la hora definida en Configuración |
| Alertas de una sección | Correos de **Catálogo → Secciones → Correos para alertas** (p. ej. un grupo de distribución) | Cada hora |
| Resumen semanal de consumo | Usuarios que lo activen | Lunes |
| Informe a pedido | Quien lo indique en **Informes → Enviar por correo** | Inmediato |
| Informe programado | Destinatarios de la programación (Informes → Programar) | Diario, semanal o mensual a la hora elegida |
| Orden de compra | Correo del proveedor (editable) con el PDF adjunto | Desde la orden, botón **Enviar por correo** |
| Automatizaciones | Roles, usuarios, responsables de sección y correos que defina la regla | Según la regla (ver 11.5) |
| Solicitudes de compra (enviada, aprobada, rechazada, correcciones, orden emitida, recepción, recordatorios…) | Según cada plantilla: aprobadores, solicitante, Compras, responsables de sección, usuarios y roles adicionales, CC/CCO y los **destinatarios adicionales de compras** | Al ocurrir el evento, por la **cola de correo** (envío cada minuto con reintentos). Ver documento 23 |

Un administrador puede fijar las preferencias de alertas de cada usuario en **Usuarios y permisos**.

## 10.3 Problemas frecuentes

| Mensaje | Causa probable |
|---|---|
| «Authentication failed» / 535 | Usuario o contraseña incorrectos; en Gmail falta la contraseña de aplicación |
| «Connection refused» o tiempo agotado | Puerto bloqueado por el firewall; pruebe 587 con STARTTLS |
| «SSL: WRONG_VERSION_NUMBER» | Seguridad no coincide con el puerto (SSL en 587 o STARTTLS en 465) |
| Llega a spam | Pida al área de TI que autorice el servidor en SPF/DKIM del dominio del remitente |

# 10. Correo electrónico

## Estado actual

**El envío de correos aún no está implementado** en LabStock 0.5.0. Las alertas (vencimientos, stock
bajo, lotes bloqueados, transferencias, reactivos abiertos) se entregan hoy en el **centro de
notificaciones** de la aplicación (campana), a cada persona con acceso a la sección.

No configure credenciales de correo en `.env`: ninguna variable SMTP es leída todavía.

## Lo que incluirá (planificado)

Según la especificación (sección 37.14), la configuración SMTP contemplará:

| Dato | Ejemplos |
|---|---|
| Servidor y puerto | Gmail/Google Workspace `smtp.gmail.com:587`; Microsoft 365/Outlook `smtp.office365.com:587`; servidor institucional |
| Cifrado | STARTTLS (587) o TLS implícito (465) |
| Autenticación | Usuario y **contraseña de aplicación** (Gmail con verificación en 2 pasos; Microsoft 365 si la organización lo permite); OAuth cuando corresponda |
| Remitente | p. ej. `inventario@bklab.cl` |
| Destinatarios | Por sección y por tipo de alerta; grupos de distribución |
| Plantillas | Vencimientos, stock mínimo, resúmenes de consumo |

La contraseña SMTP se guardará cifrada y nunca aparecerá en registros. Habrá un botón de envío de
prueba y un registro de errores de envío. Este documento se completará con capturas y pasos exactos
cuando la función esté disponible.

## Mientras tanto

- Revise la campana a diario (o encargue a una persona por sección).
- Exporte informes (vencimientos, bajo mínimo) a PDF o Excel y envíelos con su correo habitual.

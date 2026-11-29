# Historial de cambios

## 1.0.0 — 29-11-2026 (especificación completa)

**Nuevo**
- Correo: SMTP configurable con prueba de envío, alertas por correo según la preferencia de cada usuario,
  resúmenes diarios y semanales, informes programados y envío de órdenes de compra al proveedor.
- Inventario: anticipación de vencimiento por producto, categoría o sección; unidades alternativas;
  plantillas de etiqueta editables; conteos cíclicos programados; devolución de transferencias; alerta de
  consumo inusual.
- Calidad y compras: formularios de evaluación por tipo de reactivo, evaluación de proveedores,
  cotizaciones y comparación de precios, adjuntos, autorización de sobre-recepción y tipos de cambio.
- Datos: importación de usuarios y de lotes sin stock, estacionalidad en la predicción, consumo por equipo
  o metodología, respaldos cifrados y copia externa verificada.
- Personalización sin programar (manual 11): campos personalizados con fórmulas y condiciones, diseño de
  formularios, módulos propios con estados y numeración, automatizaciones, tareas, tableros e informes
  propios, terminología, menú, tema, ajustes por sección, vistas guardadas, permisos individuales,
  historial de configuración y exportación e importación de la configuración.
- Asistente de puesta en marcha para el primer administrador y recorridos guiados.

**Cambios que requieren acción**
- `.env` admite `BACKUP_PASSPHRASE` (cifra los respaldos; guárdela fuera del servidor: sin ella no se
  pueden restaurar) y `BACKUP_OFFSITE_DIR` (carpeta de la copia externa). Sin ellas los respaldos siguen
  como antes, sin cifrar y solo en `backups/`.
- Las instalaciones existentes no ven el asistente de puesta en marcha; los usuarios sí ven el recorrido de
  bienvenida una vez (se puede desactivar en Personalización → Apariencia).
- Ejecute `update.sh` (o `update.ps1`): aplica las migraciones nuevas después de un respaldo verificado.

## 0.5.0 — 29-11-2026 (fase 6: seguridad, despliegue y documentación)

**Nuevo**
- Verificación en dos pasos (TOTP) opcional u obligatoria por configuración, con QR, 10 códigos de
  recuperación de un solo uso y restablecimiento por un administrador.
- HTTPS con autoridad certificadora interna (Caddy) o certificados de la institución; HSTS.
- Scripts `healthcheck`, `update` (con respaldo verificado y reversión) y `export-ca` para Linux, y
  versiones PowerShell de todos los scripts para Windows. Registro común en `logs/scripts.log`.
- Documentación 01–20, guía de inicio rápido, protocolo de validación descargable (Excel), manuales en
  HTML y PDF, y centro de ayuda dentro de la aplicación con buscador y artículos propios del laboratorio.

**Cambios que requieren acción**
- `.env` admite nuevas variables (`LABSTOCK_SITE`, `LABSTOCK_TLS`, `LABSTOCK_DEFAULT_SNI`,
  `LABSTOCK_HTTPS_PORT`). Si no las agrega, todo sigue funcionando por HTTP como antes.
- El servicio `web` publica además el puerto `LABSTOCK_HTTPS_PORT` (8443 por defecto). Si está ocupado,
  cámbielo en `.env` antes de actualizar.

**Sin probar todavía:** los scripts PowerShell en un Windows real.

## 0.4.0 — 28-11-2026 (fase 5)
Informes PDF/Excel/CSV, estadísticas y predicción, importación masiva, respaldos programados y
restauración, tokens de API.

## 0.3.0 — 28-11-2026 (fase 4)
Evaluación y liberación de lotes, solicitudes y órdenes de compra, recepción contra orden.

## 0.2.0 — 28-11-2026 (fase 3)
Transferencias, inventario físico, reactivos abiertos, alertas y notificaciones, etiquetas.

## 0.1.0 — 28-11-2026 (fases 1 y 2)
Núcleo: autenticación, usuarios y permisos, secciones, productos, lotes, ubicaciones, ingresos, consumos,
inventario y auditoría.

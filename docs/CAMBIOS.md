# Historial de cambios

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

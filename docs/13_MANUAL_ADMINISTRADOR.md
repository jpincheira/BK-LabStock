# 13. Manual del administrador

Resumen de las tareas del administrador del sistema y dónde se explica cada una.

## 13.1 Arquitectura en una página

```
Navegadores ──HTTP/HTTPS──▶ web (Caddy) ──/api──▶ backend (Django) ──▶ db (PostgreSQL)
                                │                        │
                                └─ interfaz (archivos)    └─▶ redis ◀── worker (tareas programadas)
```

- Solo `web` publica puertos. La base de datos y Redis quedan en la red interna de Docker.
- Datos persistentes: volúmenes `db_data` (base de datos), `media_data` (adjuntos), `caddy_data`
  (autoridad certificadora interna); carpetas `backups/`, `certs/`, `logs/` y el archivo `.env`.
- Las migraciones de la base de datos se aplican solas al iniciar el backend.

## 13.2 Tareas y referencias

| Tarea | Documento |
|---|---|
| Instalar | [02 Windows](02_INSTALACION_WINDOWS.md), [03 Linux](03_INSTALACION_LINUX.md) |
| Primer inicio y configuración institucional | [04](04_CONFIGURACION_INICIAL.md) |
| Red, firewall, DNS y HTTPS | [05](05_CONFIGURACION_RED.md) |
| Usuarios, roles, 2FA, auditoría de accesos | [06](06_USUARIOS_Y_PERMISOS.md) |
| Catálogos e inventario inicial, importación | [07](07_CONFIGURACION_INVENTARIO.md) |
| Lectores y etiquetas | [08](08_CODIGOS_DE_BARRAS.md), [09](09_IMPRESION_ETIQUETAS.md) |
| Correo y alertas por correo | [10](10_CONFIGURACION_EMAIL.md) |
| Campos, módulos, automatizaciones, tableros, terminología | [11](11_PERSONALIZACION.md) |
| Respaldos y restauración | [14](14_RESPALDOS_Y_RESTAURACION.md) |
| Actualizaciones | [15](15_ACTUALIZACIONES.md) |
| Problemas | [16](16_RESOLUCION_DE_PROBLEMAS.md) |
| Mantenimiento periódico | [17](17_MANTENIMIENTO.md) |
| Validación antes de producción | [18](18_VALIDACION_FUNCIONAL.md) |
| API e integraciones | [19](19_DOCUMENTACION_API.md) |
| Seguridad | [20](20_SEGURIDAD.md) |
| Solicitudes de compra: flujos de aprobación, plantillas de correo, recordatorios | [23](23_SOLICITUDES_Y_APROBACION_DE_COMPRAS.md) |
| Órdenes de compra, recepción contra la orden, aviso a proveedores, cierre de solicitudes | [24](24_RECEPCION_CONTRA_ORDEN_DE_COMPRA.md) |
| Inventario físico por escaneo | [25](25_INVENTARIO_FISICO_POR_ESCANEO.md) |
| Bandeja de Windows (BK-LabStock Manager — Server Tray) | [26](26_APLICACION_DE_BANDEJA.md) |
| Actualizar de 1.4.0 a 1.5.0 | [27](27_ACTUALIZACION_A_1.5.0.md) |

## 13.3 Variables de entorno (`.env`)

El archivo `.env` está en la carpeta del programa. **Es confidencial**: contiene la clave secreta y la
contraseña de la base de datos. Tras modificarlo, aplique con `start.sh`/`start.ps1`.

| Variable | Obligatoria | Confidencial | Descripción | Valor inicial |
|---|---|---|---|---|
| `DJANGO_SECRET_KEY` | Sí | **Sí** | Clave criptográfica (sesiones, firmas). No la cambie después de instalar: cerraría todas las sesiones | Aleatoria (install) |
| `POSTGRES_PASSWORD` | Sí | **Sí** | Contraseña de la base de datos. Se fija al crear la base; cambiarla luego exige cambiarla también dentro de PostgreSQL | Aleatoria (install) |
| `LABSTOCK_ENV` | Sí | No | `production` (seguro) o `development` | `production` |
| `DJANGO_ALLOWED_HOSTS` | Sí | No | Nombres/IP con que se accede, separados por coma | `localhost,127.0.0.1` |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Sí | No | Orígenes completos (esquema, nombre y puerto si no es el estándar) | `http://localhost:8080` |
| `LABSTOCK_PORT` | No | No | Puerto HTTP publicado | `8080` |
| `LABSTOCK_SITE` | No | No | `:80` (HTTP) o `https://nombre[, https://ip]` | `:80` |
| `LABSTOCK_TLS` | No | No | `off`, `internal` o `files` | `off` |
| `LABSTOCK_DEFAULT_SNI` | No | No | IP con la que se accede por HTTPS sin nombre | `localhost` |
| `LABSTOCK_HTTPS_PORT` | No | No | Puerto HTTPS publicado (443 en producción) | `8443` |
| `USE_HTTPS` | No | No | `true` con HTTPS: cookies seguras y HSTS | `false` |
| `TZ` | No | No | Zona horaria del servidor y de la aplicación | `America/Santiago` |
| `POSTGRES_DB`, `POSTGRES_USER` | No | No | Nombre de la base y su usuario | `labstock` |
| `SESSION_IDLE_MINUTES` | No | No | Minutos de inactividad antes de cerrar la sesión | `30` |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES` | No | No | Intentos fallidos antes del bloqueo y su duración | `5`, `15` |
| `PASSWORD_MIN_LENGTH` | No | No | Largo mínimo de contraseñas | `10` |
| `GUNICORN_WORKERS` | No | No | Procesos del backend (≈ 2 × núcleos + 1) | `3` |
| `BACKUP_HOUR` | No | No | Hora local del respaldo diario; `-1` lo desactiva | `2` |
| `BACKUP_PASSPHRASE` | No | **Sí** | Cifra los respaldos (AES-256-GCM). Guárdela también fuera del servidor: sin ella no se restauran | vacía (sin cifrar) |
| `BACKUP_OFFSITE_DIR` | No | No | Carpeta montada (disco externo, recurso de red) donde se copia y verifica cada respaldo | vacía |

Idioma (español de Chile), moneda principal (CLP), monedas secundarias (USD, EUR) y formato de fecha
(DD-MM-AAAA) vienen configurados en la aplicación. El correo se configura desde la aplicación, no en `.env` ([10](10_CONFIGURACION_EMAIL.md)).
Redis y los directorios de almacenamiento se definen en `docker-compose.yml` y no necesitan cambios.

## 13.4 Comandos útiles

Terminal de Linux (o PowerShell en Windows), en la carpeta del programa:

| Para | Comando |
|---|---|
| Estado | `docker compose ps` |
| Registros en vivo | `docker compose logs -f --tail 100 backend web worker` |
| Diagnóstico completo | `./scripts/healthcheck.sh` |
| Reiniciar un servicio | `docker compose restart backend` |
| Consola de la base de datos (solo lectura recomendada) | `docker compose exec db sh -c 'psql -U $POSTGRES_USER $POSTGRES_DB'` |
| Contraseña de un usuario | `docker compose exec backend python manage.py changepassword <usuario>` |
| Análisis previo de la migración del catálogo 1.2.0 (solo lectura, genera un Excel en `backups/`) | `docker compose run --rm backend python manage.py analizar_migracion_catalogo` |
| Ejecutar alertas ahora | `docker compose exec backend python manage.py shell -c "from apps.inventory.tasks import generate_alerts_task; generate_alerts_task()"` |

Registro de los scripts: `logs/scripts.log`.

## 13.5 Buenas prácticas

- Al menos dos superadministradores con verificación en dos pasos.
- Revise la auditoría de accesos semanalmente.
- Copie los respaldos fuera del servidor (regla 3-2-1, [14](14_RESPALDOS_Y_RESTAURACION.md)).
- Pruebe una restauración al menos cada seis meses en una instalación de pruebas.
- Antes de cada actualización, lea `docs/CAMBIOS.md`.

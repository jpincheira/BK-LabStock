# LabStock Manager

Gestión de inventario de reactivos e insumos para laboratorio clínico. La **versión 2.0.2** permite
importar la descripción, las secciones y las ubicaciones de cada reactivo desde CSV o Excel. Incluye
[reposición entre bodegas, resúmenes diarios y planificación de compras](docs/32_ABASTECIMIENTO.md)
y la [edición auditada de costos por examen](docs/31_OPERACIONES_E_INTEGRACIONES.md).
Mantiene el control de envases abiertos y la continuación de selecciones entre racks.
Vea qué está hecho y qué falta en [docs/ESTADO.md](docs/ESTADO.md)
y el diseño en [docs/00_ARQUITECTURA.md](docs/00_ARQUITECTURA.md). **Manuales:** [docs/README.md](docs/README.md)
(también en la aplicación, menú Ayuda). **Versión 1.9.0:** selección gráfica con el mouse de las muestras del CSV
en el rack de origen y menú lateral con grupos plegables ([docs/28, 28.5 ter](docs/28_ALMACENAMIENTO_DE_MUESTRAS.md),
[cambios](docs/CAMBIOS.md)). **Versión 1.8.0:** almacenamiento masivo de muestras desde el CSV de
equipos de extracción ([docs/28, 28.5 bis](docs/28_ALMACENAMIENTO_DE_MUESTRAS.md)). **Versión 1.7.1:** rediseño de «Acerca de» y corrección de la
superposición de ventanas ([cambios](docs/CAMBIOS.md)). **Versión 1.7.0:** organización del laboratorio centralizada y stock
compartido entre secciones ([docs/29](docs/29_ORGANIZACION_DEL_LABORATORIO.md)); para actualizar desde la
1.6.0 sin perder datos, [docs/30](docs/30_ACTUALIZACION_A_1.7.0.md). Windows: [docs/02_INSTALACION_WINDOWS.md](docs/02_INSTALACION_WINDOWS.md).

## Instalador gráfico (recomendado)

Descargue el instalador de su sistema desde *Releases* (`BK-LabStock-Setup-v<versión>-Windows-x64.exe`,
`…-Ubuntu-amd64.deb`, `…-Linux-x86_64.rpm` o `…-Linux-x86_64.sh`), haga doble clic y siga el asistente.
Después administre todo con **BK-LabStock Manager** (iniciar, respaldar, actualizar, reparar, desinstalar).
Manual: [docs/instalador/01_MANUAL_DE_INSTALACION.md](docs/instalador/01_MANUAL_DE_INSTALACION.md).
Compatibilidad comprobada y pruebas: [docs/instalador/03_REGISTRO_DE_PRUEBAS.md](docs/instalador/03_REGISTRO_DE_PRUEBAS.md).
Código del instalador: `installer/`.

## Inicio rápido manual (Linux o WSL2 con Docker)

Los scripts siguen disponibles para quien prefiera la terminal.

Requisitos: Docker Engine con Docker Compose v2. No se necesita instalar Python, Node.js ni PostgreSQL.

Desde la carpeta del proyecto:

```bash
./scripts/install.sh
```

El script crea `.env` con claves aleatorias (si no existe), construye las imágenes, inicia los servicios y
espera a que la aplicación responda. Luego abra `http://localhost:8080` y complete el asistente inicial
para crear la cuenta del administrador. No existen credenciales predeterminadas.

Para acceder desde otros computadores de la red, agregue la IP o el nombre del servidor a
`DJANGO_ALLOWED_HOSTS` y `DJANGO_CSRF_TRUSTED_ORIGINS` en `.env` y ejecute `./scripts/start.sh`.

| Acción | Comando |
|---|---|
| Iniciar | `./scripts/start.sh` |
| Detener (conserva los datos) | `./scripts/stop.sh` |
| Respaldar ahora en `backups/` (además del respaldo automático diario) | `./scripts/backup.sh` |
| Restaurar un respaldo (reemplaza todos los datos; pide confirmación) | `./scripts/restore.sh backups/<archivo>.dump` |
| Cargar datos de demostración (opcional, después del asistente) | `docker compose exec backend python manage.py seed_demo` |
| Diagnóstico | `./scripts/healthcheck.sh` |
| Actualizar (respalda, reconstruye y verifica) | `./scripts/update.sh` |
| HTTPS: exportar el certificado raíz para los clientes | `./scripts/export-ca.sh` |
| Ver registros | `docker compose logs -f backend web` |

Los datos viven en los volúmenes Docker `db_data` y `media_data`. Eliminar contenedores no los borra;
`docker compose down -v` sí los borra de forma irreversible.

## Desarrollo

```bash
# Backend (requiere PostgreSQL local; credenciales de desarrollo en backend/config/settings.py)
cd backend && python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python manage.py migrate && .venv/bin/python manage.py runserver

# Frontend (otra terminal)
cd frontend && npm ci && npm run dev      # http://127.0.0.1:5173
```

Pruebas:

```bash
cd backend && .venv/bin/python -m pytest      # Incluye pruebas de concurrencia
./e2e/run.sh                                  # recorrido en navegador con base de datos temporal
backend/.venv/bin/python scripts/build-docs.py  # regenera HTML, PDF, índice de ayuda y protocolo de validación
```

## Estructura

```
backend/    API Django (apps/core, accounts, catalog, inventory, samples, organization…) y pruebas
frontend/   Interfaz React + TypeScript + Tailwind, pruebas (npm test), Dockerfile y Caddyfile
e2e/        Prueba de extremo a extremo y capturas reales de la aplicación
scripts/    Instalación, inicio, detención, respaldo, restauración, actualización y diagnóstico (.sh y .ps1)
docs/       Manuales 00–31, arquitectura, estado, cambios y protocolo de validación
```

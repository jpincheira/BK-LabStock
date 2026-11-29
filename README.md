# LabStock Manager

Gestión de inventario de reactivos e insumos para laboratorio clínico. Versión 0.4.0: fases 1 a 4 y la fase 5 salvo el motor de personalización
de la especificación. Vea qué está hecho y qué falta en [docs/ESTADO.md](docs/ESTADO.md)
y el diseño en [docs/00_ARQUITECTURA.md](docs/00_ARQUITECTURA.md).

## Inicio rápido (Linux o WSL2 con Docker)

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
cd backend && .venv/bin/python -m pytest      # 65 pruebas, incluye concurrencia
./e2e/run.sh                                  # recorrido en navegador con base de datos temporal
```

## Estructura

```
backend/    API Django (apps/core, accounts, catalog, inventory) y pruebas
frontend/   Interfaz React + TypeScript + Tailwind, Dockerfile y Caddyfile
e2e/        Prueba de extremo a extremo y capturas reales de la aplicación
scripts/    Instalación, inicio, detención y respaldo
docs/       Arquitectura y registro de estado
```

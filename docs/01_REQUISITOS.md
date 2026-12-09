# 01. Requisitos

LabStock Manager se ejecuta dentro de **Docker**. No necesita instalar Python, Node.js ni PostgreSQL en el
computador: todo viene dentro de los contenedores.

## Hardware

| Recurso | Pruebas (1 a 3 usuarios) | Producción (hasta ~30 usuarios simultáneos) |
|---|---|---|
| Procesador | 2 núcleos, 64 bits (x86-64) | 4 núcleos o más |
| Memoria RAM | 4 GB libres para Docker (8 GB en el equipo) | 8 GB libres para Docker (16 GB en el equipo) |
| Disco | 10 GB libres | 50 GB libres en disco SSD, más espacio para respaldos |
| Red | No necesaria (acceso local) | Red cableada, IP fija o reserva DHCP |

Las imágenes de Docker ocupan unos 1,5 GB. La base de datos crece lentamente (unos pocos MB por año en
un laboratorio típico); los respaldos diarios se conservan según la retención configurada.

## Sistema operativo

| Entorno | Estado |
|---|---|
| Ubuntu Server 22.04 o 24.04 con Docker Engine | **Recomendado para producción.** Verificado. |
| Otras distribuciones Linux con Docker Engine 24+ y Compose v2 | Compatible. |
| Windows 11 Pro con Docker Desktop y WSL2 (Ubuntu) | Compatible. Los scripts `.ps1` no se han probado aún en Windows; vea la nota al final. |
| Windows 10/11 Home | Funciona con Docker Desktop y WSL2, pero no se recomienda como servidor permanente. |

## Software

| Componente | Versión | Obligatorio |
|---|---|---|
| Docker Engine (Linux) o Docker Desktop (Windows) | 24 o superior | Sí |
| Docker Compose | v2 (comando `docker compose`, incluido en Docker Desktop) | Sí |
| WSL2 con Ubuntu (solo Windows) | La que instala `wsl --install` | Sí en Windows |
| Git | Cualquiera reciente | Recomendado (facilita actualizar) |
| curl (Linux) | Cualquiera | Sí, para `install.sh` |
| Visual Studio Code | Cualquiera | Opcional (editar `.env` con comodidad) |
| Navegador en los clientes | Chrome, Edge o Firefox actualizados | Sí |

Componentes internos (dentro de los contenedores, no se instalan aparte): PostgreSQL 17, Redis 7,
Python 3.13 con Django 5.2, Caddy 2 (proxy inverso y HTTPS) y la interfaz React.

## Puertos

| Puerto (en el servidor) | Uso | Quién debe alcanzarlo |
|---|---|---|
| 8080 (`LABSTOCK_PORT`) | Acceso web por HTTP | Computadores del laboratorio |
| 8443 (`LABSTOCK_HTTPS_PORT`, use 443 en producción) | Acceso web por HTTPS | Computadores del laboratorio |

PostgreSQL (5432) y Redis (6379) **no se publican**: solo los ven los contenedores. No abra esos puertos.

## Permisos

- Linux: un usuario con `sudo`, o miembro del grupo `docker`.
- Windows: cuenta de administrador para instalar Docker Desktop y WSL2; luego basta un usuario normal
  que pertenezca al grupo `docker-users`.

## Pruebas frente a producción

- **Pruebas:** se puede usar un portátil con Docker Desktop, acceso por `http://localhost:8080` y datos de
  demostración.
- **Producción:** use un equipo dedicado que permanezca encendido, con UPS, IP fija, HTTPS, respaldos
  diarios copiados fuera del servidor (vea [14](14_RESPALDOS_Y_RESTAURACION.md)) y ejecute antes el
  protocolo de [18_VALIDACION_FUNCIONAL.md](18_VALIDACION_FUNCIONAL.md).

> **Nota sobre Windows.** Los scripts para Windows (`scripts\*.ps1`) se escribieron siguiendo los mismos
> pasos que los de Linux, que sí están verificados, pero aún no se han ejecutado en un Windows real.
> Si alguno falla, use los comandos de Docker equivalentes indicados en [02](02_INSTALACION_WINDOWS.md)
> y reporte el mensaje de error.

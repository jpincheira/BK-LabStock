# Instalador multiplataforma y BK-LabStock Manager — diagnóstico, diseño y plan

Documento previo a la implementación (sección 34 de la especificación). Rama: `feature/instalador`,
creada desde `feature/solicitudes-aprobacion` (PR #3, versión 1.3.0), porque los tres PR del repositorio
siguen abiertos y encadenados (`desarrollo` → `feature/marcas-proveedores` → `feature/solicitudes-aprobacion`).
Así el instalador cubre las migraciones y servicios más recientes (cola de correo, recordatorios de compras).

## 1. Diagnóstico de la arquitectura actual

| Elemento | Situación actual |
|---|---|
| Backend | Python 3.13, Django 5.2 + Django REST Framework, Gunicorn. 8 aplicaciones (`core`, `accounts`, `catalog`, `inventory`, `purchasing`, `reports`, `custom`, `receiving`). Versión declarada en `backend/config/settings.py` (`APP_VERSION`). |
| Frontend | React + Vite + TypeScript + Tailwind, compilado a estáticos y servido por **Caddy 2**, que también es el proxy inverso (`/api/*` → backend). |
| Base de datos | PostgreSQL 17 (imagen `postgres:17-alpine`), volumen `db_data`. ~45 migraciones; se aplican solas al iniciar el backend (`manage.py migrate` en el `CMD`). Incluye migraciones de datos (catálogo 1.1→1.2, compras 1.3). |
| Cola / tareas | Redis 7 + Celery (worker con `--beat`). Tareas: alertas (cada hora), correo horario, automatizaciones, **cola de correo (cada minuto)**, **recordatorios de compras (cada 15 min)**, respaldo diario (`BACKUP_HOUR`). |
| Correo | SMTP configurado desde la aplicación (Configuración → Correo); cola con reintentos en base de datos. No requiere nada del instalador. |
| Contenedores | `docker-compose.yml`: `db`, `redis`, `backend`, `worker`, `web`. Solo `web` publica puertos (`LABSTOCK_PORT`=8080, `LABSTOCK_HTTPS_PORT`=8443). Las imágenes de backend y frontend **se construyen localmente** (`build:`). |
| Persistencia | Volúmenes `db_data`, `media_data` (adjuntos), `caddy_data`/`caddy_config` (autoridad HTTPS interna); carpetas del anfitrión `./backups`, `./certs`, `./logs`. |
| Configuración | `.env` (plantilla `.env.example`): `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, hosts permitidos, orígenes CSRF, HTTPS (`LABSTOCK_SITE`, `LABSTOCK_TLS` off/internal/files), respaldo (`BACKUP_HOUR`, `BACKUP_PASSPHRASE` AES-256-GCM, `BACKUP_OFFSITE_DIR`). |
| Alta del administrador | No hay credenciales predeterminadas: el primer usuario se crea en el asistente web (`POST /api/setup/`), que también fija `lab_name`, roles y catálogos base. |
| Respaldos | `manage.py backup`: `pg_dump -Fc` verificado con `pg_restore --list`, SHA-256, adjuntos en `.tar.gz`, cifrado opcional, retención y copia externa. Restauración solo por script (`restore.sh/.ps1`). |
| Scripts existentes | `scripts/install`, `start`, `stop`, `update` (git pull + respaldo + rollback de código), `backup`, `restore`, `healthcheck`, `export-ca`, en Bash y PowerShell. Funcionan, pero exigen terminal, git y edición manual de `.env`. |
| Procedimiento actual | Manual 02/03: activar WSL2, instalar Docker Desktop a mano, clonar con git, ejecutar `install.ps1`, crear el administrador en el navegador. |

Conclusión: la arquitectura ya es Docker Compose y está bien aislada (BD y Redis sin puertos publicados).
**No se cambia la arquitectura**: el instalador orquesta el mismo `docker-compose.yml`, con cambios mínimos
y compatibles hacia atrás (rutas parametrizables por variables con los mismos valores por defecto).

## 2. Tecnologías seleccionadas

| Necesidad | Elección | Motivo |
|---|---|---|
| Motor de ejecución | Docker Compose existente | Ya probado; no se instalan Python, PostgreSQL, Redis, Node ni Caddy en el anfitrión. |
| Motor de instalación compartido | Python 3.13 (paquete `installer/bklab_installer/engine`), sin Qt | Mismo lenguaje del backend; se prueba sin interfaz con `pytest` y por línea de comandos. |
| Interfaz (asistente + Manager) | PySide6 (Qt 6, LGPL, enlace dinámico) | Multiplataforma, modo claro/oscuro, sin entorno de ejecución que instalar. |
| Ejecutable independiente | PyInstaller (modo carpeta) | Incluye Python y Qt; el usuario no instala nada aparte. |
| Windows | **Inno Setup 6** → `BK-LabStock-Setup.exe` | Gratuito, script legible, elevación, accesos directos y desinstalador registrados en «Aplicaciones». WiX/NSIS no aportan más aquí. |
| Linux | `.deb` (dpkg-deb), `.rpm` (rpmbuild) y `.sh` autoextraíble | Nativos de cada distribución; el `.sh` sirve donde no hay paquete. |
| Privilegios en Linux | `pkexec` + política polkit propia (`auth_admin_keep`) | La interfaz corre como usuario; solo el motor se eleva, por operación. |
| Windows específico | PowerShell invocado por el motor (WSL, virtualización, firewall, tareas, firma Authenticode) | Herramientas del sistema, sin dependencias extra. |
| macOS | `pkgbuild`/`productbuild` (script preparado) | **No se publica** hasta comprobarlo en un Mac real. |
| CI/CD | GitHub Actions + GitHub Releases | Pruebas, compilación, SHA-256, firma opcional y publicación por etiqueta `vX.Y.Z`. |

No se usan NSIS, WiX, Electron ni Node en el anfitrión.

## 3. Dependencias necesarias en el equipo

| Sistema | Requiere | Cómo lo resuelve el instalador |
|---|---|---|
| Ubuntu 24.04 / Debian 12 | Docker Engine + plugin Compose v2 | Repositorio oficial `download.docker.com` con llave GPG verificada (si ya existe un Docker compatible, se reutiliza). Paquetes `docker.io` de la distribución se aceptan si traen Compose v2. |
| Fedora/RHEL compatibles | Docker Engine (repositorio oficial) | Igual, con `dnf`. Sin pruebas reales todavía. |
| Windows 11 Pro (x64) | WSL2 + Docker Desktop | `wsl --install --no-distribution`; Docker Desktop descargado de docker.com, verificado por **firma Authenticode de Docker Inc.**, instalado con `--quiet --accept-license --backend=wsl-2` **solo tras aceptar su licencia en el asistente**. Reinicio con continuación automática. |
| macOS | Docker Desktop | Solo detección; instalación guiada no publicada. |

Riesgo de licencia: Docker Desktop es gratuito solo para organizaciones de menos de 250 empleados **y**
menos de 10 millones de dólares de ingresos anuales; sobre eso exige suscripción pagada. El asistente lo
informa antes de instalarlo. Ver decisión pendiente en §7.

## 4. Diseño del instalador

### 4.1 Distribución

```
BK-LabStock-Setup-vX.Y.Z-Windows-x64.exe      Inno Setup: copia Manager + programa, accesos, desinstalador; abre el asistente
BK-LabStock-Setup-vX.Y.Z-Ubuntu-amd64.deb     /opt/bk-labstock/{manager,payload}; menú de aplicaciones; abre el asistente
BK-LabStock-Setup-vX.Y.Z-Linux-x86_64.rpm
BK-LabStock-Setup-vX.Y.Z-Linux-x86_64.sh      autoextraíble (verifica su propia huella) y abre el asistente
BK-LabStock-Offline-vX.Y.Z-amd64.tar          imágenes Docker (docker save) para la modalidad sin conexión
SHA256SUMS.txt
```

*En línea*: el paquete trae el código del programa y construye las imágenes en el equipo (descarga
imágenes base oficiales y dependencias). *Sin conexión*: además se coloca junto al instalador el archivo
`BK-LabStock-Offline-…tar` con las imágenes ya construidas (incluidas PostgreSQL, Redis y Caddy, todas
redistribuibles); el instalador lo detecta, verifica su SHA-256 y hace `docker load`. Docker Desktop y WSL
**no son redistribuibles** dentro del paquete: deben existir o descargarse.

### 4.2 Organización en disco (separación programa / datos)

```
<instalación>                         Windows C:\BKLab\BK-LabStock   Linux /opt/bk-labstock
  manager\                            BK-LabStock Manager (ejecutable)
  payload\                            código del programa de esta versión (docker-compose.yml, backend, frontend, scripts, docs)
<datos>                               Windows C:\BKLab\BK-LabStock-Datos   Linux /var/opt/bk-labstock
  instances\<id>\
     app\<versión>\                   copia del programa activa (se conserva la anterior para revertir)
     config\.env  instance.json       secretos (permisos restringidos) y metadatos
     backups\  certs\  logs\  tmp\
  safety-backups\<id>\                respaldos previos a operaciones destructivas (fuera de la instancia)
  registry.json                       registro de instancias
Volúmenes Docker: bklabstock-<id>_db_data, _media_data, _caddy_data, _caddy_config
```

Cada instancia es un proyecto Compose propio (`-p bklabstock-<id>`): contenedores, red y volúmenes
llevan su prefijo, con puertos y `.env` independientes. Todas las operaciones usan ese nombre de proyecto;
**nunca** `docker system prune` ni comandos globales.

Cambio mínimo en `docker-compose.yml`: `env_file`, `./backups` y `./certs` pasan a
`${LABSTOCK_ENV_FILE:-.env}`, `${LABSTOCK_BACKUP_DIR:-./backups}`, `${LABSTOCK_CERTS_DIR:-./certs}`, y se
añade `image:` con etiqueta por versión. Los scripts actuales siguen funcionando igual.

### 4.3 Flujo de instalación (tareas reales que alimentan la barra de progreso)

1. Diagnóstico del sistema (SO, versión, arquitectura, RAM, disco, CPU, administrador, virtualización,
   Internet, interfaces/IP, puertos, Docker/Compose/WSL, instalaciones previas) con estado
   *Disponible / Requiere instalación / actualización / configuración / reinicio / No compatible*.
2. Instalación de dependencias faltantes (con autorización explícita; reinicio con continuación).
3. Carpetas y permisos → `.env` con claves aleatorias (`secrets`) → copia del programa.
4. Imágenes (carga sin conexión o construcción) → `docker compose up -d`.
5. Espera de salud del backend → migraciones verificadas (`migrate --check`).
6. Creación del administrador y configuración del laboratorio con un comando de gestión nuevo
   (`manage.py labstock_setup`, la contraseña viaja por la entrada estándar, nunca en argumentos).
7. Red: hosts permitidos, orígenes CSRF, HTTPS (Caddy interno o certificados propios), firewall solo con
   autorización y solo para el puerto web.
8. Inicio automático (systemd / Programador de tareas) si se eligió.
9. Verificación: backend, frontend, BD, servicios, migraciones, administrador, interfaz web, API,
   escritura, persistencia, acceso local y por red. **Solo si todo pasa se informa éxito.**

Un diario (`install-state.json`) registra cada paso completado: si el proceso se interrumpe o el equipo
se reinicia, el asistente ofrece continuar desde el último paso; las tareas son idempotentes
(no duplica contenedores, usuarios ni configuraciones).

### 4.4 Tipos de instalación

Rápida (valores recomendados), Personalizada (carpetas, puertos, nombre, red, HTTPS, inicio automático),
Servidor (acceso en red local + firewall + inicio automático), Local (solo `127.0.0.1`), Demostración
(instancia `demo` separada, puertos propios, datos ficticios con `seed_demo`).

## 5. Diseño de BK-LabStock Manager

Aplicación PySide6 independiente que usa el motor directamente (no depende del backend: habla con Docker
y con los contenedores). Pantallas: **Inicio** (estado, direcciones, abrir), **Diagnóstico**, **Respaldos**,
**Actualizaciones**, **Mantenimiento** (reparar, reseteos, desinstalar), **Configuración** (puertos, red,
HTTPS, inicio automático, respaldos automáticos, política de reseteo), **Registros**; selector de instancia.
El mismo ejecutable es el asistente de instalación: si detecta una instalación existente, abre el menú de
mantenimiento en vez de reinstalar.

Operaciones destructivas: permisos de administrador del sistema + contraseña de un superadministrador de
BK-LabStock (verificada con `manage.py labstock_admin_check` en el contenedor) + respaldo previo verificado
guardado fuera de lo que se elimina + confirmación escrita (`RESETEAR BK-LABSTOCK`, y una segunda frase para
borrar todos los datos) + registro en `logs/operaciones.log`. Si el respaldo falla, no continúa.

Reseteos: un comando nuevo `manage.py labstock_reset` con niveles 1–4 y modo `--plan` (cuenta registros y
analiza dependencias con el `Collector` de Django: se rechaza toda eliminación que obligue a borrar en cascada
o deje referencias protegidas de datos que se conservan). Nivel 1 lo hace el Manager sobre `.env`/Caddy.

## 6. Plan de implementación

1. Motor: detección, instancias/rutas, `.env`, Compose, progreso, errores con código, diario de reanudación.
2. Backend: `labstock_setup`, `labstock_admin_check`, `labstock_reset` + pruebas `pytest`.
3. Operaciones: instalar, iniciar/detener/reiniciar, respaldo (paquete `.bklsbackup` portable:
   `pg_dump -Fc` + adjuntos + manifiesto + SHA-256, cifrado opcional), restaurar, actualizar
   (GitHub Releases, SHA-256, respaldo, reversión de código e imágenes y restauración de BD), reparar,
   reseteos, desinstalar (3 modos), inicio automático, firewall, respaldos programados, diagnóstico exportable sin secretos.
4. Interfaz PySide6: asistente de 14 etapas y Manager.
5. Empaquetado: PyInstaller, `.deb`, `.rpm`, `.sh`, Inno Setup, archivo sin conexión, `SHA256SUMS`.
6. Pruebas reales en Ubuntu 24.04 (este entorno tiene Docker) y registro de pruebas.
7. Manual de instalación con capturas reales, manual técnico, GitHub Actions, informe de cambios.

## 7. Riesgos y limitaciones

- **Windows y macOS no se pueden probar desde este entorno** (Linux sin virtualización anidada).
  El código Windows se escribe y compila en GitHub Actions (`windows-latest`), pero la instalación real
  en Windows 11 queda **pendiente** en el registro de pruebas hasta ejecutarla en un equipo o VM.
  No se declara compatibilidad con Windows ni macOS hasta entonces.
- **Docker Desktop** (Windows/macOS): licencia comercial sobre ciertos tamaños de organización; solo funciona
  **después de iniciar sesión** en Windows (el inicio automático real antes del inicio de sesión no es posible
  con Docker Desktop; se informa en el asistente). Alternativa evaluable: Docker Engine dentro de una
  distribución WSL2 propia (sin licencia, puede arrancar antes del inicio de sesión, pero el acceso por red
  requiere reenvío de puertos y es más frágil).
- Pruebas de reinicio real del equipo, acceso desde otro computador y firewall solo se simulan
  parcialmente aquí (contenedor sin systemd); quedan marcadas como pendientes o parciales.
- ARM64 en Windows: las imágenes oficiales usadas tienen variante arm64, pero el ejecutable del Manager para
  ARM64 no se publica hasta probarlo.
- Sin certificado de firma de código, Windows SmartScreen advertirá al ejecutar el instalador.
- Grupo `docker` en Linux equivale a privilegios de administrador: por eso el Manager no agrega al usuario a
  ese grupo y usa `pkexec` por operación.

## 8. Estrategia de respaldo y recuperación

- Formato portable `.bklsbackup` (tar): `database.dump` (`pg_dump -Fc`, independiente del SO), `media.tar.gz`,
  `manifest.json` (versión, instancia, fecha, huellas SHA-256, migraciones aplicadas). Sin `.env` ni secretos.
  Cifrado opcional AES-256-GCM con el mismo formato que ya usa el backend (`LSBK1`). Permisos 600.
  Sirve para migrar entre Windows y Linux. Nunca se copian archivos internos de PostgreSQL en ejecución.
- Verificación: SHA-256 de cada parte + `pg_restore --list` + presencia de datos de tablas.
- Respaldos programados por el Manager (systemd timer / Programador de tareas) además del respaldo diario
  existente del worker; retención configurable.
- Antes de actualizar, reparar con cambios, restaurar, resetear o desinstalar: respaldo obligatorio
  verificado en `safety-backups/` (fuera de la instancia y de sus volúmenes).
- Actualización fallida: se vuelve a la carpeta del programa y a las imágenes de la versión anterior
  (conservadas) y, si la nueva versión alcanzó a migrar la BD, se restaura el respaldo previo; luego se
  verifica la salud. El diario de operaciones permite completar la reversión tras una interrupción.

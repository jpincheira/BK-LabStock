# Manual técnico del instalador y de BK-LabStock Manager

Dirigido a quien mantiene, construye o audita el instalador. El diseño y las decisiones están en
[00_DISENO_Y_PLAN.md](00_DISENO_Y_PLAN.md); las pruebas, en [03_REGISTRO_DE_PRUEBAS.md](03_REGISTRO_DE_PRUEBAS.md).

## Arquitectura

```
┌──────────────────────── BK-LabStock Manager (PySide6, ejecutable nativo) ──────────────────────────┐
│  Asistente (14 etapas)            Manager (Inicio, Diagnóstico, Respaldos, Actualizaciones, ...)   │
│             │  QProcess + eventos JSON línea a línea (stdout)                                      │
└─────────────┼──────────────────────────────────────────────────────────────────────────────────────┘
              ▼   (Linux: pkexec + política polkit · Windows: el Manager ya corre como administrador)
┌──────────── bk-labstock-engine (mismo código Python, ejecutable de consola) ───────────────────────┐
│ system · deps · install · verify · lifecycle · backup · update · repair · reset · uninstall ·      │
│ network · autostart · shortcuts · diagnostics · images · instance (Registry, Compose, EnvFile)    │
└─────────────┬──────────────────────────────────────────────────────────────────────────────────────┘
              ▼  docker compose -p bklabstock-<id> --project-directory <programa> -f docker-compose.yml
┌──── Instancia (misma arquitectura de siempre: db · redis · backend · worker · web/Caddy) ──────────┐
│  Volúmenes bklabstock-<id>_*  ·  config/.env (600)  ·  backups/  ·  logs/  ·  certs/                │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **No se cambió la arquitectura de la aplicación.** El `docker-compose.yml` solo ganó variables con valores
  por defecto idénticos al comportamiento anterior (`LABSTOCK_BACKEND_IMAGE`, `LABSTOCK_WEB_IMAGE`,
  `LABSTOCK_ENV_FILE`, `LABSTOCK_BACKUP_DIR`, `LABSTOCK_CERTS_DIR`), de modo que `docker compose up -d` en
  el repositorio sigue funcionando igual que antes.
- **El Manager no depende del backend:** habla con Docker y con los archivos de la instancia. Solo usa
  comandos `manage.py` (dentro del contenedor) para la configuración inicial, la verificación de
  credenciales y los reseteos.
- **Comandos de backend nuevos** (`backend/apps/core/management/commands/`): `labstock_setup` (configuración
  inicial idempotente, JSON por stdin), `labstock_admin_check` (verifica usuario+contraseña de un
  administrador; queda en la auditoría) y `labstock_reset` (niveles 2 y 3, `--list-groups`, plan sin
  `--apply`). La lógica está en `apps/core/maintenance.py` con pruebas en `tests/test_maintenance.py`.

## Rutas

| | Windows | Linux | macOS (no publicado) |
|---|---|---|---|
| Manager + paquete del programa | `C:\BKLab\BK-LabStock\{manager,payload}` | `/opt/bk-labstock/{manager,payload}` | `/Library/Application Support/BK-LabStock/{manager,payload}` |
| Copia del programa en uso, por versión | `<datos>\instances\<id>\app\<versión>` | `<datos>/instances/<id>/app/<versión>` | ídem |
| Datos | `C:\BKLab\BK-LabStock-Datos` | `/var/opt/bk-labstock` | `/Library/Application Support/BK-LabStock/Datos` |
| Registro de instancias | `%ProgramData%\BKLab\BK-LabStock\registry.json` | `/etc/bk-labstock/registry.json` | `/Library/Application Support/BK-LabStock/registro/registry.json` |

Cada instancia ejecuta su propia copia del programa (así una actualización puede revertirse y dos
instancias pueden tener versiones distintas). Dentro de `<datos>/instances/<id>/`: `app/<versión>/`, `config/.env` (permisos 600 / ACL solo administradores),
`instance.json`, `backups/`, `logs/` (`instalacion.log`, `operaciones.log`, `operation.json` para reanudar),
`certs/`, `tmp/`. Respaldos de seguridad previos a operaciones destructivas: `<datos>/safety-backups/<id>/`.

## Línea de comandos del motor

Todo lo que hace la interfaz se puede hacer con `bk-labstock-engine` (útil para soporte y automatización).
`--json` emite eventos JSON línea a línea; `--stdin` lee parámetros JSON (contraseñas, confirmaciones).
Código de salida 0 = éxito, 1 = error, 2 = se requiere reiniciar.

```
detect | list | status | install [--resume] | start [--wait-docker] | stop | restart | verify
backup [--dest D] [--scheduled] | verify-backup --file F | restore --file F | backups | schedule-backups
update-check | update [--from-payload DIR | --latest | --scheduled] | schedule-updates
repair | reset-groups | reset-plan | reset --level 1..4 | set-policy
uninstall --mode keep_data|full|with_backup [--delete-data] [--backup-dir D] | reinstall
diagnose [--export F] | logs | autostart on|off|status | configure | ca | firewall open|close
```

Todas aceptan `--instance <id>` (por defecto `produccion`).

## Proceso de instalación (13 pasos)

`prepare` → `deps` (Docker / WSL2 / Docker Desktop) → `files` (copia del payload) → `config` (.env con
claves aleatorias; si existe, conserva las claves) → `network` (override de puertos/local) → `images`
(existentes → paquete sin conexión verificado → construcción) → `up` → `backend` (espera salud; falla
rápido tras 3 reinicios) → `setup` (configuración del laboratorio y administrador) → `autostart` →
`backups` → `shortcuts` → `verify`. El estado se guarda en `operation.json`; `install --resume` continúa
desde el último paso completado. Volver a ejecutar un paso es seguro (idempotente).

Si existen volúmenes de una instalación anterior sin su configuración (datos huérfanos), el motor se
detiene con BKL-131 y solo los descarta si se envía `discard_orphan_data: "DESCARTAR <id>"`.

## Formato de respaldo `.bklsbackup`

Archivo tar con `manifest.json` (versión, fecha, instancia, sumas SHA-256), `database.dump`
(`pg_dump -Fc` ejecutado dentro del contenedor de la base de datos) y `media.tar.gz`, más un archivo
`.sha256` al lado. Cifrado opcional AES-256-GCM con el formato `LSBK1` (el mismo que usa el backend),
clave derivada de la frase con scrypt. La restauración usa `pg_restore` sobre una base recreada y siempre
crea antes un respaldo de seguridad.

## Actualizaciones y publicación

- `update-check` consulta `api.github.com/repos/jpincheira/bk-labstock/releases/latest`.
- Una versión publicable debe contener `BK-LabStock-Payload-v<versión>.tar.gz` y `SHA256SUMS.txt`
  (opcionalmente `SHA256SUMS.txt.sig`).
- **Firma Ed25519 de SHA256SUMS.txt (recomendada).** Genere una vez el par de llaves:

  ```bash
  openssl genpkey -algorithm ed25519 -out release_signing_key.pem
  openssl pkey -in release_signing_key.pem -pubout -out installer/bklab_installer/release_pubkey.pem
  ```

  Guarde la llave privada como secreto `RELEASE_SIGNING_KEY` del repositorio (nunca en el código) y
  confirme `release_pubkey.pem` en el repositorio. Desde ese momento, los Manager construidos **exigen**
  la firma para actualizar en línea.
- **Firma de código (Windows).** Si existen los secretos `WINDOWS_CERT_PFX` (base64) y
  `WINDOWS_CERT_PASSWORD`, el flujo firma los ejecutables y el instalador con `signtool`. Sin ellos se
  publica sin firmar y el manual lo advierte.

## Construcción

```bash
cd installer
python -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt
python tools/build_payload.py --out dist/payload --tar dist/BK-LabStock-Payload-v1.4.0.tar.gz
pyinstaller --noconfirm --distpath dist --workpath build packaging/bk-labstock-manager.spec   # → dist/manager
packaging/linux/build-deb.sh dist/manager dist/payload 1.4.0 dist/BK-LabStock-Setup-v1.4.0-Ubuntu-amd64.deb
packaging/linux/build-rpm.sh dist/manager dist/payload 1.4.0 dist/BK-LabStock-Setup-v1.4.0-Linux-x86_64.rpm
packaging/linux/build-sh.sh  dist/manager dist/payload 1.4.0 dist/BK-LabStock-Setup-v1.4.0-Linux-x86_64.sh
# Windows (en Windows, con Inno Setup 6):
iscc /DAppVersion=1.4.0 /DSourceDir=..\..\dist /DOutputName=BK-LabStock-Setup-v1.4.0-Windows-x64 packaging\windows\setup.iss
```

Paquete sin conexión: construya las imágenes y guárdelas con
`docker save bk-labstock-backend:<v> bk-labstock-web:<v> postgres:17-alpine redis:7-alpine` junto a un
`manifest.json`; el flujo de GitHub Actions lo hace (`BK-LabStock-Offline-v<v>-x86_64.tar` + `.sha256`).

## GitHub Actions (`.github/workflows/instalador.yml`)

1. **pruebas:** pruebas del backend (incluye mantenimiento) y del instalador.
2. **linux:** construye las imágenes oficiales con los Dockerfile del repositorio, el Manager (PyInstaller),
   `.deb`, `.rpm`, `.sh`, el payload y el paquete sin conexión; instala el `.deb` y ejecuta las pruebas
   reales `installer/tests/e2e_linux.py` con el motor empaquetado en `ubuntu-24.04`.
3. **windows:** construye el Manager y `BK-LabStock-Setup-…-Windows-x64.exe` (Inno Setup), instala en
   silencio y ejecuta una prueba de humo (`bk-labstock-engine detect`). Los runners de GitHub no tienen
   virtualización anidada para Docker Desktop, por lo que **no** se prueba ahí una instalación completa.
4. **publicar** (solo con una etiqueta `v*`): si todo lo anterior pasó, genera `SHA256SUMS.txt`, lo firma
   (si hay llave) y crea el *Release* con los archivos. Un instalador cuyas pruebas fallaron no se publica.

## Seguridad

- No se desactivan Windows Defender, antivirus, firewall ni otros mecanismos del sistema.
- Docker se instala solo desde fuentes oficiales con verificación (huella GPG
  `9DC8 5822 9FC7 DD38 854A E2D8 8D81 803C 0EBF CD88` en Linux; firma Authenticode de «Docker Inc» en Windows).
- La base de datos y Redis nunca publican puertos; el socket de Docker no se expone por web.
- Las contraseñas se pasan por la entrada estándar, nunca por argumentos; los registros e informes se
  filtran (`engine/log.py: redact`).
- Las rutas y los identificadores de instancia se validan (`paths.validate_dir`, `validate_instance_id`).
- Las operaciones destructivas exigen: administrador del sistema, credenciales de un administrador de
  BK-LabStock, respaldo previo verificado, confirmación escrita y registro en `operaciones.log`.
- La desinstalación solo elimina recursos etiquetados con el proyecto `bklabstock-<id>`; nunca usa
  `docker system prune` ni comandos globales.

## Códigos de error

| Código | Significado |
|---|---|
| BKL-000 | Operación cancelada. |
| BKL-100 | Sistema operativo no compatible. |
| BKL-101 | Faltan permisos de administrador. |
| BKL-102 | Memoria o disco insuficientes. |
| BKL-103 | Virtualización deshabilitada (Windows). |
| BKL-110 | Docker no está instalado o no responde. |
| BKL-111 | Docker Compose v2 ausente o muy antiguo (mínimo 2.24). |
| BKL-112 | No se pudo instalar una dependencia. |
| BKL-113 | Se requiere reiniciar el equipo (la instalación continuará después). |
| BKL-120 | Puerto ocupado. |
| BKL-121 | Sin conexión a Internet para descargar componentes. |
| BKL-130 | Ruta de instalación no válida. |
| BKL-131 | Datos de configuración no válidos o datos huérfanos de una instalación anterior. |
| BKL-200 | Falló la construcción o carga de imágenes. |
| BKL-201 | Los servicios no iniciaron. |
| BKL-202 | El backend no respondió a tiempo. |
| BKL-203 | Migraciones pendientes o fallidas. |
| BKL-204 | No se pudo crear el administrador. |
| BKL-210 | La verificación posterior encontró fallas. |
| BKL-300 | Falló el respaldo. |
| BKL-301 | El respaldo no superó la verificación de integridad. |
| BKL-302 | Falló la restauración. |
| BKL-310 | No se pudo descargar la actualización. |
| BKL-311 | La actualización no superó la verificación de integridad u origen. |
| BKL-312 | La actualización falló y se revirtió. |
| BKL-313 | La actualización falló y la reversión también; ver registro. |
| BKL-320 | Reseteo rechazado (dependencias, política o autenticación). |
| BKL-330 | Instancia no encontrada. |
| BKL-340 | Falló la desinstalación. |
| BKL-900 | Error inesperado. |

## Limitaciones conocidas (1.4.0)

- **Windows:** la instalación completa con WSL2 + Docker Desktop no se ha comprobado en un equipo real.
  BK-LabStock no está disponible antes de que un usuario inicie sesión (limitación de Docker Desktop).
  ARM64 no se publica (Docker Desktop para Windows ARM64 existe, pero las imágenes no se han probado).
- **macOS:** existe el código (`launchd`, rutas, `build-pkg.sh`), pero no se publica `.pkg` porque no se
  ha probado ni firmado/notarizado.
- **.rpm:** construido y validado su contenido, pero no instalado en Fedora/RHEL reales.
- **Reinicio real del equipo:** probado como reinicio del motor Docker; en CI no se reinicia la máquina.

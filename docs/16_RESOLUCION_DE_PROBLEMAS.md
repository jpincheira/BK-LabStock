# 16. Resolución de problemas

**Primer paso siempre:** ejecute el diagnóstico, que no modifica nada.

- Linux: `./scripts/healthcheck.sh`
- Windows: `powershell -ExecutionPolicy Bypass -File .\scripts\healthcheck.ps1`

Y mire los registros: `docker compose logs --tail 100 backend web worker db`.

> **Prioridad:** use primero soluciones no destructivas. **Nunca** ejecute `docker compose down -v`,
> `docker volume rm` ni «Clean / Purge data» de Docker Desktop: borran la base de datos. Si cree que lo
> necesita, haga y copie antes un respaldo verificado.

Formato de cada caso: **Síntomas · Causas · Diagnóstico · Solución · Resultado esperado.**

## Infraestructura

### Docker Desktop no inicia (Windows)
- **Síntomas:** se queda en «Starting», o «Docker Desktop stopped».
- **Causas:** WSL2 desactualizado o detenido, virtualización desactivada, poca memoria.
- **Diagnóstico** (PowerShell): `wsl --status`, `wsl -l -v`.
- **Solución:** `wsl --update`; `wsl --shutdown` y abrir Docker Desktop de nuevo; activar la
  virtualización en la BIOS; *Troubleshoot → Restart Docker Desktop*. No use «Reset to factory defaults»
  ni «Clean / Purge data» sin respaldo.
- **Resultado esperado:** «Engine running».

### WSL2 presenta errores
- **Síntomas:** `WslRegisterDistribution failed`, `0x80370102`, Ubuntu no abre.
- **Causas:** característica de Windows desactivada, virtualización apagada.
- **Solución** (PowerShell administrador):
  `dism.exe /online /enable-feature /featurename:VirtualMachinePlatform /all /norestart` y
  `dism.exe /online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart`;
  reinicie; `wsl --update`.

### Los contenedores no se ejecutan
- **Diagnóstico:** `docker compose ps` (columna STATUS) y `docker compose logs --tail 50 <servicio>`.
- **Causas frecuentes:** `.env` sin `DJANGO_SECRET_KEY` o `POSTGRES_PASSWORD`; puerto ocupado; disco lleno;
  error de una migración (ver registros de `backend`).
- **Solución:** corrija la causa y ejecute `start.sh`/`start.ps1`.

### PostgreSQL no responde
- **Síntomas:** backend «unhealthy», registros con `connection refused` o `could not connect to server`.
- **Diagnóstico:** `docker compose logs --tail 50 db`; `docker compose exec db pg_isready`.
- **Causas:** disco lleno; `POSTGRES_PASSWORD` cambiada en `.env` después de crear la base (la base
  conserva la contraseña original); apagado brusco (PostgreSQL se recupera solo al iniciar).
- **Solución:** libere disco; si cambió la contraseña en `.env`, vuelva a la original. Reinicie: `docker compose restart db backend`.

### Redis no responde
- **Diagnóstico:** `docker compose exec redis redis-cli ping` → `PONG`.
- **Solución:** `docker compose restart redis worker`. Redis no guarda datos permanentes de LabStock.

### Puerto ocupado
- **Síntoma:** `el puerto 8080 está ocupado` o `port is already allocated`.
- **Diagnóstico:** Linux `sudo ss -ltnp | grep 8080`; Windows `Get-NetTCPConnection -LocalPort 8080`.
- **Solución:** cambie `LABSTOCK_PORT` (o `LABSTOCK_HTTPS_PORT`) en `.env`, actualice
  `DJANGO_CSRF_TRUSTED_ORIGINS` con el nuevo puerto y ejecute `install`.

### Espacio insuficiente en disco
- **Diagnóstico:** `df -h` (Linux); el diagnóstico lo advierte bajo 2 GB. `docker system df`.
- **Solución:** mueva respaldos antiguos a otro medio; reduzca la retención; elimine imágenes
  viejas con `docker image prune` (seguro: no toca volúmenes). **No** use `docker system prune --volumes`.

### Problemas de rendimiento
- **Diagnóstico:** `docker stats` (CPU y memoria por contenedor); tamaño de la base en el diagnóstico.
- **Solución:** aumente la memoria asignada a Docker (Docker Desktop → Settings → Resources); suba
  `GUNICORN_WORKERS` (≈ 2 × núcleos + 1); use disco SSD; red cableada para los clientes.

## La aplicación

### La aplicación no carga
- **Diagnóstico:** `docker compose ps` (web y backend deben estar *running* y backend *healthy*);
  desde el servidor `curl http://127.0.0.1:8080/api/public-info/`.
- **Solución:** si backend no está sano, revise sus registros (migraciones, base de datos). Si responde en
  el servidor pero no desde otros PC, vea «conexión desde otros computadores».

### Error 400 (Bad Request)
- **Causa:** el nombre o IP usado no está en `DJANGO_ALLOWED_HOSTS`, o datos inválidos en un formulario
  (en ese caso la pantalla muestra el motivo).
- **Solución:** agregue el nombre/IP y ejecute `start`.

### Error 401 (no autenticado)
- **Causa:** la sesión expiró por inactividad (`SESSION_IDLE_MINUTES`) o se cerró en otro lugar.
- **Solución:** vuelva a ingresar. Si ocurre enseguida tras ingresar por HTTPS, revise
  `USE_HTTPS` y `DJANGO_CSRF_TRUSTED_ORIGINS`.

### Error 403 (prohibido)
- **Causas:** falta un permiso o acceso a la sección; error CSRF (origen no confiado); la institución
  exige verificación en dos pasos y la cuenta no la tiene.
- **Solución:** el administrador asigna el permiso/sección; corrija `DJANGO_CSRF_TRUSTED_ORIGINS`
  (con esquema y puerto); configure la verificación en dos pasos.

### Error 404
- **Causa:** dirección mal escrita o registro inexistente/desactivado.
- **Solución:** vuelva al inicio desde el menú.

### Error 500
- **Diagnóstico:** `docker compose logs --tail 100 backend` (aparece el detalle del error).
- **Solución:** anote fecha, hora y acción; reporte el registro. No reintente operaciones de stock a
  ciegas: revise Movimientos (las operaciones son atómicas e idempotentes; un error no deja datos a medias).

### Error 502 (Bad Gateway)
- **Causa:** `web` funciona pero el backend no (reiniciando o caído).
- **Solución:** `docker compose ps`; espere a que backend esté *healthy*; revise sus registros.

### Problemas de conexión a la base de datos
Vea «PostgreSQL no responde». Nunca exponga el puerto 5432 para «probar».

### Problemas de permisos de archivos
- **Síntomas:** el respaldo falla con `Permission denied`; `restore.sh` dice que no puede leer el archivo.
- **Solución:** la carpeta `backups` debe pertenecer al usuario 10001 del contenedor
  (`sudo chown 10001:10001 backups`); ejecute `restore.sh` con `sudo` (los respaldos son legibles solo por su dueño).

### Problemas con archivos adjuntos
Los adjuntos viven en el volumen `media_data` y se incluyen en los respaldos (`-adjuntos.tar.gz`). Si
faltan tras restaurar, el respaldo no los incluía. (La carga de adjuntos desde la interfaz está pendiente.)

## Red y acceso

### Problemas de conexión desde otros computadores / firewall
- **Diagnóstico** desde el cliente: `ping 192.168.1.100` y `Test-NetConnection 192.168.1.100 -Port 8080`.
- **Solución:** abra el puerto en el firewall del servidor ([05](05_CONFIGURACION_RED.md#53-firewall));
  verifique que la IP no haya cambiado (reserva DHCP); agregue el nombre/IP a `DJANGO_ALLOWED_HOSTS`.

### Problemas con certificados HTTPS
- **«La conexión no es privada»:** el cliente no confía en la autoridad interna → instale `labstock-ca.crt` ([05](05_CONFIGURACION_RED.md#55-activar-https)); en Firefox, impórtelo en su propio almacén.
- **`ERR_SSL_PROTOCOL_ERROR` por IP:** agregue la IP a `LABSTOCK_SITE` y `LABSTOCK_DEFAULT_SNI`.
- **Certificado vencido (modo `files`):** renueve `certs/cert.pem` y `docker compose restart web`.
- **Se recreó el volumen `caddy_data`:** la autoridad interna cambió; exporte e instale el nuevo certificado raíz.

## Acceso y usuarios

### Problemas de autenticación
- **«Demasiados intentos fallidos»:** espere `LOGIN_LOCKOUT_MINUTES` (15) o pida a un administrador que revise la auditoría.
- **«Código incorrecto» con la verificación en dos pasos:** active la hora automática del teléfono; use un código de recuperación; pida a un administrador **Restablecer** ([06](06_USUARIOS_Y_PERMISOS.md#66-verificación-en-dos-pasos)).
- **«La verificación expiró»:** pasaron más de 5 minutos entre la contraseña y el código; reingrese.

### Contraseña del administrador olvidada
Vea [06 §6.8](06_USUARIOS_Y_PERMISOS.md#68-contraseña-del-administrador-olvidada).

## Operación

### Lectores de códigos de barras que no funcionan
- Pruebe en el Bloc de notas: si no escribe nada, es el lector o el cable (o está en modo serie).
- Si escribe caracteres cambiados (`'` en vez de `-`): idioma de teclado del lector distinto al del sistema.
- Si no salta de línea: falta el sufijo Enter. Vea [08](08_CODIGOS_DE_BARRAS.md).

### Códigos de barras no reconocidos
- El producto no tiene el GTIN cargado en *Código de barras del fabricante*; cárguelo.
- El código GS1 llega sin separadores: configure el lector para transmitir FNC1/GS.
- Use la etiqueta interna del lote, que siempre se reconoce.

### Descuentos duplicados
- Configure la *ventana anti-duplicados* (3 s o más); desactive el descuento automático si el lector
  repite lecturas; corrija con **Revertir** en Movimientos. El sistema evita duplicados por reintentos de red.

### Problemas de impresión
Vea [09 §9.4](09_IMPRESION_ETIQUETAS.md#94-impresión-de-prueba-y-alineación).

### Fallos de correo electrónico
El envío de correo aún no está implementado ([10](10_CONFIGURACION_EMAIL.md)).

### Fallos de respaldo
- **Diagnóstico:** Configuración → Respaldos (estado y error); notificación de fallo; `docker compose logs worker`.
- **Causas:** disco lleno; carpeta `backups` sin permisos de escritura para el usuario 10001; `worker` detenido.
- **Solución:** libere espacio; `sudo chown 10001:10001 backups`; `docker compose up -d worker`; ejecute `backup.sh` y confirme «Respaldo creado y verificado».

### Errores de actualización
Vea [15 §15.5](15_ACTUALIZACIONES.md#155-si-algo-falla-reversión). El respaldo previo queda indicado en `logs/update-previous.txt`.

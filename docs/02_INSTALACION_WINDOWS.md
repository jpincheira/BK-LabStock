# 02. Instalación en Windows 11

Esta guía instala LabStock en un computador con Windows 11 usando Docker Desktop. Cada paso indica
**dónde** se ejecuta cada comando. Siga los pasos en orden y no continúe si el resultado esperado no aparece.

> En los bloques de código, «PowerShell» significa la aplicación *Windows PowerShell* (menú Inicio →
> escriba *PowerShell*). «PowerShell (administrador)» significa clic derecho → *Ejecutar como administrador*.

## Paso 1. Activar WSL2

**Objetivo:** Docker Desktop necesita el Subsistema de Windows para Linux (WSL2).

PowerShell (administrador):

```powershell
wsl --install -d Ubuntu
```

**Resultado esperado:** mensaje de que se instaló WSL y Ubuntu. Reinicie el computador si lo pide.
Al volver, se abre una ventana de Ubuntu que pide crear un usuario y contraseña de Linux (no tienen
relación con LabStock; anótelos).

**Verificar** (PowerShell):

```powershell
wsl --status
```

Debe indicar «Versión predeterminada: 2».

**Errores frecuentes:** «La virtualización no está habilitada»: active *Intel VT-x* o *AMD-V/SVM* en la
BIOS/UEFI del equipo y repita.

## Paso 2. Instalar Docker Desktop

1. Descargue el instalador oficial: <https://www.docker.com/products/docker-desktop/>.
2. Ejecútelo y deje marcada la opción **Use WSL 2 instead of Hyper-V**.
3. Al terminar, cierre sesión de Windows y vuelva a entrar.
4. Abra Docker Desktop y acepte los términos. Espere a que abajo a la izquierda diga **Engine running**.
5. En *Settings → General* marque **Start Docker Desktop when you sign in to your computer**.

**Verificar** (PowerShell):

```powershell
docker version
docker compose version
docker run --rm hello-world
```

**Resultado esperado:** versiones del cliente y del servidor, `Docker Compose version v2…` y el texto
«Hello from Docker!».

**Errores frecuentes:** «error during connect»: Docker Desktop no está abierto o aún está iniciando.

## Paso 3. Instalar Git (recomendado)

Descargue <https://git-scm.com/download/win> e instale con las opciones predeterminadas.

**Verificar** (PowerShell): `git --version`.

Visual Studio Code (<https://code.visualstudio.com/>) es opcional y sirve para editar el archivo `.env`.

## Paso 4. Obtener el programa

Se usará la carpeta de ejemplo `C:\BKLab\LabStock`. Puede usar otra; ningún archivo del programa depende de la ruta.

PowerShell:

```powershell
New-Item -ItemType Directory -Force C:\BKLab | Out-Null
cd C:\BKLab
git clone https://github.com/jpincheira/bk-labstock.git LabStock
cd C:\BKLab\LabStock
```

Si recibió el programa como archivo ZIP, descomprímalo para que exista `C:\BKLab\LabStock\docker-compose.yml`.

**Estructura principal:**

```
C:\BKLab\LabStock
├── docker-compose.yml   definición de los servicios
├── .env.example         plantilla de configuración (se copia a .env)
├── backend\             servidor (API) y base de datos
├── frontend\            interfaz web y proxy inverso (Caddyfile)
├── scripts\             instalar, iniciar, detener, actualizar, respaldar, restaurar, diagnosticar
├── docs\                esta documentación
├── backups\             respaldos (se crea al instalar)
├── certs\               certificados HTTPS (se crea al instalar)
└── logs\                registro de los scripts (se crea al instalar)
```

## Paso 5. Instalar y arrancar

PowerShell, desde `C:\BKLab\LabStock`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

`-ExecutionPolicy Bypass` permite ejecutar este script sin cambiar la política de seguridad del sistema.

**Qué hace:** verifica Docker; si no existe `.env`, lo crea desde `.env.example` con claves aleatorias y
lo protege para que solo su usuario lo lea; verifica que los puertos estén libres; construye las
imágenes e inicia los servicios; espera a que la aplicación responda.

**Resultado esperado** (la primera vez tarda entre 5 y 15 minutos):

```
LabStock Manager está disponible en http://localhost:8080
Abra esa dirección para crear la cuenta del administrador (no existen credenciales predeterminadas).
```

Abra <http://localhost:8080> y continúe con [04_CONFIGURACION_INICIAL.md](04_CONFIGURACION_INICIAL.md).

**Errores frecuentes:**

| Mensaje | Solución |
|---|---|
| `el puerto 8080 está ocupado` | Edite `.env` y cambie `LABSTOCK_PORT=8080` por otro, p. ej. `8090`. Ejecute de nuevo. |
| `Docker Desktop no está en ejecución` | Abra Docker Desktop y espere «Engine running». |
| `la aplicación no respondió` | `docker compose logs backend web` y vea [16](16_RESOLUCION_DE_PROBLEMAS.md). |

Equivalente sin script (PowerShell, desde la carpeta del programa): copie `.env.example` a `.env`,
complete `DJANGO_SECRET_KEY` y `POSTGRES_PASSWORD` con valores aleatorios largos y ejecute
`docker compose up -d --build`.

## Operación diaria

PowerShell, desde `C:\BKLab\LabStock` (anteponga `powershell -ExecutionPolicy Bypass -File` a cada script):

| Acción | Comando |
|---|---|
| Iniciar | `.\scripts\start.ps1` |
| Detener (conserva los datos) | `.\scripts\stop.ps1` |
| Diagnóstico | `.\scripts\healthcheck.ps1` |
| Respaldar ahora | `.\scripts\backup.ps1` |
| Restaurar | `.\scripts\restore.ps1 backups\<archivo>.dump` |
| Actualizar | `.\scripts\update.ps1` |
| Ver registros | `docker compose logs -f backend web` |

## Inicio automático en Windows

Los contenedores tienen `restart: unless-stopped`: vuelven solos cuando Docker arranca. Pero
**Docker Desktop solo arranca cuando un usuario inicia sesión en Windows.** Para un servidor que debe
funcionar sin nadie conectado:

- Opción recomendada: use Linux (Ubuntu Server) como servidor; vea [03](03_INSTALACION_LINUX.md).
- Alternativa en Windows: configure el inicio de sesión automático del usuario que ejecuta Docker
  Desktop (`netplwiz`) y bloquee la pantalla con una tarea programada; marque en Docker Desktop
  *Start Docker Desktop when you sign in*. En *Opciones de energía* desactive la suspensión.
- Tras un corte de luz: configure en la BIOS «Restore on AC power loss = Power On» y use un UPS.

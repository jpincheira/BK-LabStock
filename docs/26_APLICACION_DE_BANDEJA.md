# 26. BK-LabStock Manager — Server Tray (Windows)

Aplicación residente que muestra el estado del servidor BK-LabStock en la **bandeja de Windows** (junto al
reloj) y permite operarlo sin abrir una consola. Archivo: `BK-LabStock-Manager.exe`. Su instalación es
**opcional** y no cambia el funcionamiento del servidor.

## 26.1 Instalación

**Con el instalador (Setup.exe):** marque el componente *«BK-LabStock Manager — Server Tray»* y, si
quiere, la tarea *«Iniciar la aplicación de bandeja al iniciar sesión en Windows»*. Se instala en
`<carpeta del programa>\tray\BK-LabStock-Manager.exe` con un acceso directo en el menú Inicio
(*BK-LabStock → BK-LabStock Server Tray*). No requiere permisos de administrador para ejecutarse.

**Instalación existente por scripts** (por ejemplo `C:\BK-LabStock`): copie la carpeta `tray` del paquete
de la versión 1.5.0 a `C:\BK-LabStock\tray` y ejecute `BK-LabStock-Manager.exe`. La primera vez detecta la
carpeta del programa; si no la encuentra, pídala en **Configuración** (la carpeta es configurable, no fija).

## 26.2 Colores del ícono

| Color | Significado |
|---|---|
| Verde | Servidor operativo: todos los servicios en marcha y la aplicación responde. |
| Amarillo | Iniciando, actualizando, respaldando o en mantenimiento. |
| Rojo | Error o servicio no disponible (Docker detenido, un servicio caído o sin respuesta). |
| Gris | Servidor detenido. |

Al pasar el mouse se muestra el estado y la dirección de acceso.

## 26.3 Menú

Abrir BK-LabStock Manager · Estado del servidor · Iniciar · Detener · Reiniciar · Verificar estado de los
servicios · Realizar respaldo ahora · Abrir carpeta de respaldos · Buscar actualizaciones · Actualizar
sistema · Ver registros del servidor · Abrir carpeta de instalación · Configuración · Iniciar
automáticamente con Windows · Acerca de BK-LabStock Manager · Salir.

- **Detener** y **Reiniciar** piden confirmación explícita (los usuarios conectados pierden el acceso).
- **Salir** cierra solo la bandeja: **el servidor sigue funcionando**.
- **Actualizar sistema** abre una consola con `scripts\update.ps1` (respaldo verificado antes de actualizar).
- La ventana **Estado del servidor** muestra los contenedores, puertos, direcciones local y de red,
  versión, último respaldo y el registro de operaciones.

## 26.4 Qué hace y qué no hace

La bandeja administra **exclusivamente el proyecto Docker de BK-LabStock** (detectado por
`COMPOSE_PROJECT_NAME` del `.env`, por la carpeta de trabajo de sus contenedores o por el nombre de la
carpeta). Todo comando pasa por una lista blanca. **Nunca**:

- detiene Docker Desktop ni contenedores de otras aplicaciones (por ejemplo InvenTree en `C:\BKLab\inventree`);
- ejecuta `docker compose down`, `--volumes`, `rm`, `kill`, `prune` ni limpiezas globales;
- elimina imágenes, volúmenes ni redes de otros proyectos, ni modifica su configuración.

Una carpeta cuyo nombre contiene «inventree» nunca se acepta como carpeta de BK-LabStock.

## 26.5 Inicio automático

Dos ajustes independientes en **Configuración**:

- **Iniciar la bandeja con Windows** (registro `HKCU\...\Run`, por usuario);
- **Iniciar los servicios al abrir la bandeja** (desactivado por defecto).

Además se configuran las notificaciones (errores, respaldos, actualizaciones) y el intervalo de revisión.
La configuración se guarda en `%APPDATA%\BKLab\BK-LabStock-Tray\config.json`.

### Limitación de Docker Desktop

Docker Desktop solo se inicia **después de que un usuario inicia sesión** en Windows. Por eso la bandeja y
los servicios arrancan al iniciar sesión, no al encender el equipo. Para un servidor que debe funcionar
sin sesión iniciada use Linux, o configure el inicio de sesión automático del usuario que ejecuta Docker
Desktop (evalúe el riesgo de seguridad del equipo).

## 26.6 Desinstalación

Desmarque el componente al reinstalar, o desinstale BK-LabStock: la bandeja se cierra y se quita su
inicio automático. Los datos del servidor no se modifican.

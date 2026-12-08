# Registro de pruebas del instalador y de BK-LabStock Manager — versión 1.4.0

Este registro distingue **pruebas ejecutadas**, **pruebas exitosas** y **pruebas pendientes** (sección 31).
No se declara compatibilidad con ningún sistema que no se haya comprobado.

## Resumen

| Plataforma | Estado |
|---|---|
| **Ubuntu 24.04 x86-64** | **Comprobado.** 20 de 20 escenarios reales exitosos con el motor empaquetado instalado desde el `.deb`, más las pruebas manuales de la tabla «Otras pruebas ejecutadas». |
| Windows 11 x64 | **Instalación completa exitosa en un equipo real** (informada por el usuario el 08-12-2026, tercer intento): WSL2 y Docker Desktop instalados por el asistente, reinicio y reanudación, construcción de imágenes e instalación terminada. Es **una sola prueba en un equipo**; el resto de las funciones del Manager (respaldos, actualización, reseteos, desinstalación) no se ha comprobado en Windows. |
| Windows 10 22H2 | Pendiente. |
| Windows ARM64 | No se publica. |
| Fedora / RHEL (`.rpm`) | Paquete construido y contenido verificado con `rpm -qpl/-qpR`; **no instalado** en esas distribuciones. |
| Otras distribuciones (`.sh`) | Instalador `.sh` probado en Ubuntu 24.04 (instalación y rechazo de un archivo alterado). |
| macOS | No se publica en esta versión (código presente, sin probar). |

## Entorno de las pruebas reales

| | |
|---|---|
| Sistema | Ubuntu 24.04.5 LTS, x86-64, 4 CPU, 15,7 GB RAM (máquina virtual en la nube, kernel 6.18) |
| Docker | Docker Engine 29.9.3, Docker Compose 5.7.1 (instalado previamente) |
| Fecha | 08-12-2026 |
| Motor probado | `/opt/bk-labstock/manager/bk-labstock-engine` instalado desde `BK-LabStock-Setup-v1.4.0-Ubuntu-amd64.deb` (el ejecutable de PyInstaller que se distribuye), no el código fuente |
| Script | `installer/tests/e2e_linux.py --engine …` (resultado completo en `resultados-e2e-ubuntu-24.04.json`) |

**Limitaciones del entorno que hay que conocer:**

1. **Sin systemd.** La máquina de pruebas no ejecuta systemd; el demonio de Docker se inició a mano. Por eso
   el inicio automático con systemd y el reinicio del equipo se probaron como **reinicio del motor Docker**
   (T15), con la política de reinicio de los contenedores. El reinicio real de un equipo está **pendiente**
   (en GitHub Actions el escenario T15 se marca «omitido» porque allí sí hay systemd y no se puede
   reiniciar la máquina).
2. **Construcción de imágenes.** La red del entorno pasa por un proxy que impide a los contenedores de
   construcción llegar a `deb.debian.org` y a npm/PyPI. Para poder probar, las imágenes
   `bk-labstock-backend:1.4.0` y `bk-labstock-web:1.4.0` se construyeron con los Dockerfile del producto
   **sin modificarlos**, pero sobre imágenes base locales sustitutas de `python:3.13-slim` y
   `node:22-alpine` (con el certificado del proxy y las herramientas `pg_dump`/`pg_restore` de
   PostgreSQL 17 copiadas desde la imagen oficial `postgres:17`). La construcción con las imágenes base
   oficiales **sí se comprobó en GitHub Actions** (ver más abajo): allí el instalador construyó las
   imágenes desde cero y los escenarios pasaron.
3. **Acceso desde otro computador.** La comprobación «Acceso por red» se hizo contra la IP de la interfaz
   de red del propio equipo (192.0.2.2), no desde un segundo computador físico. Pendiente en una red real.
4. **Interfaz gráfica.** El asistente y el Manager se ejecutaron con la plataforma Qt `offscreen` (sin
   pantalla física) para obtener las capturas; la instalación hecha desde la interfaz fue real. No se
   probó en un escritorio GNOME con la ventana de autenticación de polkit.

## Escenarios automáticos (Ubuntu 24.04) — corrida final

Ejecutados: **20** · Exitosos: **20** · Fallidos: **0** · Omitidos: **0**

| ID | Escenario | Requisito | Resultado | Evidencia |
|---|---|---|---|---|
| T01 | Instalación limpia (tipo rápida) con Docker ya instalado | 31, 12 | Exitosa | 13 pasos reales; 10 verificaciones correctas; `.env` con permisos 600 y claves aleatorias; la contraseña no aparece en los registros; solo «web» publica puertos. |
| T02 | Detección de instalación existente | 15 | Exitosa | La segunda instalación de la misma instancia se rechaza («ya está instalada»); la detección la informa. |
| T03 | Detener, iniciar y reiniciar | 14, 31 | Exitosa | Detenido sin respuesta HTTP; iniciado y reiniciado con verificación de salud. |
| T04 | Respaldo verificado, normal y cifrado | 21, 31 | Exitosa | Ambos respaldos verificados; frase incorrecta y archivo alterado rechazados; sin credenciales internas en el archivo. |
| T05 | Restauración | 21, 31 | Exitosa | Un proveedor eliminado se recupera; se creó antes un respaldo de seguridad. |
| T06 | Carpeta personalizada con puerto ocupado | 31, 27 | Exitosa | Puerto 8100 ocupado detectado (BKL-120 con sugerencia 8101); reanudado en 8101; dos instancias independientes. |
| T07 | Instancia solo local | 10 | Exitosa | No responde desde la IP de red; puertos publicados solo en 127.0.0.1. |
| T08 | Reparación | 17, 31 | Exitosa | Archivo del programa dañado restaurado, contenedores eliminados recreados, permisos del `.env` corregidos. |
| T09 | Reseteo nivel 1 (configuración del servidor) | 18, 31 | Exitosa | Valores técnicos restablecidos; claves y datos intactos. |
| T10 | Reseteo nivel 2 (preferencias) | 18, 19 | Exitosa | Clave incorrecta y confirmación incorrecta rechazadas; preferencias restablecidas; operación registrada. |
| T11 | Reseteo nivel 3 (selectivo) | 18, 31 | Exitosa | «catálogo» bloqueado por 4 dependencias; «movimientos» arrastra «inventario»; productos y lotes conservados. |
| T12 | Política que desactiva el reseteo selectivo | 19 | Exitosa | Reseteo rechazado por la política; vuelto a habilitar. |
| T13 | Actualización conservando datos | 16, 31 | Exitosa | 1.4.0 → 1.4.1 con respaldo previo; datos conservados; versión informada comprobada. |
| T14 | Actualización fallida (migración que falla) | 16, 31 | Exitosa | 1.4.1 → 1.4.2 falla y se revierte a 1.4.1 con los datos previos. |
| T15 | Recuperación tras reinicio del motor Docker | 22, 31 | Exitosa | La instancia con inicio automático vuelve sola y verifica; la que no lo tiene queda detenida y se inicia desde el Manager. |
| T16 | Diagnóstico exportado sin secretos | 23 | Exitosa | El informe no contiene `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` ni la contraseña del administrador. |
| T17 | Restablecimiento de fábrica (nivel 4) | 18, 19, 31 | Exitosa | Confirmación con texto incorrecto rechazada; instancia «pruebas» como nueva; «produccion» intacta; respaldo previo. |
| T18 | Desinstalación conservando datos y reinstalación | 20, 31 | Exitosa | Contenedores eliminados; volúmenes y configuración conservados; la reinstalación recupera los datos. |
| T19 | Desinstalación completa con respaldo; protección de otras aplicaciones | 20, 31, 21 | Exitosa | Respaldo en carpeta externa; volúmenes propios eliminados; un contenedor y un volumen ajenos («otra-app») intactos; la otra instancia intacta; reinstalado y recuperado desde el respaldo (migración). |
| T20 | HTTPS interno y certificado raíz | 10, 12 | Exitosa | Verificación por HTTPS correcta; el certificado exportado valida la conexión y sin él se rechaza. |

### Historial de corridas (fallas encontradas y corregidas)

| Corrida | Resultado | Fallas y corrección |
|---|---|---|
| 1 | 15/19 | Restos de volúmenes de una corrida anterior con otra contraseña de base de datos provocaban reinicios en bucle. Corrección: el motor detecta datos huérfanos (BKL-131, exige confirmación «DESCARTAR <id>») y falla rápido tras 3 reinicios del backend. |
| 2 | 14/19 | La actualización con una imagen re-etiquetada informaba la versión anterior: el motor ahora comprueba la versión que informa la aplicación. La desinstalación «completa» sin borrar datos eliminaba el `.env` (datos irrecuperables): ahora se conserva. |
| 3 | 16/19 | Tras reiniciar Docker la verificación se hacía mientras los chequeos de salud seguían en «starting»: ahora espera a que se estabilicen (máx. 3 min). T17 y T19 fallaron como consecuencia. Re-ejecutados T01, T06, T15, T17, T19: 5/5. |
| 4 | 19/19 | Primera corrida completa con el motor empaquetado del `.deb`. |
| Prueba manual de HTTPS | Falla | Con HTTPS interno y sin nombre de servidor, la verificación usaba 127.0.0.1 como nombre TLS (el certificado cubre `localhost`). Corregido; se agregó el escenario T20. |
| 5a | Interrumpida | El demonio de Docker del entorno de pruebas (iniciado a mano, sin systemd) se detuvo durante T03; los escenarios siguientes fallaron por «failed to connect to the docker API». Es un problema del entorno, no del instalador: se relanzó dockerd y se repitió la corrida completa. |
| 5 (final local) | 20/20 | Tras reconstruir el `.deb` con la corrección de HTTPS. Las correcciones posteriores (codificación, WSL, Windows Server) se comprobaron en GitHub Actions, no en una nueva corrida local. |

## GitHub Actions (ejecución real del flujo `instalador.yml`)

Primera ejecución sobre la rama `feature/instalador` (08-12-2026, ejecución 48131949739):

| Trabajo | Resultado | Detalle |
|---|---|---|
| Pruebas (backend + motor) | **Exitoso** | Suite completa del backend con PostgreSQL 17 y cliente `pg_dump` 17 (sin las 3 fallas de entorno locales) y 20 pruebas unitarias del motor. |
| Linux — Ubuntu 24.04 (runner de GitHub) | **Pruebas exitosas**: 20 ejecutadas, 19 exitosas, 0 fallidas, 1 omitida (T15) | PyInstaller, `.deb`, `.rpm` y `.sh` construidos; `.deb` instalado; el motor empaquetado **construyó las imágenes con los Dockerfile y bases oficiales** y pasó los escenarios; se generó el paquete sin conexión. El paso final de subir los artefactos falló por permisos de un archivo creado como root (corregido en el flujo). |
| Windows — Windows Server 2022 (runner de GitHub) | **Parcial** | PyInstaller y `Setup.exe` (Inno Setup) construidos; instalación silenciosa en `C:\BKLab\BK-LabStock` correcta; `bk-labstock-engine.exe detect` ejecutó la detección real (SO, RAM, disco, virtualización, WSL, Docker, puertos); el Manager abrió y siguió en ejecución. La desinstalación silenciosa quedó esperando una confirmación en pantalla (corregido: en modo silencioso ya no pregunta). |

**Fallas reales encontradas gracias a la ejecución en Windows y corregidas:**

1. Los textos con acentos que el motor enviaba a la interfaz salían en la codificación de la consola de
   Windows (cp1252) y se habrían visto dañados en el asistente. Ahora los eventos se envían solo en ASCII
   (acentos escapados) y los parámetros se leen siempre en UTF-8.
2. La detección de WSL daba por buena la versión 2 aunque `wsl --status` informaba «Default Version: 1» y
   faltaba el kernel. Ahora se interpreta la línea de versión y la ausencia del kernel.
3. Windows Server se clasificaba como compatible; Docker Desktop no lo admite. Ahora se informa como
   «No compatible» con la alternativa (Windows 10/11 o Linux).
4. El desinstalador en modo silencioso esperaba una confirmación.

**Segunda ejecución, con las correcciones (08-12-2026, ejecución 48136853008): los tres trabajos exitosos.**

| Trabajo | Resultado |
|---|---|
| Pruebas (backend + motor) | Exitoso. |
| Linux — Ubuntu 24.04 | Exitoso: 20 escenarios ejecutados, 19 exitosos, 0 fallidos, 1 omitido (T15, reinicio del motor Docker, no aplicable en el runner). Artefactos publicados: `.deb`, `.rpm`, `.sh`, payload y paquete sin conexión. |
| Windows — Windows Server 2022 | Exitoso: `Setup.exe` compilado (36 MB), instalación silenciosa, detección real con acentos correctos, Windows Server informado como «No compatible», WSL informado como «Requiere instalación», Manager abierto 15 s, desinstalación silenciosa. Artefacto publicado: `BK-LabStock-Setup-v1.4.0-Windows-x64.exe`. |

Esto **no** equivale a una instalación completa en Windows: en el runner no se instaló WSL2 ni Docker
Desktop, ni se levantó BK-LabStock. Esa prueba sigue pendiente (ver «Pruebas pendientes»).

## Primera prueba en un equipo real con Windows 11 (08-12-2026)

Informada por el usuario con captura de pantalla. **Resultado: fallida** en el paso «Instalación de
dependencias»: el asistente pedía reiniciar para activar WSL2 y, tras reiniciar, empezaba desde el
principio y volvía a pedir lo mismo (bucle).

| Causa encontrada | Corrección |
|---|---|
| Las opciones del asistente no se guardaban: al reabrirse con `--resume` comenzaba en blanco. | Al pedir el reinicio se guardan las opciones (sin contraseñas ni frases de cifrado) y el asistente las recupera y continúa en la etapa 8 pidiendo solo la contraseña. Probado con la interfaz real (captura 23) y con pruebas unitarias. |
| `wsl --install --no-distribution` respondió que WSL no estaba instalado y el instalador igualmente lo dio por instalado; tras el reinicio WSL seguía ausente. | WSL2 se instala en dos fases comprobables: activar los componentes de Windows con DISM (un reinicio) y, después, instalar o actualizar el paquete con `wsl --update`. La detección exige el componente activo y un `wsl --status` sano. |
| Nada impedía pedir reinicio indefinidamente. | Se registra en qué arranque se pidió; si ya se reinició y WSL2 sigue sin funcionar se muestra BKL-112 con el detalle real y los pasos manuales. |
| La salida de `wsl.exe` (UTF-16) aparecía ilegible en el registro técnico. | Se decodifica según el contenido (UTF-16, UTF-8 o página OEM). |
| La reanudación dependía de `RunOnce`, que no eleva permisos. | Tarea programada al iniciar sesión con privilegios máximos, que se elimina al reanudar. |

**Estado: corregido en el código y cubierto por 7 pruebas unitarias nuevas que simulan Windows; pendiente
de confirmar en el mismo equipo real.** La lógica de DISM y de `wsl --update` no se pudo ejecutar en un
Windows real desde el entorno de desarrollo.

### Segunda prueba en el mismo equipo (08-12-2026)

Con el instalador corregido, **WSL2 y Docker Desktop quedaron instalados** (Docker 29.10.1, Compose 5.8.1) y
la reanudación tras el reinicio funcionó. **Nueva falla** en «Imágenes Docker»: `error getting credentials
… A specified logon session does not exist`. Causa: Docker Desktop configura un almacén de credenciales de
Windows que no funciona desde un proceso elevado o una tarea programada, y bloquea incluso la descarga de
imágenes públicas. Corrección: el instalador usa una carpeta de configuración de Docker propia, sin almacén
de credenciales (conserva contexto y complementos; no modifica la configuración del usuario). Cubierto por
una prueba unitaria y comprobado en Linux y en el runner de Windows; **pendiente de confirmar en el equipo
real**.

### Tercera prueba en el mismo equipo (08-12-2026)

Con la corrección de credenciales, **la instalación terminó correctamente** («Funcionó», informado por el
usuario). Quedan sin comprobar en Windows: respaldo y restauración, actualización, reparación, reseteos,
desinstalación, inicio automático tras iniciar sesión, firewall y acceso desde otro computador.

## Otras pruebas ejecutadas

| Prueba | Resultado | Detalle |
|---|---|---|
| Instalación desde la interfaz gráfica (asistente completo, tipo personalizada) | Exitosa | 14 etapas recorridas con detección real e instalación real; 10 verificaciones correctas; capturas en `capturas/01…14`. |
| Manager sobre la instalación anterior | Exitosa | Las 7 secciones abiertas con datos reales; diagnóstico ejecutado; modo oscuro. Capturas `15…22`. Desinstalación completa posterior correcta. |
| Instalación sin conexión | Exitosa | Imágenes eliminadas del equipo; con `BK-LabStock-Offline-v1.4.0-x86_64.tar` el instalador verificó el SHA-256, cargó las 4 imágenes y completó la instalación «demostración» (7 productos de ejemplo, 10 verificaciones correctas). |
| Paquete sin conexión alterado | Exitosa | Con un `.sha256` que no coincide, la instalación se detiene con BKL-311 sin cargar nada; tras reponerlo, `install --resume` continúa y termina. |
| Paquete `.deb` | Exitosa | `apt install ./…deb` instala dependencias, Manager, motor, acceso en el menú, ícono y política de polkit; el Manager abre; `dpkg -r` no toca instancias ni datos. |
| Instalador `.sh` | Exitosa | Instala en `/opt/bk-labstock`; una copia con 1 byte alterado se rechaza («el instalador está dañado (SHA-256 no coincide)»). |
| Paquete `.rpm` | Parcial | Construido; metadatos, dependencias y lista de archivos verificados. No instalado en Fedora/RHEL. |
| Pruebas unitarias del motor | 28/28 | `installer/tests/test_engine_unit.py` (filtrado de secretos, validación de rutas e identificadores, `.env`, cifrado de respaldos, normalización, catálogo de errores documentado). |
| Pruebas del backend | 221 ejecutadas, 218 exitosas | Incluye las 10 nuevas de mantenimiento (`test_maintenance.py`, todas exitosas). Las 3 fallas son de respaldo de la aplicación y se deben al entorno: el `pg_dump` del equipo era más antiguo que el servidor PostgreSQL 17. En GitHub Actions se instala el cliente 17. |

## Pruebas pendientes

En Windows 11 ya se comprobó la instalación completa (ver arriba); sigue pendiente todo lo demás del Manager en Windows.

| Prueba (sección 31) | Motivo |
|---|---|
| Inicio automático en Windows tras iniciar sesión | Ídem. |
| Windows 10 22H2 | Ídem. |
| Instalación en Ubuntu **sin** Docker (instalación automática de Docker Engine desde el repositorio oficial) | El equipo de pruebas ya tenía Docker; no se pudo desinstalar sin perder el entorno. Recomendado en una VM limpia. |
| Reinicio real del equipo con systemd | Ver «Limitaciones del entorno». |
| Acceso desde un segundo computador de la red | Ver «Limitaciones del entorno». |
| Reglas de firewall (ufw / firewalld / Firewall de Windows) | No había firewall activo en el entorno. |
| Ventana de autenticación de polkit en un escritorio real | Sin escritorio. |
| Actualización en línea desde GitHub Releases | Aún no existe un Release publicado; la actualización se probó con un paquete local (T13/T14), que usa el mismo código salvo la descarga y la verificación de `SHA256SUMS.txt`. |
| `.rpm` en Fedora/RHEL; macOS; ARM64 | Fuera del alcance de esta versión. |

## Cómo repetir las pruebas

```bash
# Ubuntu 24.04 con Docker; como root
sudo apt install ./BK-LabStock-Setup-v1.4.0-Ubuntu-amd64.deb
sudo python3 installer/tests/e2e_linux.py --engine /opt/bk-labstock/manager/bk-labstock-engine --out resultados.json
python3 -m pytest installer/tests/test_engine_unit.py
```

El script elimina al terminar todo lo que creó (proyectos `bklabstock-*`, carpetas de prueba y el
contenedor «otra-app»; use `--keep` para conservarlas). **No lo ejecute en un equipo con una instalación de producción.**

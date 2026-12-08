# Manual de instalación y administración — BK-LabStock 1.4.0

Este manual explica cómo instalar BK-LabStock con el instalador gráfico y cómo administrarlo después con
**BK-LabStock Manager**, sin usar la terminal. Las capturas son reales: se obtuvieron ejecutando el
instalador y el Manager sobre Ubuntu 24.04 con una instalación real (ver
[03_REGISTRO_DE_PRUEBAS.md](03_REGISTRO_DE_PRUEBAS.md)). En Windows y macOS las pantallas son las mismas,
con el aspecto propio de cada sistema.

> **Estado de compatibilidad (versión 1.4.0).** Solo **Ubuntu 24.04 (x86-64)** se comprobó con pruebas
> reales. El instalador de **Windows 11 Pro** se construye y se prueba de forma automática en GitHub Actions,
> pero la instalación completa con Docker Desktop todavía **no se ha comprobado en un equipo real**. macOS
> no se publica en esta versión. Consulte el registro de pruebas antes de usar otro sistema en producción.

## Contenido

1. [Requisitos](#1-requisitos)
2. [Descarga y verificación del instalador](#2-descarga-y-verificación-del-instalador)
3. [Instalación en Windows 11 Pro](#3-instalación-en-windows-11-pro)
4. [Instalación en Ubuntu 24.04](#4-instalación-en-ubuntu-2404)
5. [El asistente de instalación, paso a paso](#5-el-asistente-de-instalación-paso-a-paso)
6. [Primer acceso](#6-primer-acceso)
7. [BK-LabStock Manager](#7-bk-labstock-manager)
8. [Respaldos y restauración](#8-respaldos-y-restauración)
9. [Actualizaciones](#9-actualizaciones)
10. [Reparación](#10-reparación)
11. [Reseteos](#11-reseteos)
12. [Desinstalación](#12-desinstalación)
13. [Migración a otro equipo](#13-migración-a-otro-equipo)
14. [Acceso desde otros computadores](#14-acceso-desde-otros-computadores)
15. [Inicio automático](#15-inicio-automático)
16. [Varias instancias (producción, pruebas, demostración)](#16-varias-instancias)
17. [Instalación sin conexión](#17-instalación-sin-conexión)
18. [Solución de problemas](#18-solución-de-problemas)
19. [Preguntas frecuentes](#19-preguntas-frecuentes)

---

## 1. Requisitos

| | Mínimo | Recomendado |
|---|---|---|
| Sistema | Windows 11 Pro 64 bits (Windows 10 22H2 posible, no comprobado) · Ubuntu 24.04 64 bits | Windows 11 Pro · Ubuntu 24.04 LTS |
| Memoria | 4 GB | 8 GB o más (Windows con Docker Desktop: 8 GB) |
| Disco libre | 10 GB | 20 GB o más, más espacio para respaldos |
| Procesador | 2 núcleos x86-64 | 4 núcleos |
| Permisos | Cuenta de administrador (o `sudo` en Linux) | |
| Windows | Virtualización activada en el BIOS/UEFI (para WSL2) | |
| Internet | Necesaria para la instalación en línea; no para la instalación sin conexión | |

El instalador comprueba todo esto por usted y le dice qué falta (paso 3 del asistente).

**Dependencias que el instalador puede instalar** (solo con su autorización y desde la fuente oficial):

- **Linux:** Docker Engine y el complemento Docker Compose, desde el repositorio oficial de Docker
  (se verifica la huella de la llave GPG de Docker antes de usarla).
- **Windows:** WSL2 (función de Windows; requiere reiniciar) y Docker Desktop (descarga oficial de Docker,
  con verificación de la firma digital de Docker Inc. antes de ejecutarlo).

> **Licencia de Docker Desktop (Windows).** Docker Desktop es gratuito para organizaciones con menos de
> 250 empleados **y** menos de USD 10 millones de ingresos anuales, y para uso educativo o personal.
> Si su institución supera esos umbrales, necesita una suscripción pagada de Docker. El instalador le
> muestra este aviso y le pide aceptarlo antes de instalar Docker Desktop.

Nada de lo que BK-LabStock instala se desinstala automáticamente después (Docker, WSL2, etc. pueden
estar siendo usados por otros programas).

## 2. Descarga y verificación del instalador

Descargue el archivo para su sistema desde la página de *Releases* del repositorio:

| Sistema | Archivo |
|---|---|
| Windows 11/10 x64 | `BK-LabStock-Setup-v1.4.0-Windows-x64.exe` |
| Ubuntu / Debian | `BK-LabStock-Setup-v1.4.0-Ubuntu-amd64.deb` |
| Fedora / RHEL / Rocky | `BK-LabStock-Setup-v1.4.0-Linux-x86_64.rpm` (no comprobado en esas distribuciones) |
| Cualquier Linux x86-64 | `BK-LabStock-Setup-v1.4.0-Linux-x86_64.sh` |
| Paquete sin conexión | `BK-LabStock-Offline-v1.4.0-x86_64.tar` (imágenes ya construidas) |

Cada versión incluye `SHA256SUMS.txt`. Para comprobar que el archivo no se dañó ni fue alterado:

- **Windows (PowerShell):** `Get-FileHash .\BK-LabStock-Setup-v1.4.0-Windows-x64.exe -Algorithm SHA256`
- **Linux:** `sha256sum -c SHA256SUMS.txt --ignore-missing`

El valor debe coincidir con el de `SHA256SUMS.txt`.

**Firma de código.** Mientras BKLAB no disponga de un certificado de firma de código, el instalador de
Windows **no está firmado** y Windows SmartScreen mostrará «Windows protegió su PC». Verifique el SHA-256,
pulse «Más información» y luego «Ejecutar de todas formas». No desactive SmartScreen, el antivirus ni el
firewall: no es necesario.

## 3. Instalación en Windows 11 Pro

1. Haga doble clic en `BK-LabStock-Setup-v1.4.0-Windows-x64.exe` y acepte el aviso de Control de cuentas
   de usuario (se necesitan permisos de administrador).
2. El programa de instalación copia **BK-LabStock Manager** en `C:\BKLab\BK-LabStock` y, al terminar,
   abre el asistente (sección 5).
3. Si falta WSL2, el asistente activa los componentes de Windows necesarios («Plataforma de máquina
   virtual» y «Subsistema de Windows para Linux») y le pide **reiniciar** (puede hacerlo desde el mismo
   aviso). Después del reinicio, al iniciar sesión el asistente se abre solo, **conserva las opciones que
   ya eligió** y le pide únicamente volver a escribir la contraseña del administrador (por seguridad no se
   guarda en disco). Pulse «Siguiente» hasta «Instalar»: instalará el paquete de WSL2 y continuará. Si el
   asistente no se abre solo, ábralo desde el menú Inicio: retomará igual. El reinicio se pide **una sola
   vez**; si WSL2 sigue sin funcionar después, se muestra el error real con los pasos manuales.

   ![Reanudación tras el reinicio](capturas/23_reanudacion_tras_reinicio.png)

4. Si falta Docker Desktop, el asistente muestra el aviso de licencia; al aceptarlo lo descarga, verifica
   su firma y lo instala. Docker Desktop puede tardar varios minutos en iniciar la primera vez.

Datos: `C:\BKLab\BK-LabStock-Datos` (configuración, respaldos, registros, certificados). La base de datos y
los documentos adjuntos viven en volúmenes de Docker propios de la instancia.

> **Importante en Windows:** Docker Desktop solo se inicia cuando un usuario inicia sesión en Windows.
> Por eso BK-LabStock **no estará disponible después de encender el equipo hasta que alguien inicie
> sesión**. Para un servidor que deba funcionar sin sesión iniciada, use Linux.

## 4. Instalación en Ubuntu 24.04

**Con el paquete .deb (recomendado):** haga doble clic en el archivo `.deb` (se abre el Centro de
aplicaciones) y pulse «Instalar», o en una terminal:

```bash
sudo apt install ./BK-LabStock-Setup-v1.4.0-Ubuntu-amd64.deb
```

Luego abra **BK-LabStock Manager** desde el menú de aplicaciones. La primera vez se abre el asistente.
Cuando una operación necesita permisos de administrador, Ubuntu muestra su ventana de autenticación
(la autorización se recuerda unos minutos).

**Con el instalador .sh (cualquier distribución x86-64):**

```bash
chmod +x BK-LabStock-Setup-v1.4.0-Linux-x86_64.sh
./BK-LabStock-Setup-v1.4.0-Linux-x86_64.sh
```

Programa: `/opt/bk-labstock`. Datos: `/var/opt/bk-labstock`. Se crea un servicio de systemd
`bk-labstock-<instancia>.service` para el inicio automático.

## 5. El asistente de instalación, paso a paso

La barra lateral muestra las 14 etapas. En todas hay botones **Siguiente**, **Atrás**, **Cancelar** y
**Ayuda** (explica la etapa). Nada se modifica en el equipo hasta pulsar **Instalar** en la etapa 11.

**1. Bienvenida.** Presenta el producto, la versión y lo que se hará. Permite elegir modo claro u oscuro.

![Bienvenida](capturas/01_bienvenida.png)

**2. Detección del sistema.** Detecta sistema operativo y versión, arquitectura, memoria, disco,
procesadores, permisos, virtualización, conexión a Internet, interfaces de red e IP, puertos, Docker,
Docker Compose, WSL2 (Windows) e instalaciones anteriores. Es una lectura real del equipo.

![Detección](capturas/02_deteccion.png)

**3. Requisitos.** Cada requisito aparece como *Disponible*, *Requiere instalación*, *Requiere
actualización*, *Requiere configuración*, *Requiere reinicio* o *No compatible*, con lo que hará el
instalador. Si algo es *No compatible*, no se puede continuar. En la captura, los puertos 8080/8443 ya
estaban ocupados (por otra instancia) y se encontraron instalaciones anteriores: el instalador **no las
sobrescribe**; para administrarlas se usa el Manager.

![Requisitos](capturas/03_requisitos.png)

**4. Tipo de instalación.**

| Tipo | Para qué |
|---|---|
| Rápida (recomendada) | Valores recomendados; accesible desde la red local; inicio automático. |
| Personalizada | Elegir carpetas, instancia, puertos, nombre del servidor, red, HTTPS, inicio automático y respaldos. |
| Servidor | Varios computadores acceden por navegador; ofrece abrir el firewall (con su autorización). |
| Local | Solo desde este computador (el puerto se publica únicamente en 127.0.0.1). |
| Demostración | Instancia `demo` con datos ficticios, otros puertos y volúmenes; separada de producción. |

![Tipo de instalación](capturas/04_tipo.png)

**5. Carpeta de destino.** Programa y datos se guardan por separado. Se valida que la ruta sea absoluta,
escribible, no sea una carpeta del sistema y tenga espacio suficiente.

![Carpetas](capturas/05_carpetas.png)

**6. Red.** Acceso local, por red local o por dominio; nombre del servidor; puertos HTTP/HTTPS
(«Comprobar y sugerir» propone puertos libres); HTTPS (sin HTTPS, certificado interno generado
automáticamente, o certificados de la institución); autorización para crear la regla de firewall;
inicio automático. La base de datos y Redis **nunca** se exponen a la red, y no se abre acceso desde
Internet.

![Red](capturas/06_red.png)

**7. Laboratorio.** Nombre del laboratorio e institución, país, idioma, zona horaria, monedas y formatos.
Valores recomendados para Chile: español, America/Santiago, CLP (más USD y EUR), DD-MM-AAAA y 24 horas.

![Laboratorio](capturas/07_laboratorio.png)

**8. Administrador.** Crea la cuenta con acceso total. **No existen contraseñas predeterminadas**: la
contraseña debe tener al menos 10 caracteres y no ser obvia. Las claves internas (base de datos, clave
secreta de Django) se generan al azar y se guardan en un archivo con permisos restringidos.

![Administrador](capturas/08_administrador.png)

**9. Almacenamiento.** Muestra dónde quedará cada cosa (configuración, respaldos, registros, certificados,
temporales, base de datos y adjuntos) y si se detectó un paquete sin conexión.

![Almacenamiento](capturas/09_almacenamiento.png)

**10. Respaldos.** Programa respaldos automáticos completos (base de datos + adjuntos): frecuencia, hora,
días de retención y, opcionalmente, una frase de cifrado (mínimo 16 caracteres; **si la pierde, el
respaldo cifrado no se puede recuperar**).

![Respaldos](capturas/10_respaldos.png)

**11. Resumen.** Revise todo antes de pulsar **Instalar**.

![Resumen](capturas/11_resumen.png)

**12. Instalación.** La barra de progreso avanza según las tareas reales (13 pasos). Se muestra el paso
actual, lo completado, lo pendiente y el registro técnico. Si algo falla, aparece el código de error,
el componente, la causa probable y la solución, con las opciones **Reintentar** (continúa desde lo ya
hecho), **Cancelar** o **Exportar registro**.

![Instalación](capturas/12_instalando.png)

**13. Verificación.** Antes de declarar el éxito se comprueba: servicios, backend, base de datos,
migraciones, API, usuario administrador, interfaz web, permisos de escritura, persistencia de datos y
acceso por red (o que **no** sea accesible desde la red, en instalación local).

![Verificación](capturas/13_verificacion.png)

**14. Finalización.** Muestra las direcciones de acceso y crea los accesos directos **Abrir BK-LabStock**,
**BK-LabStock Manager**, **Manual de usuario** y **Diagnóstico de BK-LabStock**.

![Final](capturas/14_final.png)

## 6. Primer acceso

Abra la dirección que mostró el asistente (por ejemplo `http://localhost:8080` en el mismo equipo o
`http://<IP-del-servidor>:8080` desde otro) e inicie sesión con el usuario administrador que creó. La
configuración inicial del laboratorio ya quedó hecha por el asistente; continúe con
[04_CONFIGURACION_INICIAL.md](../04_CONFIGURACION_INICIAL.md) para usuarios, ubicaciones y catálogo.

## 7. BK-LabStock Manager

El Manager es una aplicación de escritorio independiente: **funciona aunque BK-LabStock esté detenido o
dañado**. Si hay varias instancias, se elige arriba a la derecha. El indicador muestra *Funcionando*,
*Detenido*, *Con fallas* o *No responde*.

| Sección | Qué permite |
|---|---|
| Inicio | Versión, carpetas, último respaldo, última actualización, tiempo en funcionamiento, direcciones; Abrir, Iniciar, Detener y Reiniciar. |
| Diagnóstico | Estado detallado, uso de CPU/RAM por servicio, errores recientes; reparar; exportar informe (sin contraseñas ni claves). |
| Respaldos | Crear, verificar, restaurar, exportar, programar y ver el historial. |
| Actualizaciones | Buscar en GitHub Releases, ver novedades, actualizar (con respaldo y reversión) o actualizar desde una carpeta (sin conexión). |
| Mantenimiento | Reparar, reseteos niveles 1–4, desinstalar y política de reseteo. |
| Configuración | Puertos, red, nombre del servidor, HTTPS, inicio automático, firewall, certificado raíz. |
| Registros | Registros de instalación, operaciones y de cada servicio. |

![Manager — Inicio](capturas/15_manager_inicio.png)

![Manager — Diagnóstico](capturas/16_manager_diagnostico.png)

![Manager — modo oscuro](capturas/22_manager_inicio_oscuro.png)

## 8. Respaldos y restauración

![Manager — Respaldos](capturas/17_manager_respaldos.png)

- **Crear respaldo:** genera un archivo `.bklsbackup` con la base de datos (volcado lógico con
  `pg_dump`, no una copia de archivos internos), los documentos adjuntos y un manifiesto con versión,
  fecha y sumas SHA-256. El respaldo se **verifica** al terminar. Puede cifrarse con AES-256-GCM.
- **Verificar:** recalcula las sumas y, si es cifrado, comprueba la frase.
- **Restaurar:** antes de restaurar se crea automáticamente un **respaldo de seguridad** del estado
  actual; si la restauración falla, se puede volver a él.
- **Programar:** diario o semanal, a la hora elegida, con retención en días.
- **Exportar:** copia el archivo a otra carpeta o disco.

Guarde copias fuera del equipo (disco externo o carpeta de red). Un respaldo solo en el mismo disco no
protege ante la falla de ese disco.

## 9. Actualizaciones

![Manager — Actualizaciones](capturas/18_manager_actualizaciones.png)

**Buscar actualizaciones** consulta las versiones publicadas en GitHub Releases y muestra la versión
instalada, la disponible y las novedades. Al actualizar:

1. Se comprueba la compatibilidad y el espacio.
2. Se crea un **respaldo verificado** (si falla, la actualización no continúa).
3. Se descarga el paquete y se verifica con `SHA256SUMS.txt` (y su firma Ed25519, si la versión la trae).
4. Se detienen los servicios, se reemplaza **solo el programa** (nunca los datos) y se aplican las migraciones.
5. Se verifica el funcionamiento, incluida la versión informada por la aplicación.
6. Si algo falla, se **revierte automáticamente** a la versión anterior y se restaura el respaldo.

Sin Internet: copie la carpeta del programa de la nueva versión y use **Actualizar desde carpeta o paquete…**.

## 10. Reparación

**Mantenimiento → Reparar instalación** (o **Diagnóstico → Reparar problemas**) detecta y corrige, sin
borrar datos: archivos del programa faltantes o dañados, contenedores eliminados o detenidos, permisos del
archivo de configuración, migraciones pendientes, inicio automático y acceso web. Antes de cambiar algo
muestra qué encontró.

## 11. Reseteos

![Manager — Mantenimiento](capturas/19_manager_mantenimiento.png)

| Nivel | Qué hace | Qué conserva |
|---|---|---|
| 1 · Configuración del servidor | Puertos, red y HTTPS a valores recomendados. | Todos los datos y las claves. |
| 2 · Preferencias | Apariencia, terminología, vistas guardadas y tableros. | Todos los datos operacionales. |
| 3 · Datos seleccionados | Elimina los grupos que elija (inventario, movimientos, solicitudes, órdenes, proveedores, catálogo, usuarios no administradores, roles no del sistema, etc.). Antes analiza las dependencias e indica qué impide o qué arrastra cada selección. | Lo no seleccionado. |
| 4 · Restablecimiento de fábrica | Deja BK-LabStock como recién instalado. | Solo el respaldo previo. |

Protecciones de los niveles 2 a 4: permisos de administrador, **usuario y contraseña de un administrador
de BK-LabStock**, lista clara de lo afectado, **respaldo previo obligatorio y verificado** (si falla, la
operación no continúa), confirmación escrita y registro en `logs/operaciones.log`. El nivel 4 exige
escribir exactamente **RESETEAR BK-LABSTOCK**. Los respaldos previos se guardan en
`<datos>/safety-backups/<instancia>`, fuera de lo que se elimina.

**Política de reseteo:** en producción se puede desactivar el reseteo selectivo o de fábrica.

## 12. Desinstalación

**Mantenimiento → Desinstalar** ofrece tres modos:

1. **Conservando datos (predeterminado):** elimina el programa, contenedores, accesos directos e inicio
   automático; **conserva** base de datos, adjuntos, respaldos y configuración. Una nueva instalación
   con la misma instancia recupera todo.
2. **Completa:** además elimina los datos de la instancia, solo si marca «eliminar datos» y escribe
   **ELIMINAR TODOS LOS DATOS**. Se crea antes un respaldo de seguridad.
3. **Con respaldo:** crea y verifica un respaldo en la carpeta que elija (por ejemplo un disco externo)
   y luego desinstala.

Nunca se eliminan Docker, WSL2, Python, PostgreSQL ni otras dependencias compartidas, ni contenedores,
imágenes o volúmenes de otros programas: solo se tocan los recursos con el nombre de la instancia
(`bklabstock-<instancia>`).

En Windows, «Agregar o quitar programas» desinstala el Manager; antes use el Manager para desinstalar
las instancias si desea quitarlas.

## 13. Migración a otro equipo

1. En el equipo antiguo: **Respaldos → Crear respaldo** y **Exportar a otra carpeta…** (por ejemplo un disco externo).
2. En el equipo nuevo (Windows o Linux): instale BK-LabStock con el asistente.
3. **Respaldos → Restaurar desde archivo…** y elija el `.bklsbackup`.

El formato es el mismo en Windows y Linux, por lo que se puede migrar entre sistemas. La versión de
destino debe ser igual o más nueva que la del respaldo.

## 14. Acceso desde otros computadores

- Use la instalación **rápida**, **personalizada** con acceso por red o **servidor**.
- Desde otro computador de la red abra `http://<IP-del-servidor>:<puerto>` (el Manager muestra las
  direcciones).
- Si no responde, compruebe el firewall: **Configuración → Permitir en el firewall (red privada)** crea una regla
  solo para redes privadas o de dominio (en Windows) o con ufw/firewalld (en Linux).
- Con HTTPS interno, instale el certificado raíz en cada cliente: **Configuración → Exportar
  certificado raíz HTTPS para los clientes** y siga [05_CONFIGURACION_RED.md](../05_CONFIGURACION_RED.md).

## 15. Inicio automático

- **Linux:** servicio de systemd; BK-LabStock arranca al encender el equipo, sin iniciar sesión.
- **Windows:** tarea programada al iniciar sesión, y Docker Desktop configurado para iniciarse solo.
  **Limitación:** no está disponible antes de que un usuario inicie sesión en Windows.
- **macOS:** launchd (no publicado en esta versión).

Se activa o desactiva en **Configuración → Inicio automático**.

## 16. Varias instancias

Cada instancia (por ejemplo `produccion`, `pruebas`, `demo`) tiene su propia base de datos, volúmenes,
configuración, puertos y respaldos. Se crean con **+ Nueva instancia** en el Manager. Las operaciones
sobre una instancia nunca afectan a otra.

## 17. Instalación sin conexión

Copie en la misma carpeta que el instalador el archivo `BK-LabStock-Offline-v1.4.0-x86_64.tar` (y su
`.sha256`). El asistente lo detecta en la etapa 9, verifica su SHA-256 y carga las imágenes sin
descargar nada. Docker (o Docker Desktop en Windows) debe estar ya instalado en el equipo, porque sus
instaladores no se redistribuyen.

## 18. Solución de problemas

Cada error muestra un código `BKL-xxx`. Los más comunes:

| Código | Significado | Qué hacer |
|---|---|---|
| BKL-101 | Faltan permisos de administrador | Abra el Manager como administrador / acepte la ventana de autenticación. |
| BKL-103 | Virtualización deshabilitada | Actívela en el BIOS/UEFI (Intel VT-x / AMD-V). |
| BKL-110 | Docker no responde | Inicie Docker Desktop (Windows) o `sudo systemctl start docker` (Linux). |
| BKL-113 | Se requiere reiniciar | Reinicie; el asistente continuará solo. |
| BKL-120 | Puerto ocupado | Elija otro puerto (el asistente sugiere uno libre). |
| BKL-131 | Datos no válidos o datos huérfanos de una instalación anterior | Lea el detalle; para descartar datos huérfanos se exige confirmación escrita. |
| BKL-202 | El backend no respondió | Diagnóstico → Consultar registros; luego Reparar. |
| BKL-301 | Respaldo dañado | Use otro respaldo; verifique el disco. |
| BKL-312 | La actualización falló y se revirtió | Exporte el registro y repórtelo; los datos quedaron como estaban. |

La lista completa está en el [manual técnico](02_MANUAL_TECNICO.md#códigos-de-error). Para pedir ayuda,
use **Diagnóstico → Exportar informe**: el informe no contiene contraseñas ni claves.

## 19. Preguntas frecuentes

**¿Se pierden los datos al actualizar o reparar?** No. Solo se reemplaza el programa; los datos están en
volúmenes y carpetas separados, y antes de actualizar se crea un respaldo verificado.

**¿Puedo volver a ejecutar el instalador?** Sí. Si detecta una instalación existente no la sobrescribe:
abre el Manager. El proceso de instalación también es reanudable.

**¿Dónde están las contraseñas internas?** En `config/.env` de la instancia, con permisos restringidos.
No se muestran en pantalla ni en los registros.

**¿BK-LabStock queda expuesto a Internet?** No. Solo se publica el puerto web en la red local (o solo en
el propio equipo, en instalación local). La base de datos y Redis no se publican.

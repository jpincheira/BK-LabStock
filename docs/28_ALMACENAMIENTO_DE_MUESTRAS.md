# 28. Almacenamiento y trazabilidad de muestras (1.6.0; importación desde el CSV del extractor en 1.8.0; selección gráfica en 1.9.0)

Módulo integrado en BK-LabStock (misma base de datos, mismos usuarios, permisos, secciones, auditoría,
respaldos y apariencia) para registrar **dónde está físicamente cada muestra biológica**: sede, piso,
equipo, compartimento, rack y posición. Las muestras son registros propios del módulo: **no son productos,
lotes ni existencias** y no afectan el inventario de reactivos.

La tarea principal es simple: el operador elige un rack, escanea las muestras una tras otra y el sistema
asigna cada posición; después, cualquier persona autorizada escanea o escribe el código de una muestra y ve
de inmediato su ubicación exacta, con la posición resaltada en la cuadrícula del rack.

Menú **Almacenamiento de muestras**:

| Pantalla | Para qué | Permiso |
|---|---|---|
| Panel de muestras | Ocupación, alertas, por vencer, sesiones recientes | `samples.view` |
| Almacenar muestras | Escaneo continuo en un rack | `samples.store` |
| Buscar muestras | Ubicación por código; búsqueda múltiple | `samples.search` |
| Racks | Lista, detalle y administración de racks | `samples.locations_view` |
| Diseñador de racks / Plantillas | Formatos reutilizables de racks | `samples.templates_manage` / `samples.locations_view` |
| Movimientos de muestras | Traslados e historial | `samples.move` / `samples.audit` |
| Retiros y devoluciones | Salidas temporales | `samples.withdraw`, `samples.return` |
| Conservación y descarte | Plazos, retenciones y eliminación | `samples.search`, `samples.retention_manage`, `samples.discard` |
| Informes y etiquetas | Exportaciones, etiquetas, importación | `samples.export` |
| Configuración de muestras | Parámetros y catálogos | `samples.configure` |

## 28.1 Configuración inicial

1. **Configuración de muestras → General.** Revise:
   - **Módulo activo.** Si se desactiva, el menú se oculta y la API del módulo responde «módulo
     desactivado» (403). Los datos se conservan. La pantalla de configuración sigue visible para reactivarlo.
   - **Identificador de los racks:** formato de fecha, sección por nombre o código, dígitos del
     correlativo, separador, prefijo y sufijo. La vista previa muestra el resultado, por ejemplo
     `13/12/2026 Bioquímica 001`.
   - **Escaneo:** estrategia de llenado predeterminada, largo mínimo y máximo del código, formato opcional
     (expresión regular), ventana de lectura repetida (segundos), liberación del rack por inactividad
     (minutos) y confirmación sonora.
   - **Alertas:** umbrales de ocupación (por omisión 80, 90 y 95 %) y días de aviso antes del descarte.
2. **Tipos de muestra** y **Tipos de recipiente:** catálogos editables (vienen precargados: suero, plasma,
   sangre total, orina, LCR, ADN/ARN, alícuota…; microtubos de 0,5, 1,5 y 2 mL, crioviales, tubos de 3,5 y
   5 mL). Un tipo de muestra puede indicar el rango de temperatura que requiere.
3. **Políticas de conservación:** plazo en días (vacío = indefinido), aviso anticipado y criterios
   opcionales (tipo de muestra, sección, recipiente, temperatura). Se aplica la política **más específica**
   (la que cumple más criterios). **Ninguna muestra se elimina automáticamente.**

Todos los cambios de configuración quedan en la auditoría.

## 28.2 Equipos y ubicaciones

> **Desde la versión 1.7.0** los equipos se llaman **unidades de almacenamiento** y se administran, junto con
> la infraestructura y los compartimentos, en **Organización del laboratorio**
> ([capítulo 29](29_ORGANIZACION_DEL_LABORATORIO.md)). Son los mismos registros que usa el inventario de
> reactivos. La pantalla «Equipos y ubicaciones» ya no está en este menú; la cuadrícula del rack se abre desde
> **Racks**. Lo descrito a continuación sigue vigente, con esos nombres.

La jerarquía es flexible; ningún nivel intermedio es obligatorio:

```
Sede → Edificio → Piso → Sección o área → Sala → Equipo → Compartimento / estante / cajón / bandeja
     → (subdivisiones) → Rack → Posición
```

- **Nivel (sede, piso, área…):** botón **+ Nivel**. Cada nivel puede depender de otro.
- **Equipo:** congelador, refrigerador, ultracongelador, estante, gabinete, contenedor criogénico u otro.
  Datos: código único, nombre, fabricante, modelo, número de serie, ubicación, sección, temperatura nominal
  (texto libre: «Ambiente», «4 °C», «−20 °C»…), mínima y máxima permitidas y estado operativo (operativo,
  en mantención, fuera de servicio, dado de baja). Un equipo que no está operativo no acepta muestras.
- **División interna:** compartimentos, estantes, cajones, bandejas o subdivisiones de otra división. Puede
  tener temperatura propia; si no, hereda la del equipo.

> La temperatura que muestra el sistema es la **temperatura nominal configurada**, no una medición de sensor.

La pantalla muestra el árbol a la izquierda y, a la derecha, tarjetas de equipos con su ocupación, o la
ficha del equipo o compartimento seleccionado con sus racks. Al elegir un rack se abre su cuadrícula.

## 28.3 Plantillas y diseñador de racks

Una **plantilla** describe un formato de rack reutilizable; un **rack** es el objeto físico. Al crear un
rack se copia la configuración de la versión vigente de la plantilla: **modificar una plantilla no altera
los racks ya creados** (cada cambio crea una versión nueva; **Plantillas → Versiones** muestra cuántos racks
usan cada una).

**Diseñador de racks:** nombre, tipo de rack y de recipiente, filas y columnas (hasta 60 × 60), forma de las
posiciones (circular, cuadrada, rectangular), orientación, medidas opcionales, color, y:

| Nomenclatura | Ejemplo |
|---|---|
| Filas alfabéticas y columnas numéricas | A1, A2, B1 |
| Filas y columnas numéricas | 1-1, 1-2 |
| Filas numéricas y columnas alfabéticas | 1A, 1B |
| Numeración secuencial | 001, 002, 003 |

Prefijos de fila y columna y separador opcionales. **Orden de llenado:** por filas, por columnas, inverso
de cada uno, o en zigzag por filas o por columnas. Haga clic en una posición de la vista previa para
**deshabilitarla** (queda con una X y no se usa). La vista previa muestra capacidad física, posiciones
útiles, la primera y la última posición y el número de orden de cada una.

Vienen cuatro plantillas: «Microtubos 1,5 mL — 9 × 9», «Microtubos 1,5 mL — 8 × 12»,
«Microtubos 0,5 mL — 10 × 10» y «Tubos 3,5 mL — 6 × 8».

## 28.4 Racks

En **Editar datos** puede cambiar el nombre generado sin alterar el código de barras.
**Eliminar rack** exige confirmar el código y descarta las muestras del rack. Se conserva el historial.
Finalice la sesión y resuelva las reservas de devolución y retenciones antes de eliminarlo.
Para guardar dos tubos, escanee el mismo código dos veces y pulse **Guardar otro tubo** en el aviso.
Cada tubo ocupa una posición distinta. El CSV sigue validando códigos duplicados.

**Nuevo rack:** sección propietaria, plantilla, tipo de recipiente (opcional), temperatura propia
(opcional; si no, se hereda), equipo y compartimento. Antes de crear se muestra el identificador que se
asignará.

**Identificador:** `FECHA SECCIÓN CORRELATIVO`, por ejemplo `13/12/2026 Bioquímica 001`.

- La fecha es la del día en la **zona horaria configurada** en BK-LabStock (no la del navegador).
- El correlativo es por sección y por día, se asigna en una transacción con bloqueo (dos personas que
  crean racks al mismo tiempo nunca obtienen el mismo número) y **nunca se reutiliza**, aunque el rack
  se archive.
- El **código de barras** del rack es independiente y sin espacios, p. ej. `R-BQ-20261213-001`. Se imprime
  en la etiqueta del rack (QR y Code 128) y puede escanearse en cualquier selector de rack.
- La **sección propietaria** puede ser distinta de la sección donde está físicamente el equipo.

**Estados:** vacío, parcialmente ocupado, completo (se calculan) y cerrado, en traslado, fuera de servicio,
archivado (se asignan). Solo se puede archivar un rack vacío.

**Detalle del rack:** cuadrícula, resumen (capacidad, ocupadas, disponibles, reservadas y bloqueadas,
próxima posición), ubicación completa y acciones: **Almacenar muestras aquí**, **Trasladar rack**,
**Estado**, **Editar datos**, **Geometría**, **Etiqueta**, **Mapa PDF**, **Contenido (Excel)** e
**Historial**.

**Cuadrícula** (abstracta; funciona en modo claro y oscuro):

| Color | Significado |
|---|---|
| Azul | Ocupada |
| Gris claro | Disponible |
| Verde claro con flecha | Próxima posición |
| Verde intenso | Seleccionada o resaltada |
| Amarillo con «R» | Reservada (p. ej. para la devolución de una muestra retirada) |
| Gris oscuro con X | Bloqueada o deshabilitada |
| Borde rojo | Muestra con plazo de conservación cumplido |

Vistas **Compacta**, **Con códigos** y **Tabla**; ampliación (−/+) que se recuerda; **Mostrar recorrido**
numera el orden de llenado. Al pasar el puntero se ve la posición, el código y la fecha. Al hacer clic en
una posición se abre su ficha: datos de la muestra, historial, y bloquear, reservar o liberar la posición.

**Trasladar rack:** cambia el equipo o compartimento; **todas las muestras del rack cambian de ubicación
automáticamente** (la ubicación de cada muestra se deriva del rack) y cada una registra el traslado en su
historial. Si la temperatura del destino no es compatible con las muestras, el sistema pide confirmar.

**Geometría:** cambiar filas, columnas o posiciones deshabilitadas exige revisar el plan (qué posiciones se
agregan o se quitan), un motivo y confirmar. No se permite si alguna posición ocupada o reservada
desaparecería ni con una sesión de almacenamiento activa.

## 28.5 Almacenar muestras por escaneo

1. **Almacenar muestras.** Si tiene una sesión abierta aparece **Continuar sesión**.
2. Elija el rack: escanee su código de barras, búsquelo en la lista (solo racks que aceptan muestras) o
   pulse **Crear un rack nuevo**.
3. **Verifique** el rack: identificador, ubicación, temperatura, capacidad, ocupadas, disponibles y próxima
   posición. Si el rack no tiene ubicación, asígnela ahí mismo. Elija los datos predeterminados de la
   sesión (tipo de muestra, recipiente, sección) y la estrategia de llenado. Pulse **Iniciar almacenamiento**.
4. Escanee las muestras una tras otra. El cursor queda siempre en el campo de lectura. Cada lectura:
   - se guarda **en el servidor de inmediato** (si se cierra el navegador no se pierde nada);
   - muestra el resultado en grande: código → posición, y la siguiente posición;
   - aparece en **Lecturas recientes** y en la cuadrícula.
5. **Finalizar almacenamiento** muestra el resumen: rack, ubicación, total, primera y última posición,
   rechazadas, usuario, inicio y término, y permite **Almacenar en otro rack** o **Continuar en este rack**.

**Estrategias de llenado**

- **Secuencial continuo** (por omisión): sigue el orden de llenado desde la última posición usada y **nunca
  retrocede**, aunque se libere una posición anterior. Al llegar al final informa «el recorrido terminó»
  (distinto de «rack completo» si quedan espacios libres) y ofrece reutilizar espacios, elegir una posición
  libre, cambiar de rack o finalizar.
- **Reutilizar espacios libres:** usa la primera posición libre según el orden de llenado.
- **Elegir posición manualmente:** haga clic en una posición disponible; la próxima lectura irá ahí.

**Ejemplo.** Rack 8 × 12, llenado por filas: la primera muestra va a A1; después de 24 muestras (A1…B12)
la siguiente va a C1. Si se continúa el rack días después, la primera muestra nueva va a la posición
siguiente a la última usada (C1…C5), y al buscar `3213435` el sistema muestra «Congelador 01 · Cajón 02 ·
Rack 13/12/2026 Bioquímica 001 · Posición C5».

**Lecturas que NO avanzan la posición**

| Caso | Qué muestra |
|---|---|
| Misma lectura dentro de la ventana configurada | «Lectura repetida», sin registrar nada |
| Muestra ya almacenada | Su ubicación actual, con **Omitir lectura**, **Consultar muestra**, **Trasladar muestra** y **Registrar una nueva alícuota** |
| Muestra retirada | Indica que debe devolverse desde «Retiros y devoluciones» |
| Código inválido (largo, formato, caracteres) | El motivo |
| Código de un rack escaneado por error | Aviso de que es un rack |
| Rack cerrado, fuera de servicio, en traslado o en un equipo no operativo | El motivo |
| Temperatura o recipiente incompatibles | El motivo |

**Conexión inestable.** Si el servidor no responde, la lectura queda **pendiente de confirmación** (se ve
aparte, con un reloj) y se reintenta sola cada 3 segundos con el mismo identificador; el servidor no la
duplica. Una lectura pendiente **no se muestra como registrada**.

**Un rack, una sesión.** Mientras alguien almacena en un rack, el rack queda bloqueado para otras sesiones.
Si esa sesión queda inactiva más del tiempo configurado, otro usuario puede **tomar el rack**; un usuario
con `samples.configure` puede tomarlo en cualquier momento. La toma queda auditada.

**Alícuotas.** Pulse **Registrar una nueva alícuota** sobre una muestra ya almacenada y escanee el código
**propio** de la alícuota: queda vinculada a la muestra original.

## 28.5 bis Almacenar muestras desde el CSV de un equipo de extracción (1.8.0)

Dentro de una sesión de almacenamiento hay dos modalidades: **Escanear muestras** (la de siempre) e
**Importar desde CSV**. La segunda es un **escaneo masivo virtual**: en lugar de leer cada tubo con la pistola,
BK-LabStock toma los códigos del CSV que exporta el extractor y los entrega, uno tras otro, al **mismo motor**
del escaneo individual. El resultado es exactamente el que se obtendría escaneando cada tubo en el orden del
extractor. No hay un módulo nuevo en el menú: todo ocurre en **Almacenar muestras**.

**Paso a paso**

1. **Exporte el CSV** desde el software del extractor (por ejemplo `2026-12-14 STI - 1.csv`). No lo edite: se
   usa tal como sale del equipo.
2. En BK-LabStock abra **Almacenar muestras** y **seleccione el rack** (escaneando su código o desde la lista),
   o cree uno nuevo.
3. **Verifique la ubicación** y configure la sesión como siempre: tipo de muestra, recipiente, sección,
   fecha, política de conservación, observaciones comunes y estrategia de llenado. Estos datos se aplican a
   todas las muestras, escaneadas o importadas. Pulse **Iniciar almacenamiento**.
4. Elija **Importar desde CSV** (botón junto a «Escanear muestras»).
5. **Cargue el archivo** con **Seleccionar archivo CSV**. Si el formato es el del extractor de referencia, las
   columnas se reconocen solas; si es de otro equipo, indique qué columna tiene el **código de muestra** y cuál
   la **posición en el extractor**.
6. **Elija las muestras con el mouse (1.9.0).** Aparecen dos racks, uno al lado del otro (uno sobre otro en
   pantallas pequeñas): el **rack de origen — equipo de extracción**, con las muestras del archivo en sus
   posiciones originales (A1, B1 …), y el **rack de destino — almacenamiento**, con las posiciones propuestas.
   Al cargar el archivo quedan seleccionadas todas las muestras que se pueden almacenar. Vea
   [28.5 ter](#285-ter-seleccionar-muestras-en-el-rack-de-origen-190).
7. **Revise las posiciones propuestas.** El resumen indica archivo, muestras detectadas, seleccionadas, no
   seleccionadas, ya almacenadas, registros sin muestra, errores, capacidad disponible y faltante, primera y
   última posición propuesta y la próxima posición disponible. En el rack de destino las posiciones propuestas
   aparecen en violeta con línea discontinua y su número de orden, junto a las ocupadas, libres, bloqueadas y
   reservadas. Al pasar el cursor sobre una muestra del extractor se destaca su posición propuesta; al pulsar una
   posición propuesta se destaca la muestra en el extractor. **La vista previa no guarda nada.** La tabla
   *N.º · Código · Posición extractor · Posición destino · Estado* sigue disponible con el botón **Tabla**.
8. **Confirme** con **Almacenar N muestras** (N es la cantidad seleccionada). Se almacenan **todas las
   seleccionadas o ninguna**. El resumen indica muestras almacenadas, no seleccionadas, registros sin muestra,
   primera, última y próxima posición.
9. **Continúe escaneando**, importe otro CSV o **finalice** la sesión. Puede alternar entre ambas modalidades
   cuantas veces quiera; el cursor y los contadores de la sesión siguen siendo uno solo.

**Continuar una selección en otro rack (1.9.1)**

Cuando el destino tiene menos espacio, confirme el primer grupo y pulse **Continuar con las pendientes en otro rack**.
La sesión anterior se cierra y puede escoger o crear el siguiente rack. Revise los datos de la sesión nueva y las
posiciones propuestas. Cada rack se confirma por separado. Una muestra ya almacenada sigue protegida de duplicados.
Si vuelve a cargar el archivo en la misma pestaña, con el mismo usuario y columnas, se recuperan las filas
pendientes que siguen disponibles. La pestaña solo recuerda números de fila y una clave opaca. Al cerrar la pestaña
se pierde esa ayuda. Para cambiar la selección use el ratón antes de confirmar.

**El orden del CSV y el orden del rack son independientes**

- El sistema **ordena las muestras por columnas del extractor**, de arriba hacia abajo: A1, B1, C1 … H1, A2, B2
  … H12, con orden numérico natural (1, 2 … 10, 11, 12). No importa en qué orden vengan las filas del archivo,
  ni si faltan posiciones, ni si el extractor tiene 96 posiciones u otro número.
- La posición del extractor **solo decide el orden** en que se entregan los códigos. **Nunca es la posición
  de destino**: la posición A1 del extractor no va obligatoriamente a A1 del rack.
- El destino lo decide el rack, como al escanear: su geometría, su **orden de llenado** (por filas, por
  columnas, inversos o en zigzag), la estrategia de la sesión (secuencial continuo o reutilización de
  espacios), el cursor, la posición elegida manualmente (se usa para la primera muestra) y las posiciones
  ocupadas, bloqueadas, reservadas o deshabilitadas. Importar un CSV no cambia nada de esto.

Ejemplo: rack 8 × 12 llenado **por filas**, vacío. La muestra de A1 del extractor va a A1; la de B1 a A2; la de
C1 a A3 … la de H1 a A8 y la de A2 a A9. Si el rack se llena **por columnas** y ya tiene A1 a D1 ocupadas, la de
A1 del extractor va a E1, la de B1 a F1 … la de E1 a A2.

**Registros sin muestra.** Los registros con `No Sample` (en mayúsculas o minúsculas), vacíos o con solo
espacios se omiten: no crean muestras, no consumen posiciones, no avanzan el cursor y no son errores. La
siguiente muestra válida ocupa la siguiente posición disponible, sin dejar huecos. El resumen solo informa
cuántos hubo.

**Las anotaciones del extractor se ignoran.** Columnas como `General:Sample Prep Notes` (por ejemplo
`5115_202612140945 Failed R04`) no se leen ni se guardan. No generan advertencias, confirmaciones,
justificaciones, autorizaciones ni cambios de estado: la evaluación de la extracción se hace fuera de
BK-LabStock, que solo registra dónde queda físicamente cada muestra. Tampoco se usa `General:Sample ID`
(contiene coordenadas, no el código).

**Errores que sí se informan** (por registro, con su motivo): código con formato o largo inválido, código
repetido en el archivo, coordenada del extractor malformada o repetida, muestra ya almacenada (se indica dónde),
muestra retirada temporalmente, sección sin acceso, temperatura o recipiente incompatibles, rack cerrado o
unidad no operativa. Desde 1.9.0 los registros con coordenada malformada o repetida, o con un código repetido,
aparecen en el apartado **Incidencias** y no se seleccionan (no bloquean al resto); las muestras ya almacenadas
aparecen en azul y tampoco se seleccionan. Si una muestra seleccionada tiene un error, no se almacena nada; use
**Quitar estas de la selección** para dejarla fuera. Una muestra **registrada sin ubicación** se ubica (no se duplica). Nunca se
sobrescriben registros, se crean alícuotas ni se trasladan muestras desde otros racks.

**Capacidad.** Se compara con las posiciones **realmente alcanzables** según el cursor, la estrategia y las
restricciones del rack, no solo con los espacios libres. Si no alcanza, la vista previa muestra muestras
detectadas, posiciones utilizables y faltantes, y ofrece finalizar para **elegir o crear otro rack** o
**almacenar aquí solo las primeras N** (las demás quedan para otro rack; al cargar el mismo archivo en el rack
siguiente, las ya almacenadas aparecen en azul y no se seleccionan). Las muestras que no caben se marcan en el
rack de origen como **sin capacidad** (ámbar). También puede quitar muestras de la selección hasta que quepan.
Nunca se crean racks ni se reparten muestras de forma automática.

**Seguridad del lote.** La confirmación vuelve a validar todo en el servidor, bajo el bloqueo del rack. Si el
rack cambió después de la vista previa (por ejemplo, alguien escaneó una muestra), no se almacena nada y se
recalculan las posiciones para revisarlas de nuevo. Un doble clic, un reintento o una reconexión no duplican el
lote (clave de idempotencia). El éxito solo se muestra cuando el servidor confirmó la transacción. Mientras el
lote se guarda, el escaneo y la finalización quedan deshabilitados.

**Trazabilidad.** Cada muestra importada tiene el mismo historial que una escaneada (rack, posición, sección,
ubicación, fecha, usuario y sesión) y además indica **Importación CSV**, el nombre del archivo, su posición en
el extractor y el identificador del lote. En **Lecturas recientes** se marcan con «CSV» y el resumen de la
sesión lista las importaciones. El archivo no se conserva.

## 28.5 ter Seleccionar muestras en el rack de origen (1.9.0)

Toda la selección se hace con el mouse, directamente sobre el rack de origen. No hay que digitar rangos,
posiciones ni códigos, ni mantener presionadas Ctrl o Shift.

| Gesto | Resultado |
|---|---|
| **Clic** sobre una muestra | La agrega a la selección o, si ya estaba, la quita. Las demás seleccionadas se conservan. |
| **Arrastre por recorrido** (modo *Recorrido*) | Presione sobre una muestra, recorra otras y suelte: se agregan todas las recorridas. Si comenzó sobre una muestra seleccionada, el gesto **quita** las recorridas. Pasar dos veces por la misma posición no la alterna. |
| **Arrastre rectangular** (modo *Rectángulo*) | Presione en una esquina (por ejemplo A1), arrastre hasta la opuesta (D3) y suelte: se agrega el bloque completo, sin borrar lo anterior. Si comenzó sobre una seleccionada, el bloque se quita. |
| **Clic en una etiqueta de fila o columna** | Selecciona todas las muestras disponibles de esa fila o columna; si ya estaban todas, las quita. |
| **Todas · Ninguna · Invertir** | Acciones de la barra sobre el rack. |
| **Compacta · Códigos** | Muestra el número de orden o el código de cada muestra. |

Puede soltar el botón fuera del rack: el gesto termina igual. **Escape** cancela el gesto en curso. Durante el
arrastre la selección cambia al instante (con un borde celeste en las posiciones recorridas) y el rack de
destino se recalcula **al soltar**. Mientras se recalcula, el botón **Almacenar** queda deshabilitado. Como
alternativa al mouse, las flechas recorren el rack y la barra espaciadora selecciona.

**Grupos discontinuos.** Por ejemplo, con un CSV de 96 muestras: **Ninguna**, arrastre sobre las muestras 1 a
10, luego sobre la 40 a la 49: quedan **20 seleccionadas** y el destino propone solo 20 posiciones, seguidas,
sin huecos por las no seleccionadas.

**El orden de los clics no cuenta.** Las muestras se almacenan siempre en el orden del extractor (A1, B1 … H1,
A2 …), aunque se hayan elegido primero las 40–49 y después las 1–10: el orden de almacenamiento será 1 … 10,
40 … 49. Lo garantiza el servidor.

**Estados de cada posición** (cada uno con un indicador además del color, en modo claro y oscuro):

| Estado | Aspecto |
|---|---|
| Seleccionada | Verde con ✓ |
| No seleccionada | Gris neutro |
| Ya almacenada | Azul con icono de archivo (indica dónde está) |
| Inválida | Rojo con ⚠ |
| Sin capacidad | Ámbar con reloj |
| Sin muestra / vacía | Contorno tenue |

El número de orden de cada muestra (su lugar en el recorrido del extractor) se ve siempre, esté seleccionada o
no. El tooltip indica la posición original, el código, el número de orden y, si está seleccionada, su posición
propuesta. La geometría del rack de origen se deduce del archivo: la menor placa estándar que contiene todas sus
coordenadas (24, 48, 96, 384 …); si ninguna, las dimensiones mínimas que las abarcan.

**Muestras no seleccionadas.** No son errores: siguen visibles y pueden reincorporarse en cualquier momento
antes de confirmar. Para almacenarlas después en otro rack, finalice la sesión, elija el otro rack y cargue el
mismo archivo: las ya almacenadas aparecen en azul y quedan fuera.

## 28.6 Buscar y localizar una muestra

**Buscar muestras:** escanee o escriba el código (o el código LIS, o el identificador interno) y pulse
Enter. Si existe, muestra en grande el equipo, la temperatura, el compartimento, el rack y la **posición**,
además del tipo, la fecha de almacenamiento, el estado, las alícuotas y el historial. **Ver ubicación**
abre el rack con la posición **resaltada** en la cuadrícula y muestra la ruta física completa. Si no existe con el código exacto, propone coincidencias parciales. Una muestra retirada o
descartada muestra su última ubicación conocida.

**Búsqueda avanzada:** por tipo, sección, equipo, rack, estado, recipiente y rango de fechas.

**Búsqueda múltiple (lista de recuperación):** pegue o escanee varios códigos y pulse **Generar lista de
recuperación**. El resultado se agrupa por equipo, compartimento y rack (para abrir cada equipo una sola
vez), indica los códigos no encontrados y los que no están almacenados, y se exporta a PDF, Excel o CSV.

## 28.7 Traslados, retiros y devoluciones

- **Trasladar una muestra** (*Movimientos de muestras*): escanee la muestra, elija el rack de destino y,
  si quiere, la posición en la cuadrícula (si no, la próxima disponible), e indique el motivo. El traslado es
  atómico: o se completa entero o no cambia nada.
- **Retirar** (*Retiros y devoluciones*): motivo, destino opcional y **Reservar la posición original** (la
  posición queda en amarillo y no se ocupa con otra muestra).
- **Devolver:** a la posición original, o a otro rack (próxima posición o una posición elegida). Si se
  devuelve a otro lugar, la reserva original se libera.

Todo queda en el historial de la muestra, que es **inmutable** (la base de datos rechaza modificarlo o
borrarlo) y también en la auditoría general.

## 28.8 Conservación y descarte

- **Por vencer y vencidas:** muestras cuya fecha de eliminación programada llega en los próximos N días (o
  ya pasó). Seleccione y use **Extender conservación** (nueva fecha o indefinida, con justificación),
  **Retener** (bloquea el descarte; p. ej. por investigación o requerimiento legal), **Liberar retención** o
  **Descartar**.
- **Descartar por código** y **Descartar contenido de un rack**. El descarte exige el permiso
  `samples.discard`, motivo, método opcional y escribir DESCARTAR. Si el contenido cambió mientras se
  preparaba, el sistema lo rechaza. El descarte libera las posiciones y conserva todo el historial.
- **Descartes registrados:** quién, cuándo, cuántas, motivo y método.

## 28.9 Informes, etiquetas e importación

- **Exportaciones (Excel, CSV o PDF):** inventario de muestras, ocupación por equipo y sección, contenido de
  un rack y **mapa del rack** (PDF con la cuadrícula en colores, o Excel), lista de recuperación, historial
  de movimientos y muestras por vencer.
- **Etiquetas PDF (QR y Code 128)** de racks (identificador, recipiente, «N filas × M columnas», fecha,
  sección, código y, opcionalmente, la ubicación), muestras y alícuotas (por código), equipos,
  compartimentos y niveles. Tamaño, copias y hoja carta configurables.
- **Importación masiva** (*Administración → Importación masiva → Muestras*; requiere `imports.run` y
  `samples.register`): código, código LIS, muestra original, tipo, recipiente, fecha, sección, equipo,
  compartimento, rack (identificador o código de barras), fila y columna o posición, volumen y
  observaciones. La vista previa detecta códigos duplicados (en el sistema y en el archivo), racks
  inexistentes, posiciones inválidas, ocupadas, bloqueadas, reservadas o repetidas en el archivo, conflictos
  de ubicación y recipiente o temperatura incompatibles. Nada se guarda hasta confirmar.
- **Importador general frente a CSV del extractor.** El importador general registra muestras (por ejemplo,
  históricas) con todos sus datos **y la posición que usted indica**. La importación desde el CSV del extractor
  (28.5 bis) solo lee códigos y su orden en el extractor, y **asigna las posiciones** siguientes del rack de la
  sesión, como un escaneo. No requiere plantilla ni el permiso `imports.run`, solo `samples.store`.

## 28.10 Permisos

| Permiso | Permite |
|---|---|
| `samples.view` | Ver el módulo y su panel |
| `samples.search` | Buscar muestras y ver su ubicación |
| `samples.locations_view` | Ver equipos, ubicaciones, racks y plantillas |
| `samples.register` | Registrar o corregir datos de muestras e importarlas |
| `samples.store` | Almacenar muestras por escaneo |
| `samples.racks_create` | Crear racks |
| `samples.templates_manage` | Crear y modificar plantillas |
| `samples.equipment_manage` | Administrar equipos, divisiones y niveles |
| `samples.locations_manage` | Editar racks, estados, posiciones y geometría |
| `samples.move` / `samples.racks_move` | Trasladar muestras / racks |
| `samples.withdraw` / `samples.return` | Retirar / devolver |
| `samples.discard` | Descartar |
| `samples.retention_manage` | Políticas, extensiones y retenciones |
| `samples.export` | Exportar e imprimir etiquetas |
| `samples.audit` | Ver historiales |
| `samples.configure` | Configurar el módulo y tomar racks bloqueados |

Roles predeterminados: el **operador** puede ver, buscar, almacenar, crear racks, trasladar, retirar y
devolver; el **supervisor** además traslada racks, administra ubicaciones, conservación y descarte,
exporta y ve historiales; el **administrador de inventario** tiene todo salvo descartar y configurar; el
**auditor** solo consulta, exporta y ve historiales. La **restricción por sección** se aplica: un usuario
ve los racks y muestras de sus secciones (por sección propietaria o por la sección del equipo donde están).

## 28.11 Integración con LIS (API)

Preparada para integrarse con un LIS mediante la API REST y tokens (capítulo 19). Para el piloto HL7 por archivos, consulte [el capítulo 31](31_OPERACIONES_E_INTEGRACIONES.md). Endpoints principales (todos bajo `/api/samples/`):

| Método y ruta | Permiso | Uso |
|---|---|---|
| `GET items/lookup/?code=` | `samples.search` | Ubicación actual exacta de una muestra (404 con coincidencias parciales si no existe) |
| `GET items/?q=&status=&rack=…` | `samples.search` | Búsqueda |
| `POST items/` | `samples.register` | Registrar una muestra sin almacenarla |
| `POST items/retrieval/` | `samples.search` | Lista de recuperación de varios códigos |
| `GET items/{id}/history/` | `samples.audit` | Historial |
| `POST sessions/` · `POST sessions/{id}/scan/` · `POST sessions/{id}/finish/` | `samples.store` | Almacenar por escaneo (idempotente con `client_id`) |
| `GET racks/` · `GET racks/{id}/grid/` · `GET racks/by_code/?code=` | `samples.locations_view` | Racks y cuadrícula |
| `POST items/{id}/move/` · `withdraw/` · `return/` | `samples.move` · `withdraw` · `return` | Movimientos |
| `GET dashboard/` · `GET export/{inventory,rack,map,occupancy}/` | `samples.view` · `samples.export` | Indicadores y archivos |

Ejemplo:

```bash
curl -H "Authorization: Bearer lsk_XXXX" "https://inventario.bklab.test/api/samples/items/lookup/?code=3213435"
```

## 28.12 Notas técnicas

- Aplicación Django `apps.samples`; tablas `samples_*` en la **misma base PostgreSQL**. Los respaldos y la
  restauración existentes las incluyen sin cambios.
- Migraciones `samples.0001`, `samples.0002` (catálogos iniciales, desencadenadores de inmutabilidad y de
  ciclos) y `accounts.0015` (permisos para los roles predeterminados). No modifican ni eliminan tablas
  existentes; son compatibles con instalaciones 1.5.0.
- Integridad garantizada en la base de datos: una muestra por posición y una posición por muestra; código
  repetido solo con confirmación explícita; una sesión activa por rack; correlativo único por sección y día;
  historial, lecturas, movimientos de racks, descartes y versiones de plantillas inmutables; jerarquías sin
  ciclos.
- Concurrencia: bloqueo de fila del rack y de la sesión en cada lectura, secuencia con bloqueo para los
  correlativos, `client_id` único por sesión para reintentos.
- Sin dependencias nuevas. Pruebas: `backend/tests/test_samples.py` y el recorrido de navegador
  `e2e/samples.mjs` (`e2e/run.sh samples`).
- **1.9.0 — selección gráfica.** `csv-preview` y `csv-commit` aceptan `selected` (lista JSON de filas del CSV):
  todo registro con muestra que no esté en ella queda excluido. Es un conjunto: el servidor ignora su orden y
  siempre procesa en el orden del extractor. La respuesta añade `catalog` (todos los registros, con `row`,
  `code`, `source_position`, `r`, `c`, `kind`, `seq`, `stored` y `stored_at`, independiente de la selección),
  `source_layout` (geometría deducida) y, en el resumen, `selected` y `unselected`. El `preview_id` se firma
  sobre la exclusión efectiva, de modo que cualquier cambio de selección exige una vista previa nueva. Sin
  `selected`, el comportamiento es el de 1.8.0. Sin migraciones.
- **1.8.0 — importación desde el CSV del extractor.** `services.store_read()` es el motor de una lectura,
  extraído de `services.scan()` sin cambiar su comportamiento; lo usan el escaneo y `csv_batch.run()`.
  `extractor.py` lee el archivo con el lector común (`core.importer.read_file`: «;» o «,», comillas, UTF-8 con
  o sin BOM, latin-1, 5 MB y 5000 filas) y ordena por columna y fila. La vista previa ejecuta el lote real y
  revierte la transacción; devuelve una firma HMAC del plan. La confirmación recalcula el plan bajo bloqueo y
  exige que la firma coincida. API: `POST /api/samples/sessions/{id}/csv-preview/` y `…/csv-commit/`
  (multipart: `file`, `mapping` JSON opcional `{code, position}`, `excluded` JSON con números de fila, `limit`
  opcional; la confirmación agrega `preview_id` e `idempotency_key`), permiso `samples.store`. Migración
  `samples.0004` (aditiva): tabla `samples_storageimportbatch` (lote, archivo, conteos, clave de idempotencia
  única por sesión) y en `samples_storagescanevent` los campos opcionales `batch` y `source_position`. Pruebas:
  `backend/tests/test_samples_csv.py` (con el fixture anonimizado `tests/fixtures/extractor_96.csv`),
  `frontend/src/test/samples-csv.test.tsx` y `e2e/samples-csv.mjs` (`e2e/run.sh samples-csv`).

## 28.13 Limitaciones conocidas

- La temperatura es nominal (configurada); no hay lectura de sensores.
- El perfil HL7 es local, solo para ensayos. La API REST admite tokens.
- La importación masiva de muestras exige además el permiso general `imports.run`.
- No se registran datos personales de pacientes; el módulo no los solicita.

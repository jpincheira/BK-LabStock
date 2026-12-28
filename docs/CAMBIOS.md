# Historial de cambios

## 2.0.3 — Almacenamiento de muestras

- Nombre editable y eliminación de racks con descarte auditado de su contenido.
- Confirmación de tubos adicionales con el mismo código al escanear. Las búsquedas y listas de recuperación muestran todas las posiciones.

## 2.0.2 — Importación del catálogo de reactivos

Las plantillas CSV y Excel incorporan **Descripción**, **Secciones** y **Ubicaciones**.
Use nombres o códigos separados por punto y coma. Escriba «Todas» para autorizar todas las secciones.
La primera ubicación queda como predeterminada y las demás se pueden editar en la ficha del producto.
Al actualizar, las celdas vacías de estas tres columnas conservan los datos anteriores. Las listas nuevas
reemplazan las existentes. La importación del catálogo no modifica las existencias.

## 2.0.1 — Actualización desde la versión de prueba 2.0.0

La versión de prueba y la publicación anterior compartían el número 2.0.0. El Manager podía informar que
la instalación ya estaba al día y Docker podía reutilizar las imágenes anteriores. La versión 2.0.1 utiliza
etiquetas nuevas para el servidor y la interfaz. Mantiene las funciones de la versión oficial 2.0.0.

En **BK-LabStock Manager → Actualizaciones**, seleccione la instancia correcta, busque actualizaciones y
pulse **Instalar actualización**. El Manager realiza un respaldo antes de aplicar los cambios.
Al terminar, recargue el navegador. Compruebe que **Acerca de** indique 2.0.1 y que, con permiso para
ver inventario, figure **Abastecimiento → Reposición interna**. El menú ya no incluye Gestión técnica.

## 2.0.0 — Abastecimiento interno, planificación y costos por examen

Esta entrega reúne las mejoras desarrolladas desde la versión 1.9.0.

- **Reposición interna.** Las bodegas centrales abastecen ubicaciones satélite por sección. Las reglas por producto generan solicitudes al bajar del mínimo y permiten preparar por lote, despachar y recibir cantidades parciales.
- **Avisos de abastecimiento.** Se reúnen los pendientes en un resumen diario por destinatario. Puede ajustar la hora de corte, los días, los canales y los eventos desde la pestaña Avisos.
- **Planificación de compras.** El mínimo manual se conserva. Los modos de sugerencias y automático usan el consumo satélite, el stock consolidado y el plazo del proveedor. La alerta amarilla comienza con cinco días de anticipación por defecto. La roja indica un déficit previsto.
- **Costos por examen.** Los usuarios autorizados pueden editar las fichas y consultar el historial de cambios. Se retira Gestión técnica del menú y se conservan los registros y referencias existentes.

**Actualización.** Haga un respaldo antes de actualizar. Las ubicaciones existentes conservan la función Independiente. Para iniciar la reposición, clasifique las unidades, revise los destinatarios y configure las reglas siguiendo el [capítulo 32](32_ABASTECIMIENTO.md).

### Piloto de intercambio bidireccional con el LIS y exportación de revisión

Consulte [el capítulo 31](31_OPERACIONES_E_INTEGRACIONES.md) para la puesta a prueba de los módulos.
El perfil local de archivos HL7 está limitado al modo de prueba. Permite consultas y avisos de ubicación y
solicitudes de recuperación revisables desde la aplicación. El CSV para evaluar el mapeo a Softland
no se envía. No se habilitan integraciones en segundo plano ni conexiones de producción.

## 1.15.0 — Trazabilidad entre corridas, muestras y lotes

Desde **Almacenamiento de muestras → Trazabilidad de corridas**, registre la corrida ya realizada,
sus códigos de muestra, equipo y códigos internos de lote. Las cantidades se expresan en unidades de stock.
La búsqueda inversa admite muestras y lotes, incluso si el lote cambia después de estado. No se vuelven a
descontar existencias. Con permiso de precios se muestra el costo directo según las cantidades declaradas y
el precio de los lotes en CLP. Si falta un precio se informa el dato faltante. El responsable que aparece es
quien registra la corrida. Esta función no registra resultados clínicos.

## 1.14.0 — Fichas de costo directo por examen

En **Análisis → Costos por examen** indique una prestación, su sección y cuántos exámenes se informan.
El total incluye las cantidades ingresadas de consumibles, controles y repeticiones. Puede indicar
determinaciones y prorratear el precio por kit. Se toma una copia del precio de referencia en CLP
y del rendimiento. El margen directo excluye gastos indirectos, honorarios y depreciación. La ficha
queda fechada, requiere permiso de precios y no mueve existencias.

## 1.13.0 — Temperaturas y revisión de desviaciones

En **Gestión técnica → Temperaturas**, seleccione una unidad con límites configurados. Habilite
el permiso de registro de temperaturas para los operadores designados. Al registrar un valor fuera
de rango, los responsables habilitados reciben un aviso en la aplicación. Cada desviación guarda
una referencia a los lotes, envases y muestras presentes en ese momento. La revisión se realiza con
el permiso de administración de unidades. La aplicación no modifica el estado de los materiales.
La gráfica corresponde a la página de lecturas seleccionada. El registro es manual, sin sensores.

## 1.12.0 — Equipos y mantenciones

En **Gestión técnica → Equipos y mantenciones** registre la ficha y sus intervenciones con sección propietaria,
certificados y etiqueta QR. El centro de operaciones muestra los vencimientos de los próximos 30 días.
Se aplican los permisos de organización, administración de unidades y visualización de precios.
La migración 0002 de organización crea las tablas del módulo.

## 1.11.0 — Centro de operaciones, búsqueda y favoritos

El centro de operaciones muestra pendientes según los permisos y módulos visibles. Use **Ctrl + K** para abrir
una pantalla o buscar un código en inventario, muestras, racks u órdenes. La estrella agrega accesos rápidos por
usuario en ese navegador. Las órdenes de compra se pueden filtrar por atraso de entrega.

## 1.10.0 — Retiro guiado y cotejo físico de racks

En **Buscar muestras → Búsqueda múltiple** genere una lista y pulse **Iniciar retiro guiado**. Cada código válido
registra un retiro con motivo y reserva. Una posición desactualizada se rechaza antes de registrar el movimiento.
En **Racks → Cotejo físico** revise el rack sin sesión activa. Escanee cada tubo o marque la posición como vacía.
El resultado queda en Auditoría con las posiciones discordantes. No se modifican las ubicaciones.
Para varios racks, use la continuación de la importación y confirme cada destino por separado.

## 1.9.1 — Disponibilidad, compras y continuidad de las muestras

- El tablero conserva el saldo físico y distingue el utilizable del bloqueado. Los mínimos, las alertas, los informes y las sugerencias excluyen lotes sin aprobar o vencidos según la fecha efectiva. El día del vencimiento sigue incluido.
- El stock proyectado incorpora el remanente de las órdenes emitidas. Los borradores y las órdenes en autorización se muestran aparte. Revise las cantidades en preparación antes de crear otra solicitud.
- La apertura de un envase respeta la sección elegida. Al poner su lote en cuarentena se bloquea el uso posterior y se conserva el historial.
- La importación en varios racks conserva solo las filas pendientes de la selección. No hay migraciones de datos.

## 1.9.0 — 16-12-2026 (selección gráfica de muestras CSV y menú lateral plegable)

**Nuevas funcionalidades**
- Importación CSV con dos racks lado a lado: **rack de origen — equipo de extracción** (las muestras del CSV en
  sus posiciones originales A1, B1 …, con etiquetas de filas y columnas) y **rack de destino — almacenamiento**
  (posiciones propuestas). En pantallas pequeñas se apilan.
- Selección de muestras **solo con el mouse**, sin digitar rangos ni usar Ctrl o Shift: clic para agregar o
  quitar, arrastre por recorrido (agrega, o quita si comienza sobre una seleccionada, sin alternar al pasar dos
  veces), arrastre rectangular (A1 → D3), clic en etiquetas de fila o columna, y **Todas · Ninguna · Invertir**.
  Selecciones discontinuas sin perder las anteriores. Teclado como alternativa (flechas y barra espaciadora).
- Estados diferenciados con color e indicador, en modo claro y oscuro: seleccionada, no seleccionada, ya
  almacenada (azul, con su ubicación), inválida, sin capacidad, sin muestra o vacía y recorrida durante el gesto.
  Número de orden visible siempre; tooltip con código, posición original y número de orden; vista compacta o con
  códigos. Geometría del extractor deducida del archivo (placas de 24, 48, 96, 384 … posiciones).
- Rack de destino **dinámico**: se recalcula al soltar el gesto (con debounce, sin una petición por posición
  recorrida), propone solo las seleccionadas y sin huecos, y destaca la posición propuesta de la muestra
  inspeccionada en el origen. Resumen compacto con seleccionadas, no seleccionadas, ya almacenadas, sin muestra,
  errores, capacidad disponible, necesaria y faltante, primera y última posición. El botón indica
  «Almacenar N muestras».
- Apartado **Incidencias** para los registros con coordenada malformada o repetida, o código repetido.
- Menú lateral con **grupos plegables** (acordeón independiente por grupo, con icono e indicador), estado
  guardado en el navegador, expansión automática del grupo de la página activa y **Contraer todo**. El modo
  compacto (solo iconos) se conserva.
- **Acerca de** pasa al flujo del menú, como última opción inmediatamente después de **Ayuda** (sin pie fijo).

**Mejoras**
- El orden de almacenamiento es siempre el canónico del extractor (A1, B1 … H1, A2 …), cualquiera sea el orden de
  los clics; lo garantiza el servidor.
- Los registros inválidos y las muestras ya almacenadas no se seleccionan y ya no bloquean al resto del archivo;
  las no seleccionadas no son errores y pueden reincorporarse antes de confirmar.
- Reimportar el mismo CSV en otro rack muestra las ya almacenadas en azul y propone solo las restantes.
- La tabla de registros queda como vista secundaria opcional.

**Seguridad y compatibilidad**
- Se conservan todas las garantías de 1.8.0: vista previa validada por el servidor, transacción todo o nada,
  idempotencia, prevención de duplicados, bloqueo de sesión, control de concurrencia, detección de cambios del
  rack y auditoría. El `preview_id` corresponde exactamente a la selección vigente; una respuesta antigua del
  servidor no sobrescribe una selección más reciente y el botón de almacenar se deshabilita mientras se recalcula.
- API: `csv-preview` y `csv-commit` aceptan `selected` (filas del CSV, un conjunto) y la respuesta añade
  `catalog`, `source_layout` y, en el resumen, `selected` y `unselected`. Sin `selected` el comportamiento es el
  de 1.8.0.
- **Sin migraciones** de base de datos ni dependencias nuevas. Las preferencias nuevas viven en el navegador
  (`labstock:nav-groups`, `labstock:csv-select-mode`, `labstock:csv-source-view`), separadas de las existentes.
  BK-LabStock Manager reconoce la nueva versión sin cambios.

## 1.8.0 — 15-12-2026 (almacenamiento masivo de muestras desde el CSV de equipos de extracción)

**Nuevas funcionalidades**
- Almacenamiento masivo de muestras mediante archivos CSV exportados por equipos de extracción: modalidad
  **Importar desde CSV** dentro de *Almacenar muestras*, junto a *Escanear muestras*, en la misma sesión.
- Detección automática de códigos de muestra (`General:Sample Name`) y coordenadas del extractor
  (`General:Pos`); mapeo manual de columnas para archivos de otros equipos.
- Ordenamiento automático de las muestras por columnas del extractor (A1, B1 … H1, A2 …), con orden natural.
- Asignación automática de posiciones según la configuración del rack (geometría, orden de llenado,
  estrategia, cursor, posición manual y posiciones bloqueadas, reservadas o deshabilitadas). La posición del
  extractor nunca es la posición de destino.
- Vista previa gráfica de las posiciones propuestas en la cuadrícula del rack, enlazada con la tabla.
- Compatibilidad con racks nuevos y parcialmente ocupados, y con racks de otra capacidad que el extractor.
- Integración del escaneo individual y la importación CSV dentro de una misma sesión (varias importaciones
  intercaladas con escaneos, un solo cursor y un solo contador).
- Exclusión automática de registros sin muestra (`No Sample`, vacíos). Las anotaciones del extractor
  (p. ej. `Failed R04`) se ignoran por completo: ni advertencias ni confirmaciones, y no se guardan.
- Trazabilidad del origen de las importaciones: método «Importación CSV», archivo, posición en el extractor e
  identificador del lote en el historial, las lecturas y la auditoría.

**Mejoras**
- Reducción del tiempo necesario para almacenar grandes cantidades de muestras.
- Reutilización del motor de almacenamiento existente: el escaneo individual y el lote comparten
  `services.store_read()`.
- Validación transaccional de lotes (todo o nada), con control de capacidad alcanzable y división explícita en
  lotes cuando el rack no alcanza.
- Protección frente a duplicados y operaciones simultáneas: clave de idempotencia por lote e invalidación de
  vistas previas desactualizadas.

**Compatibilidad**
- Migración `samples.0004`, solo aditiva (una tabla nueva y dos campos opcionales). No cambia racks,
  geometrías, órdenes de llenado ni ubicaciones existentes, ni el inventario de reactivos, compras,
  organización del laboratorio o BK-LabStock Manager, que reconoce la nueva versión sin cambios.
- API nueva: `POST /api/samples/sessions/{id}/csv-preview/` y `POST /api/samples/sessions/{id}/csv-commit/`
  (permiso `samples.store`). Las lecturas de la sesión incluyen `source` y `source_position`; el resumen de la
  sesión, `imports`.
- Sin dependencias nuevas; funciona sin conexión a Internet.

**Pruebas:** `backend/tests/test_samples_csv.py`, `frontend/src/test/samples-csv.test.tsx` y el recorrido de
navegador `e2e/run.sh samples-csv`. Procedimiento: capítulo 28, sección 28.5 bis.

## 1.7.1 — 14-12-2026 (rediseño de «Acerca de» y corrección de ventanas superpuestas)

Versión de mantenimiento. No cambia el inventario, las muestras, la organización del laboratorio, los permisos
ni BK-LabStock Manager. **Sin migraciones de base de datos.**

**Mejoras**
- Rediseño minimalista de la ventana «Acerca de»: compacta (460 px), centrada y solo informativa.
- Nueva presentación de los créditos de autoría y de desarrollo asistido por IA.
- Simplificación de la información y los enlaces del software: una sola fila para el repositorio en GitHub.
- Mejor compatibilidad visual con los modos claro y oscuro (ventana siempre opaca).

**Correcciones**
- Corrección de la superposición de gráficos, botones, campos de texto y otros componentes sobre la ventana
  «Acerca de» (el gráfico «Ingresos y egresos por mes» del dashboard se dibujaba encima).
- Corrección de los contextos de apilamiento mediante una arquitectura modal adecuada: la ventana se dibuja con
  un portal en el cuerpo del documento y existe una única jerarquía de capas (capítulo 00, § 7.1).
- Bloqueo de interacciones accidentales con los componentes de fondo: quedan oscurecidos e inertes.
- Mejoras en la gestión del foco y accesibilidad mediante teclado: el foco permanece en la ventana (Tab,
  Shift+Tab), Escape la cierra y el foco vuelve al acceso que la abrió.
- Prevención de operaciones accidentales mediante lectores de códigos de barras mientras la ventana modal
  permanece abierta.
- Eliminación de la funcionalidad redundante de comprobación de actualizaciones en la ventana «Acerca de»: se
  consultan e instalan con BK-LabStock Manager. Se retiran también la información técnica desplegable y los
  enlaces a versiones, problemas y documentación.

**Compatibilidad**
- Actualización directa desde 1.7.0 con BK-LabStock Manager o con `scripts/update`: conserva datos,
  configuración institucional, usuarios, permisos y personalizaciones. No requiere reinstalar.
- API: se elimina `POST /api/about/check-updates/` (solo lo usaba esta ventana). `GET /api/about/` se mantiene;
  deja de incluir `tagline`, `description`, `footer`, `ai[].by` y los enlaces `releases`, `issues` y
  `documentation`, y cambia el texto de `subtitle` y `author.role`.
- Los logotipos de ChatGPT y Claude no se incluyen (son marcas de terceros): se muestran los nombres. Para
  mostrarlos, copie un SVG autorizado en `frontend/src/assets/ai/` (ver el README de esa carpeta).

**Pruebas:** backend y frontend actualizadas; recorrido nuevo en navegador `e2e/run.sh about`, que comprueba el
apilamiento real en dashboard, inventario, formularios, muestras, menús y avisos, modo oscuro, teclado, lector
de códigos, personalización institucional, funcionamiento sin Internet y seis resoluciones.

## 1.7.0 — 14-12-2026 (organización del laboratorio y almacenamiento compartido)

**Regla nueva:** la sección identifica **quién** usa o administra un elemento; la ubicación, **dónde** está.
Son independientes. Detalle en el capítulo 29; actualización en el capítulo 30.

**Nuevo: módulo «Organización del laboratorio»** (Secciones, Infraestructura física, Unidades de almacenamiento,
Ubicaciones y compartimentos), común al inventario y a las muestras.
- **Una sola estructura física.** Cada refrigerador, congelador, bodega o armario se registra una vez, aunque lo
  usen varias secciones. Salen del menú «Catálogo → Ubicaciones», «Catálogo → Secciones» y «Muestras → Equipos
  y ubicaciones» (sus direcciones redirigen). «Equipo» pasa a llamarse **unidad de almacenamiento**.
- **Modalidad de uso** general, compartido (dos o más secciones) o exclusivo (una), y **finalidad** (reactivos,
  muestras, ambos, otros). Los compartimentos heredan las restricciones de su unidad y solo pueden restringirlas.
- **Árbol interactivo** con búsqueda, filtros (tipo, temperatura, sección, finalidad, ocupación), ruta completa,
  contenido por pestañas, creación de ubicaciones interiores, etiquetas con código de barras y desactivación.
- **Stock físico único y compartido:** un producto de varias secciones tiene un solo saldo; no se duplica.
  El producto indica de forma explícita si es de todas, de una o de varias secciones.
- **Sección consumidora** en cada consumo: automática con una sección, predeterminada y modificable con varias,
  y persistente durante la sesión de escaneo. Se conservan FEFO, la prevención de duplicados y la lista de
  consumos.
- **Traslados físicos** de existencias entre ubicaciones, con motivo, usuario y fecha; no cambian las secciones
  autorizadas ni el stock total.
- **Verificación al almacenar:** estado, finalidad, sección autorizada y temperatura (advertir o impedir, según
  política).
- **Muestras:** usan las mismas unidades; racks de distintas secciones conviven en una unidad y conservan su
  identidad al trasladarse. La búsqueda muestra la ruta física completa.
- **Dashboard e informes:** filtros independientes por sección y por ubicación física (sede, edificio, piso,
  unidad, compartimento, modalidad), marca y temperatura, que se conservan en la actualización automática; el
  stock compartido se cuenta una vez. 14 informes nuevos (existencias por ubicación y por unidad, compartidas y
  exclusivas, consumo por sección, producto, categoría y marca, traslados, racks y muestras).
- **7 permisos nuevos** (`organization.*`, `inventory.relocate`), otorgados a cada rol según lo que ya podía
  hacer. Todo queda en la auditoría con valores anterior y nuevo.
- **Desactivación lógica:** no se permite mientras haya existencias o racks activos; nada se elimina.

**Nuevo: «Acerca de»** al pie del menú: versión instalada (tomada de una única fuente), autoría, repositorio,
información técnica para soporte (sin datos sensibles) y **comprobación manual de actualizaciones**, que no
envía datos, no descarga ni instala nada y funciona sin Internet. Sin telemetría.

**Actualización desde 1.6.0:** conserva todos los datos. Ninguna ubicación se fusiona por nombre: los posibles
duplicados se listan para que un administrador decida. Las existencias anteriores **siguen reservadas a su
sección** hasta que el laboratorio las libere como stock compartido. Los consumos antiguos sin sección
consumidora segura quedan como «No determinada».

**Compatibilidad:** las rutas de la API 1.6.0 siguen disponibles. `section` puede ser `null` en `/api/stock/` y
`/api/movements/`; `/api/locations/?section=` devuelve las ubicaciones que la sección puede usar.

**Pruebas:** backend (organización, migración y «Acerca de»), frontend con Vitest (nuevo, `npm test`) y
recorrido en navegador `e2e/run.sh organization`. El workflow de GitHub Actions ejecuta también las del frontend.

## 1.6.0 — 13-12-2026 (almacenamiento y trazabilidad de muestras)

**Nuevo: módulo «Almacenamiento de muestras»** (capítulo 28), integrado en la misma aplicación y base de datos.
- **Jerarquía física flexible:** sede, edificio, piso, sección o área, sala, equipos (congeladores,
  refrigeradores, ultracongeladores, estantes, gabinetes, contenedores criogénicos) con temperatura nominal y
  estado operativo, y compartimentos, estantes, cajones o bandejas anidados.
- **Diseñador y plantillas de racks:** filas y columnas hasta 60 × 60, cuatro nomenclaturas, seis órdenes de
  llenado, posiciones deshabilitadas, vista previa; versiones (los racks existentes conservan su configuración).
- **Racks con identificador permanente** `FECHA SECCIÓN CORRELATIVO` (p. ej. `13/12/2026 Bioquímica 001`), correlativo
  por sección y día asignado en una transacción y nunca reutilizado, y código de barras propio
  (`R-BQ-20261213-001`). Formato configurable.
- **Almacenamiento por escaneo:** cada lectura se guarda al instante y sin duplicarse ante reintentos;
  llenado secuencial que no retrocede, reutilización de espacios o posición manual; duplicados, lecturas
  repetidas e inválidas no avanzan la posición; continuar racks parcialmente ocupados; un rack por sesión con
  recuperación y toma de racks bloqueados; cola de reintento visible si se pierde la conexión; alícuotas.
- **Búsqueda y localización:** ubicación exacta por código con «Ver ubicación» (árbol expandido y posición
  resaltada), búsqueda avanzada y lista de recuperación agrupada por equipo, compartimento y rack.
- **Cuadrícula del rack** (CSS Grid, modo claro y oscuro): ocupada, disponible, próxima, seleccionada,
  reservada, bloqueada y conservación cumplida; vistas compacta, con códigos y tabla; ampliación y recorrido.
- **Trazabilidad:** traslados atómicos de muestras y de racks (las muestras siguen al rack), retiros con
  reserva de la posición, devoluciones, historial inmutable en la base de datos y en la auditoría.
- **Conservación y descarte:** políticas por tipo, sección, recipiente o temperatura; avisos; extensión,
  retención y descarte explícito con motivo. Nunca se elimina nada automáticamente.
- **Panel** con ocupación por equipo y sección y umbrales de alerta (80/90/95 %), etiquetas PDF (QR y Code 128),
  exportaciones Excel, CSV y PDF (incluido el mapa del rack), importación masiva con vista previa y API REST
  preparada para LIS (sin HL7).
- **18 permisos nuevos** `samples.*`, asignados a los roles predeterminados; restricción por sección.
  El módulo puede desactivarse desde su configuración.

**Actualización:** migraciones `samples.0001`–`0002` y `accounts.0015`. Solo agregan tablas y permisos; no
modifican datos existentes. Los respaldos incluyen las tablas nuevas sin cambios en los scripts.

## 1.5.0 — 09-12-2026 (recepción contra órdenes de compra, inventario por escaneo y bandeja de Windows)

**Nuevo**
- **Órdenes de compra sin segunda aprobación:** la orden generada desde solicitudes aprobadas queda
  «Emitida» de inmediato. Vuelve a «Pendiente de autorización» si excede las cantidades o el precio
  aprobados. Las órdenes directas siguen una autorización configurable (siempre, sobre un importe o nunca).
  Estados: Borrador, Emitida, Enviada al proveedor, Recepción parcial, Recepción completa, Cancelada.
- **Recepción integrada con la orden:** selector de OC solo con el motivo «Compra» (búsqueda por número,
  proveedor, fecha o producto); tabla de productos esperados que se actualiza con cada lectura;
  discrepancias (fuera de la orden, otra marca o referencia, exceso, orden ya recibida); excepciones
  autorizadas con justificación; recepciones parciales y en varias entregas; política configurable para
  compras sin orden.
- **«Notificar productos pendientes al proveedor»:** borrador editable con la tabla de pendientes,
  contactos del proveedor, PDF adjunto opcional, historial de comunicaciones, plantilla configurable y
  control de envíos duplicados.
- **Cierre de solicitudes:** finalización automática al recibir la última unidad aprobada (considerando
  todas las órdenes), cierre administrativo con registro de lo no recibido, cancelación formal de
  pendientes y reapertura automática al anular una recepción.
- **Inventario físico por escaneo:** alcances (general, sección, categoría, ubicación, equipo, producto o
  lote), conteo ciego, lectura por lote sin asignación por vencimiento, hallazgos, deshacer e historial de
  lecturas, «no contado» distinto de «cero», control de movimientos simultáneos, justificación y
  aprobación o rechazo por ítem, exportación a Excel y PDF.
- **Icono del sistema** independiente del logo (PNG, ICO o SVG saneado) para pestañas, accesos directos,
  PWA y la bandeja.
- **Tema institucional azul** con variables CSS (principal, secundario, menú, acento, superficie) y botón
  «Aplicar tema institucional».
- **BK-LabStock Manager — Server Tray** (`BK-LabStock-Manager.exe`, opcional): estado por colores,
  menú de operación, ventana de administración, respaldos, actualizaciones y registros; administra solo el
  proyecto Docker de BK-LabStock.
- Permisos nuevos: `purchasing.authorize_orders`, `purchasing.notify_suppliers`,
  `purchasing.close_requests`, `receipts.authorize_exceptions`, `receipts.without_order`, `receipts.annul`
  (asignados automáticamente según los permisos que cada rol ya tenía).

**Cambios**
- Color principal predeterminado: azul `#3368c6` (antes verde). Las instalaciones con un color propio lo
  conservan.
- `scripts/update.ps1` y `update.sh`: detectan y fijan el proyecto Docker, verifican el volumen de datos y
  el respaldo (SHA-256), aplican las migraciones en un paso explícito y registran todo en
  `logs/update-*.log`. Nunca usan `down --volumes`.
- Las solicitudes en estado «Recibida» pasan a «Finalizada» al actualizar.

**Cambios que requieren acción:** ninguno obligatorio. Revise la política de compras sin orden
(Configuración → Recepción) y la autorización de órdenes directas. Guía: `docs/27_ACTUALIZACION_A_1.5.0.md`.

**Compatibilidad comprobada:** pruebas automatizadas en Linux (backend, frontend y lógica de la bandeja).
La bandeja y la actualización en Windows 11 están **pendientes de validación manual** (VAL-23 a VAL-29).

## 1.4.0 — 08-12-2026 (instalador gráfico y BK-LabStock Manager)

**Nuevo**
- **Instalador gráfico** con asistente de 14 etapas (detección real del equipo, requisitos clasificados,
  tipos rápida/personalizada/servidor/local/demostración, red, laboratorio, administrador, almacenamiento,
  respaldos, resumen, instalación con progreso real, verificación y accesos directos). Instalación
  reanudable e idempotente; nunca sobrescribe una instalación existente.
- **Paquetes**: `.deb`, `.rpm` y `.sh` para Linux; `Setup.exe` (Inno Setup) para Windows; paquete sin
  conexión con las imágenes (verificado con SHA-256). En Windows instala WSL2 y Docker Desktop (con aviso
  de licencia); en Linux, Docker Engine desde el repositorio oficial.
- **BK-LabStock Manager**, aplicación de escritorio que funciona aunque el servidor esté detenido: estado,
  iniciar/detener/reiniciar, diagnóstico con informe sin secretos, respaldos portables `.bklsbackup`
  (cifrado opcional, verificación, restauración con respaldo de seguridad, programación), actualizaciones
  desde GitHub Releases con respaldo y reversión automática, reparación, reseteos de 4 niveles con análisis
  de dependencias, desinstalación en 3 modos, configuración de red/HTTPS/firewall/inicio automático,
  registros y varias instancias (producción, pruebas, demostración). Modo claro y oscuro.
- Comandos de backend `labstock_setup`, `labstock_admin_check` y `labstock_reset`.
- Flujo de GitHub Actions que construye, prueba y publica los instaladores.

**Cambios**
- `docker-compose.yml` acepta variables para etiquetas de imagen, archivo .env, carpeta de respaldos y de
  certificados; sus valores por defecto mantienen el comportamiento anterior.
- Configuración del sistema: nuevos valores institución, país, formato de hora y nombre del servidor.

**Compatibilidad comprobada**: Ubuntu 24.04 x86-64 (pruebas reales completas) y Windows 11 (instalación
completa en un equipo real; el resto de las funciones del Manager aún sin comprobar en Windows). Ver
`docs/instalador/03_REGISTRO_DE_PRUEBAS.md`.

## 1.3.0 — 08-12-2026 (solicitudes y aprobación de compras)

**Nuevo**
- **Solicitudes de compra completas**: centro de costo, prioridad, fecha requerida, justificación, moneda,
  precio estimado, proveedor sugerido, referencia y fabricante; productos no catalogados (permiso propio);
  stock actual y mínimo al solicitar; cotizaciones adjuntas; borrador o envío inmediato; numeración
  SC-AAAA-NNNN por año. 13 estados con colores e historial visual.
- **Flujos de aprobación** (Administración → Flujos de aprobación de compras): reglas por sección, centro
  de costo, categoría, prioridad, importe y rol del solicitante; aprobadores por usuario o rol, sustitutos
  y escalamiento; varios niveles; «basta uno» o «deben aprobar todos». Sin reglas aprueban los
  responsables de la sección. Sin aprobador válido la solicitud queda en borrador y se avisa.
- **Aprobar, aprobar parcialmente** (por producto o cantidad, con motivo), **rechazar** (motivo de una
  lista configurable) o **solicitar correcciones** (con versiones). Sin autoaprobación por defecto;
  decisiones simultáneas sin conflicto; reasignación.
- **Bandejas**: Mis solicitudes de compra, Solicitudes por aprobar (con tiempo de espera y filtros),
  Solicitudes aprobadas (Compras) y consulta general. Contadores rojos en el menú, independientes de
  las notificaciones leídas.
- **Campana de notificaciones** con contador, panel desplegable, marcar leídas una o todas y
  actualización automática. **Panel del aprobador** en el Dashboard (indicadores configurables).
- **Correos de compras** con plantillas editables (12 eventos), variables, vista previa, prueba, logo y
  firma; **cola de correo** con reintentos: una falla del servidor de correo nunca revierte una
  decisión. Dirección pública del sistema y destinatarios adicionales en Configuración → Correo.
- **Recordatorios y escalamiento** automáticos (24 h, 48 h y escalamiento a 72 h por defecto; horario
  hábil opcional).
- **Órdenes de compra desde lo autorizado**: consolidación de varias solicitudes y secciones, cantidades
  parciales, sin compras duplicadas de la misma cantidad aprobada; la orden muestra qué solicitudes
  cubre y la recepción actualiza cada solicitud.
- **Estadísticas de compras** con filtros y exportación a Excel, CSV y PDF; montos por moneda (solo se
  suman con tipos de cambio configurados). Informes «Solicitudes de compra» y «Estadísticas de
  solicitudes de compra».
- 16 permisos nuevos (grupo «Solicitudes de compra»), sin depender del nombre de los roles.

**Cambios**
- La pantalla anterior de solicitudes se reemplaza por las bandejas nuevas; «Nueva orden» ofrece solo
  cantidades autorizadas pendientes de ordenar.
- Marcar una orden como enviada o confirmada usa el permiso «Registrar órdenes de compra» (o «Gestionar
  compras», como antes).

**Actualización**: ver documento 23 (tutorial de 15 pasos). Las migraciones conservan todas las
solicitudes y órdenes existentes.

## 1.2.0 — 04-12-2026 (marcas, proveedores y catálogo de reactivos)

**Nuevo**
- **Abastecimiento → Marcas**: registro maestro de marcas (nombre único, descripción, sitio web, país,
  observaciones) con sus proveedores. El menú queda: Proveedores, Marcas, Solicitudes, Órdenes y el resto.
- Proveedores: **Marcas comercializadas** (columna, filtro y edición), ficha del proveedor con sus marcas
  y reactivos. La relación proveedor–marca se edita desde el proveedor o desde la marca.
- Reactivo: **marca** del registro maestro, **proveedores asociados** y un **proveedor preferente**. El
  formulario filtra proveedores por marca (y marcas por proveedor), permite crear la marca o asociarla
  al proveedor sin salir, y no guarda combinaciones incoherentes. Nuevo campo **Ubicación habitual**.
- Listas configurables en Categorías y listas: **Temperaturas de almacenamiento** (8 iniciales, con
  límites), **Equipos**, **Metodologías** y **Motivos de ingreso**. Todas las listas permiten agregar,
  modificar, ordenar, buscar, desactivar, reactivar, ver registros asociados y eliminar solo sin uso.
- Formulario del reactivo en cinco grupos; filtros múltiples y búsqueda por marca y proveedor.
- Ingresos: **Motivo de ingreso** opcional. Consumos: equipo o metodología.
- Informe **Catálogo de reactivos** con sus relaciones; el informe de stock bajo el mínimo y la
  predicción muestran el proveedor preferente y su tiempo de entrega.
- Importación de **Marcas**; proveedores con columna Marcas; productos con Marca, Proveedores,
  Proveedor preferente, Temperatura, Equipos y Metodologías.
- **Catálogo → Revisión de migración** y comando de análisis previo `analizar_migracion_catalogo`.

**Retirado del reactivo** (sus valores quedan en el informe de migración)
- Fabricante (texto), marca en texto, temperatura mínima y máxima, punto de reposición, tiempo de
  reposición, criticidad y «equipos o metodología» en texto. La reposición usa el **stock mínimo** y el
  tiempo de entrega del **proveedor preferente**; sin ese dato se muestra «No configurado» y no se
  calcula fecha de pedido. La evaluación y liberación de lotes se mantiene («Requiere evaluación y
  liberación de lote»).

**Cambios que requieren acción**
- Lea [22_MARCAS_PROVEEDORES_Y_MIGRACION.md](22_MARCAS_PROVEEDORES_Y_MIGRACION.md) antes de actualizar:
  explica el análisis previo (sin modificar datos), los comandos exactos y la reversión.
- Ejecute `update.sh` (o `update.ps1`): respalda y migra los datos en tres pasos atómicos. La versión
  1.1.0 no puede abrir una base ya migrada: para volver atrás se restaura el respaldo previo.
- Después de actualizar, resuelva los pendientes de **Catálogo → Revisión de migración** y revise los
  campos personalizados, automatizaciones, informes o vistas que mencionaran los campos retirados (el
  análisis previo los lista).

## 1.1.0 — 01-12-2026 (recepción por escaneo)

**Nuevo**
- Ingresos → **Registrar ingreso** es ahora una pantalla de recepción para lector de códigos: cada lectura
  suma 1 unidad, se agrupa por producto, lote, vencimiento, presentación y ubicación, y el stock solo
  cambia al **Confirmar ingreso** (todo o nada, sin duplicar con doble clic o reintentos). Sigue
  disponible el ingreso manual. Tutorial: [21_RECEPCION_POR_ESCANEO.md](21_RECEPCION_POR_ESCANEO.md).
- Intérprete GS1 completo (identificadores 00–99, con o sin separador, paréntesis y prefijos de
  simbología). Si un código sin separadores admite varias lecturas, no adivina: pide elegir.
- Borradores de recepción con guardado automático, recepciones pendientes, deshacer, historial de cada
  lectura, cola sin conexión y comprobante PDF.
- Varios códigos por producto (GTIN alternativos, interno, proveedor, propietario) con presentación.
- **Formatos de códigos** de fabricantes (posiciones, separador o expresión regular) con simulador,
  validación y versiones.
- Trazabilidad del código original escaneado desde Ingresos y Movimientos.

**Cambios que requieren acción**
- Ejecute `update.sh` (o `update.ps1`): crea un respaldo verificado y aplica migraciones **solo
  aditivas** (tablas nuevas y permisos). Los códigos de barras existentes de cada producto se copian a la
  tabla de códigos; los campos originales no se modifican. Si un mismo código figura en dos productos, no
  se copia y la consola lo informa para resolverlo en la ficha.
- Permisos nuevos: `barcodes.manage` (superadmin y administrador de inventario),
  `receipts.manage_drafts` y `receipts.authorize_serial` (además el supervisor). Los roles predeterminados
  los reciben al migrar; revise los roles personalizados.
- Configuración → Reglas de inventario: «Recepción: lectura doble del lector» (700 ms) y «Recepción:
  carácter que el lector usa como separador GS» (vacío), para lectores que no envían el carácter GS.
- El formulario antiguo «Nuevo ingreso» fue reemplazado por la nueva pantalla; los ingresos anteriores
  no cambian.

## 1.0.0 — 29-11-2026 (especificación completa)

**Nuevo**
- Correo: SMTP configurable con prueba de envío, alertas por correo según la preferencia de cada usuario,
  resúmenes diarios y semanales, informes programados y envío de órdenes de compra al proveedor.
- Inventario: anticipación de vencimiento por producto, categoría o sección; unidades alternativas;
  plantillas de etiqueta editables; conteos cíclicos programados; devolución de transferencias; alerta de
  consumo inusual.
- Calidad y compras: formularios de evaluación por tipo de reactivo, evaluación de proveedores,
  cotizaciones y comparación de precios, adjuntos, autorización de sobre-recepción y tipos de cambio.
- Datos: importación de usuarios y de lotes sin stock, estacionalidad en la predicción, consumo por equipo
  o metodología, respaldos cifrados y copia externa verificada.
- Personalización sin programar (manual 11): campos personalizados con fórmulas y condiciones, diseño de
  formularios, módulos propios con estados y numeración, automatizaciones, tareas, tableros e informes
  propios, terminología, menú, tema, ajustes por sección, vistas guardadas, permisos individuales,
  historial de configuración y exportación e importación de la configuración.
- Asistente de puesta en marcha para el primer administrador y recorridos guiados.

**Cambios que requieren acción**
- `.env` admite `BACKUP_PASSPHRASE` (cifra los respaldos; guárdela fuera del servidor: sin ella no se
  pueden restaurar) y `BACKUP_OFFSITE_DIR` (carpeta de la copia externa). Sin ellas los respaldos siguen
  como antes, sin cifrar y solo en `backups/`.
- Las instalaciones existentes no ven el asistente de puesta en marcha; los usuarios sí ven el recorrido de
  bienvenida una vez (se puede desactivar en Personalización → Apariencia).
- Ejecute `update.sh` (o `update.ps1`): aplica las migraciones nuevas después de un respaldo verificado.

## 0.5.0 — 29-11-2026 (fase 6: seguridad, despliegue y documentación)

**Nuevo**
- Verificación en dos pasos (TOTP) opcional u obligatoria por configuración, con QR, 10 códigos de
  recuperación de un solo uso y restablecimiento por un administrador.
- HTTPS con autoridad certificadora interna (Caddy) o certificados de la institución; HSTS.
- Scripts `healthcheck`, `update` (con respaldo verificado y reversión) y `export-ca` para Linux, y
  versiones PowerShell de todos los scripts para Windows. Registro común en `logs/scripts.log`.
- Documentación 01–20, guía de inicio rápido, protocolo de validación descargable (Excel), manuales en
  HTML y PDF, y centro de ayuda dentro de la aplicación con buscador y artículos propios del laboratorio.

**Cambios que requieren acción**
- `.env` admite nuevas variables (`LABSTOCK_SITE`, `LABSTOCK_TLS`, `LABSTOCK_DEFAULT_SNI`,
  `LABSTOCK_HTTPS_PORT`). Si no las agrega, todo sigue funcionando por HTTP como antes.
- El servicio `web` publica además el puerto `LABSTOCK_HTTPS_PORT` (8443 por defecto). Si está ocupado,
  cámbielo en `.env` antes de actualizar.

**Sin probar todavía:** los scripts PowerShell en un Windows real.

## 0.4.0 — 28-11-2026 (fase 5)
Informes PDF/Excel/CSV, estadísticas y predicción, importación masiva, respaldos programados y
restauración, tokens de API.

## 0.3.0 — 28-11-2026 (fase 4)
Evaluación y liberación de lotes, solicitudes y órdenes de compra, recepción contra orden.

## 0.2.0 — 28-11-2026 (fase 3)
Transferencias, inventario físico, reactivos abiertos, alertas y notificaciones, etiquetas.

## 0.1.0 — 28-11-2026 (fases 1 y 2)
Núcleo: autenticación, usuarios y permisos, secciones, productos, lotes, ubicaciones, ingresos, consumos,
inventario y auditoría.

# Registro de funcionalidades — LabStock Manager 1.3.0

Leyenda: **Verificado** = implementado y cubierto por pruebas automáticas que pasan.
**Pendiente** = no implementado. Nada de lo pendiente aparece en la interfaz.

Pruebas: 211 de backend (`backend/tests`, incluye concurrencia real sobre PostgreSQL) y un recorrido de
88 verificaciones en navegador (`e2e/smoke.mjs`). En la 1.3.0 se agregaron 27 pruebas de solicitudes y
aprobación de compras (los 20 escenarios obligatorios, la migración desde 1.2.0 y casos adicionales) y el
recorrido de navegador pasó a crear, aprobar y ordenar con el flujo nuevo. En la 1.2.0 se agregaron 23 pruebas de marcas,
proveedores, listas configurables y de la migración de datos desde un catálogo 1.1.0 (los 22 escenarios
de aceptación), y 14 verificaciones en navegador. En la 1.1.0 se agregaron 56 pruebas del intérprete de
códigos y de la recepción por escaneo (los 6 códigos reales de ejemplo y los 26 escenarios de aceptación). En la versión 1.0.0 se reconstruyeron las imágenes de
Docker Compose, se aplicaron las migraciones sobre una base vacía y se ejecutó el recorrido de navegador
completo contra los contenedores (67 de 67). En la 0.5.0 se verificaron además `backup.sh` y
`restore.sh`, las tareas programadas del contenedor `worker`, `install.sh`, `healthcheck.sh`,
`update.sh --local` y `export-ca.sh` (el navegador debe usar la misma zona horaria que el servidor, `TZ`
en `.env`).

## Verificado

| Área | Funcionalidad |
|---|---|
| Acceso | Asistente inicial que crea al administrador (sin credenciales predeterminadas, una sola vez); inicio y cierre de sesión; CSRF; bloqueo tras intentos fallidos; cierre por inactividad; política de contraseñas; verificación en dos pasos (TOTP, RFC 6238) opcional u obligatoria por configuración, con QR, códigos de recuperación de un solo uso, anti-repetición, bloqueo por intentos y restablecimiento por un administrador |
| Permisos | Roles predeterminados y personalizados; permisos validados en backend en cada endpoint; restricción por sección; ocultamiento de precios; protección contra escalada de privilegios |
| Catálogo | Productos (ficha completa salvo imagen y adjuntos) en cinco grupos, categorías y subcategorías, unidades, proveedores, secciones, ubicaciones jerárquicas; desactivación en lugar de eliminación |
| Marcas y proveedores | Registro maestro de marcas sin duplicados (mayúsculas, tildes y espacios); relación proveedor–marca editable desde ambos lados; reactivo con una marca, varios proveedores y un único proveedor preferente; filtrado dinámico marca ↔ proveedor en el formulario con creación y asociación en línea; rechazo de combinaciones incoherentes; tiempo de reposición desde el proveedor preferente («No configurado» si falta); ficha de proveedor y de marca; filtros múltiples y búsqueda por marca y proveedor |
| Listas configurables | Temperaturas de almacenamiento (con límites que alimentan la advertencia de ubicación), equipos, metodologías, motivos de ingreso y de egreso: agregar, modificar, ordenar, buscar, desactivar, reactivar, ver registros asociados, eliminar solo sin dependencias y mover entre equipos y metodologías |
| Migración 1.2.0 | Análisis previo de solo lectura con Excel; migración en tres pasos atómicos; consolidación de marcas; el fabricante nunca se convierte en proveedor; informe por reactivo y campo con revisión manual registrada |
| Ingresos | Recepción por escaneo con borrador persistente (GS1 00–99, EAN/UPC/ITF-14, Code 128/39, códigos internos y formatos propietarios con versiones), agrupación por producto/lote/vencimiento/presentación/ubicación, 6 estados de validación, selección de lectura ambigua sin adivinar, producto no reconocido con asociación de códigos, deshacer e historial por lectura, anti-lectura doble, series repetidas con autorización, confirmación atómica e idempotente, comprobante PDF y trazabilidad del código original; recepción manual con múltiples lotes, todo o nada; cuarentena automática por producto; advertencia por temperatura incompatible o lote recibido vencido |
| Consumo | Pantalla para lector USB; código interno de lote, código de producto y GS1 (GTIN, lote, vencimiento, serie); selección cuando el código es ambiguo; descuento automático configurable; confirmación visual y sonora; lista de sesión, descarga CSV, limpiar sin borrar movimientos, sesiones anteriores |
| Reglas | Stock nunca negativo (servicio + CHECK en base de datos); consumos simultáneos sin sobreventa; idempotencia; advertencia de escaneo duplicado; FEFO/FIFO con justificación y permiso; bloqueo de vencidos, rechazados, retirados y en cuarentena; bajas con permiso propio; vencimiento efectivo tras apertura o reconstitución (por lote) |
| Lotes | Estados de calidad y transiciones permitidas; liberación, rechazo y retiro; cambio de vencimiento con permiso y auditoría; trazabilidad completa del lote |
| Movimientos | Libro con stock anterior y posterior; inmutable en ORM y en PostgreSQL; reversión compensatoria única; exportación CSV |
| Auditoría | Accesos, intentos fallidos, creación y modificación con valor anterior y nuevo, cambios de permisos y configuración, liberaciones, reversiones; inmutable |
| Transferencias | Solicitud, aprobación o rechazo, despacho y recepción entre secciones o ubicaciones; el stock en tránsito no figura en ninguna ubicación (sin duplicación); cancelación antes del despacho |
| Inventario físico | Por sección, ubicación o categoría; conteo ciego; segundo conteo; lotes encontrados; justificación obligatoria de diferencias; aprobación por supervisor que genera ajustes auditables; los movimientos hechos durante el conteo se conservan |
| Reactivos abiertos | Apertura de una unidad (descuenta 1 del stock con las validaciones de consumo), contenido inicial y remanente, usos parciales con historial, reconstitución, vencimiento efectivo por unidad, bloqueo si vence o si el lote se retira, terminar o descartar |
| Notificaciones | Centro de notificaciones con contador; alertas de vencidos, por vencer (umbrales 1–180 días), stock bajo o agotado, lotes sin liberar o bloqueados con stock, transferencias pendientes y reactivos abiertos por vencer; sin repeticiones; destinatarios por sección |
| Etiquetas | PDF con QR y Code 128 del identificador del lote o de la ubicación; tamaño y copias configurables; una por página (térmica) u hoja A4 |
| Control de calidad | Evaluación de lotes sin liberar (metodología, lote de referencia, criterios, resultados, conclusión); una evaluación abierta por lote; revisión del supervisor que libera o rechaza el lote; consumo del lote en evaluación solo con el motivo «Evaluación de reactivo»; informe PDF con firmas |
| Compras | Solicitudes por sección con aprobación o rechazo; sugerencias explicadas por stock mínimo, con proveedor preferente y su plazo, que consideran lo pendiente de recibir; órdenes que consolidan solicitudes de varias secciones; estados borrador → aprobación → enviada → confirmada → parcial o totalmente recibida; recepción contra la orden con aviso de exceso; atraso de entrega; PDF de la orden |
| Solicitudes y aprobación (1.3.0) | 13 estados con colores e historial; borrador, envío, edición, corrección con versiones, cancelación y nueva solicitud desde una rechazada; productos no catalogados con permiso; flujos configurables por sección, centro de costo, categoría, prioridad, importe y rol, con niveles, modo uno/todos, sustitutos, reasignación y escalamiento; sin autoaprobación por defecto; decisiones simultáneas sin conflicto (bloqueo de fila); aprobación parcial con motivo; rechazo con motivo configurable; sin aprobador válido queda en borrador y avisa; bandejas con filtros y contadores; órdenes desde lo autorizado sin compras duplicadas; recepción que actualiza la solicitud; estadísticas por moneda con exportación |
| Notificaciones de compras | Campana con contador y panel; 12 plantillas editables con variables, vista previa, prueba y restablecimiento; destinatarios por función, usuario, rol, CC y CCO; cola de correo con reintentos y auditoría de fallas; sin duplicados por evento; recordatorios en horario hábil opcional; enlaces que exigen sesión (nunca aprueban por GET) |
| Informes | 17 informes (catálogo de reactivos con sus relaciones, inventario, valorizado, vencimientos, bajo mínimo, ingresos, egresos, consumo mensual y por usuario, pérdidas, transferencias, ajustes, trazabilidad por lote, evaluaciones, inventario físico, solicitudes de compra, auditoría) con vista previa y exportación a PDF, Excel y CSV; encabezado institucional, filtros usados, usuario, fecha, numeración y espacio de firmas; restringidos por sección y permiso; cada exportación se audita |
| Estadísticas | Consumo diario, semanal y mensual; por sección, categoría, usuario y motivo; rotación, cobertura, ABC por valor y XYZ por variabilidad; pérdidas; fórmulas visibles junto a cada indicador; exportación de los datos |
| Predicción | Consumo promedio, stock de seguridad, punto de reposición, fecha de agotamiento, fecha y cantidad de pedido recomendadas, riesgo de vencimiento antes del consumo y de sobrestock; explicación por producto; aviso de confiabilidad limitada; nunca genera compras |
| Importación | Productos (con marca, proveedores, preferente, temperatura, equipos y metodologías), marcas, proveedores con sus marcas, categorías, ubicaciones, precios y stock inicial desde Excel o CSV; plantillas; asignación de columnas; vista previa; errores por fila; duplicados; todo o nada; el stock inicial entra por el servicio de inventario |
| Respaldos | Automático diario (hora configurable) y manual; base de datos y adjuntos; verificación, SHA-256, retención, registro en la aplicación y notificación de fallos; `restore.sh` con verificación, confirmación y respaldo previo |
| API | Tokens con permisos limitados (solo se guarda su huella; revocables; con vencimiento opcional); no alcanzan usuarios, configuración ni respaldos |
| Dashboard | Indicadores y gráficos calculados de la base de datos; filtros por sección y categoría persistentes |
| Correo | SMTP configurable desde la aplicación con prueba de envío; alertas por correo según preferencia de cada usuario; resúmenes diarios y semanales; informes programados; envío de órdenes de compra al proveedor |
| Inventario (fase 3) | Anticipación de vencimiento por producto, categoría o sección; unidades alternativas (caja, pack) con conversión al ingresar y consumir; plantillas de etiqueta editables; conteos cíclicos programados; devolución de transferencias en tránsito; alerta de consumo inusual |
| Calidad y compras (fase 4) | Formularios de evaluación por tipo de reactivo; evaluación de proveedores; cotizaciones y comparación de precios; adjuntos (facturas, guías, certificados); autorización obligatoria de sobre-recepción; tipos de cambio |
| Datos y respaldos (fase 5) | Importación de usuarios y de lotes sin stock; estacionalidad en la predicción; consumo por equipo o metodología; respaldos cifrados (AES-256-GCM) y copia externa verificada |
| Personalización | Campos personalizados en 13 entidades (28 tipos: fórmulas, listas, relaciones, tablas, autonumeración, condiciones de visibilidad y obligatoriedad, permisos por campo), con columnas, filtros, informes, etiquetas, importación y API; diseño de formularios; módulos propios con estados, transiciones, numeración, adjuntos y permisos; automatizaciones (eventos y programadas: avisar, correo, solicitud de compra, webhook con lista permitida, tarea, cambiar estado o campo) con prueba en seco; tareas; tableros e informes diseñados por el usuario; terminología; menú; tema; ajustes por sección; vistas guardadas y columnas por usuario; permisos individuales; historial de configuración con comparación y restauración; exportación e importación de la configuración |
| Puesta en marcha | Asistente para el primer administrador (institución, logotipo, idioma, moneda, secciones, correo, respaldos, datos de demostración); recorrido de bienvenida y recorridos por pantalla, desactivables |
| Interfaz | Español, modo claro y oscuro, menú lateral contraíble, colores semánticos con icono y texto, filtros persistentes, paginación |
| Configuración | Nombre del laboratorio y del software, color institucional, estrategia de rotación, anticipación de vencimiento, ventana anti-duplicados |
| Despliegue | Docker Compose (PostgreSQL, Redis, backend, worker, Caddy); `install.sh` repetible con claves aleatorias; `start.sh`, `stop.sh`, `backup.sh`, `restore.sh`, `healthcheck.sh`, `update.sh` (respaldo verificado y reversión), `export-ca.sh`; registro en `logs/scripts.log`; datos de demostración (`seed_demo`); esquema OpenAPI en `/api/schema/` |
| HTTPS | Caddy con autoridad certificadora interna (exportable para los clientes) o certificados propios; acceso por nombre e IP; HSTS; redirección de HTTP a HTTPS en el puerto 443 |
| Documentación | Manuales 00–20, historial de cambios, protocolo de validación (34 pruebas, Excel descargable); HTML y PDF generados con `scripts/build-docs.py` |
| Almacenamiento de muestras (1.6.0) | Jerarquía física flexible (sede, piso, área, equipo, compartimentos anidados) sin ciclos; plantillas versionadas con diseñador (4 nomenclaturas, 6 órdenes de llenado, posiciones deshabilitadas) y copia de la configuración en cada rack; identificador `FECHA SECCIÓN CORRELATIVO` con correlativo transaccional por sección y día que no se reutiliza, en la zona horaria configurada, y código de barras independiente; almacenamiento por escaneo con guardado inmediato e idempotente, cursor secuencial que no retrocede, reutilización de espacios y posición manual, rechazo sin avance de duplicados, lecturas repetidas e inválidas, bloqueo del rack por sesión con recuperación y toma, cola de reintento en el navegador; búsqueda por código con «Ver ubicación» y posición resaltada, búsqueda múltiple agrupada; traslados atómicos de muestras y racks (ubicación derivada), retiros con reserva y devoluciones; políticas de conservación sin eliminación automática, extensión, retención y descarte explícito; historial inmutable en la base de datos y auditoría; panel con umbrales; etiquetas, exportaciones e importación; permisos y restricción por sección; activación del módulo. 63 pruebas de backend (`test_samples.py`, incluida concurrencia real) y 27 verificaciones en navegador (`e2e/samples.mjs`) |
| Almacenamiento desde CSV del extractor (1.8.0) | Modalidad «Importar desde CSV» en la sesión de almacenamiento: escaneo masivo virtual con el mismo motor del escaneo (`services.store_read`); detección automática de columnas y mapeo manual; orden por columnas del extractor con orden natural; «No Sample» omitidos sin huecos; notas del extractor ignoradas; vista previa sin efectos con la cuadrícula del rack; control de capacidad alcanzable y lote controlado; todo o nada, idempotente, con invalidación de vistas previas desactualizadas; trazabilidad por lote. 55 pruebas de backend (`test_samples_csv.py`, incluida concurrencia real), 11 de frontend y 24 verificaciones en navegador (`e2e/samples-csv.mjs`) |
| Organización del laboratorio (1.7.0) | Sección (quién) y ubicación (dónde) independientes; estructura física única para inventario y muestras; modalidad de uso general, compartido o exclusivo y finalidad; compartimentos que heredan y solo restringen; árbol interactivo con contenido autorizado; stock físico único compartido entre secciones, con reserva opcional; sección consumidora por consumo; traslados físicos; verificación de temperatura (advertir o impedir); posibles duplicados con decisión del administrador (nunca fusión automática); filtros físicos en dashboard e informes; 7 permisos; auditoría; «Acerca de» (desde la 1.7.1, ventana compacta solo informativa, sin comprobación de actualizaciones, dibujada sobre toda la pantalla mediante una capa modal global) |
| Centro de ayuda | Manuales dentro de la aplicación con buscador (sin tildes), ayuda contextual por pantalla, descarga de PDF y del protocolo, versión instalada e historial de cambios; artículos propios del laboratorio (crear, editar, ocultar, eliminar; permiso `help.manage`) |

## Implementado sin prueba automática

- Scripts PowerShell (`scripts/*.ps1`): escritos siguiendo los de Linux, pero no ejecutados en Windows.
- Certificados propios (`LABSTOCK_TLS=files`): la configuración de Caddy se validó, pero no se probó con un certificado institucional real.
- `update.sh` con git (`git pull`) y `--rollback`: se probó `--local`.

- `/api/docs/` (Swagger UI): carga sus recursos desde Internet; en una red sin salida no se mostrará.
- El respaldo automático diario: la tarea se ejecutó a pedido dentro del contenedor `worker`; no se esperó
  a su disparo por horario.
- Restauración de adjuntos: el guion la contempla, pero aún no existen adjuntos con que probarla.
- Rechazo de solicitudes y de evaluaciones, cancelación y demás estados de órdenes desde la interfaz
  (las reglas tienen pruebas de backend).
- Impresión física de etiquetas: el PDF se generó y revisó en pantalla; no se probó en una impresora.
- Pantallas sin recorrido de navegador: rechazo y cancelación de transferencias, segundo conteo, lote
  encontrado, descarte de reactivos abiertos y diálogo de etiquetas (sus reglas sí tienen pruebas de backend).
- Otras pantallas sin recorrido de navegador: guardar cambios de roles, motivos de egreso, categorías, unidades,
  proveedores, ubicaciones, secciones, usuarios y configuración. Sus endpoints sí están cubiertos en parte
  por las pruebas de backend, pero los formularios no se han ejercitado.

## Pendiente

- Prueba de los scripts PowerShell en un Windows real.
- Prueba de penetración externa.
- Interfaz en inglés (la opción de idioma existe, pero hoy solo hay textos en español).
- Correo con OAuth (Microsoft 365 o Google sin contraseña de aplicación); hoy se usa SMTP con usuario y contraseña.
- `/api/docs/` sin Internet: Swagger UI carga sus recursos desde Internet.

# Registro de funcionalidades — LabStock Manager 0.5.0

Leyenda: **Verificado** = implementado y cubierto por pruebas automáticas que pasan.
**Pendiente** = no implementado. Nada de lo pendiente aparece en la interfaz.

Pruebas: 72 de backend (`backend/tests`, incluye concurrencia real sobre PostgreSQL) y un recorrido de
57 verificaciones en navegador (`e2e/smoke.mjs`). Con Docker Compose se verificó en la versión 0.5.0:
construcción de las imágenes, arranque de los cinco servicios, tareas programadas en el contenedor
`worker`, `backup.sh` y `restore.sh` (se modificaron datos y la restauración los devolvió al estado
respaldado) y el recorrido de navegador completo contra los contenedores (57 de 57 verificaciones, por HTTPS con la
autoridad interna; el navegador debe usar la misma zona horaria que el servidor, `TZ` en `.env`),
`install.sh`, `healthcheck.sh`, `update.sh --local` y `export-ca.sh`.

## Verificado

| Área | Funcionalidad |
|---|---|
| Acceso | Asistente inicial que crea al administrador (sin credenciales predeterminadas, una sola vez); inicio y cierre de sesión; CSRF; bloqueo tras intentos fallidos; cierre por inactividad; política de contraseñas; verificación en dos pasos (TOTP, RFC 6238) opcional u obligatoria por configuración, con QR, códigos de recuperación de un solo uso, anti-repetición, bloqueo por intentos y restablecimiento por un administrador |
| Permisos | Roles predeterminados y personalizados; permisos validados en backend en cada endpoint; restricción por sección; ocultamiento de precios; protección contra escalada de privilegios |
| Catálogo | Productos (ficha completa salvo imagen y adjuntos), categorías y subcategorías, unidades, proveedores, secciones, ubicaciones jerárquicas; desactivación en lugar de eliminación |
| Ingresos | Recepción manual con múltiples lotes, todo o nada; cuarentena automática por producto; advertencia por temperatura incompatible o lote recibido vencido |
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
| Compras | Solicitudes por sección con aprobación o rechazo; sugerencias explicadas por punto de reposición que consideran lo pendiente de recibir; órdenes que consolidan solicitudes de varias secciones; estados borrador → aprobación → enviada → confirmada → parcial o totalmente recibida; recepción contra la orden con aviso de exceso; atraso de entrega; PDF de la orden |
| Informes | 16 informes (inventario, valorizado, vencimientos, bajo mínimo, ingresos, egresos, consumo mensual y por usuario, pérdidas, transferencias, ajustes, trazabilidad por lote, evaluaciones, inventario físico, solicitudes de compra, auditoría) con vista previa y exportación a PDF, Excel y CSV; encabezado institucional, filtros usados, usuario, fecha, numeración y espacio de firmas; restringidos por sección y permiso; cada exportación se audita |
| Estadísticas | Consumo diario, semanal y mensual; por sección, categoría, usuario y motivo; rotación, cobertura, ABC por valor y XYZ por variabilidad; pérdidas; fórmulas visibles junto a cada indicador; exportación de los datos |
| Predicción | Consumo promedio, stock de seguridad, punto de reposición, fecha de agotamiento, fecha y cantidad de pedido recomendadas, riesgo de vencimiento antes del consumo y de sobrestock; explicación por producto; aviso de confiabilidad limitada; nunca genera compras |
| Importación | Productos, proveedores, categorías, ubicaciones, precios y stock inicial desde Excel o CSV; plantillas; asignación de columnas; vista previa; errores por fila; duplicados; todo o nada; el stock inicial entra por el servicio de inventario |
| Respaldos | Automático diario (hora configurable) y manual; base de datos y adjuntos; verificación, SHA-256, retención, registro en la aplicación y notificación de fallos; `restore.sh` con verificación, confirmación y respaldo previo |
| API | Tokens con permisos limitados (solo se guarda su huella; revocables; con vencimiento opcional); no alcanzan usuarios, configuración ni respaldos |
| Dashboard | Indicadores y gráficos calculados de la base de datos; filtros por sección y categoría persistentes |
| Interfaz | Español, modo claro y oscuro, menú lateral contraíble, colores semánticos con icono y texto, filtros persistentes, paginación |
| Configuración | Nombre del laboratorio y del software, color institucional, estrategia de rotación, anticipación de vencimiento, ventana anti-duplicados |
| Despliegue | Docker Compose (PostgreSQL, Redis, backend, worker, Caddy); `install.sh` repetible con claves aleatorias; `start.sh`, `stop.sh`, `backup.sh`, `restore.sh`, `healthcheck.sh`, `update.sh` (respaldo verificado y reversión), `export-ca.sh`; registro en `logs/scripts.log`; datos de demostración (`seed_demo`); esquema OpenAPI en `/api/schema/` |
| HTTPS | Caddy con autoridad certificadora interna (exportable para los clientes) o certificados propios; acceso por nombre e IP; HSTS; redirección de HTTP a HTTPS en el puerto 443 |
| Documentación | Manuales 00–20, historial de cambios, protocolo de validación (34 pruebas, Excel descargable); HTML y PDF generados con `scripts/build-docs.py` |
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

- **Fase 3 (resto):** envío de alertas por correo y resúmenes periódicos; anticipación de vencimiento por
  producto, categoría o sección; conversiones entre unidades; plantillas de etiqueta editables; conteos
  cíclicos programados; devolución de una transferencia en tránsito; alerta de consumo inusual.
- **Fase 4 (resto):** formularios de evaluación configurables por tipo de reactivo; evaluación de
  proveedores; cotizaciones y comparación de precios; adjuntar facturas y guías; envío de órdenes por
  correo; autorización obligatoria cuando se recibe más de lo ordenado (hoy solo advierte).
- **Fase 5 (resto):** todo el motor de personalización de la sección 36 (campos, formularios, módulos,
  dashboards e informes configurables, flujos, automatizaciones, terminología); programación y envío de
  informes por correo; importación de usuarios y de lotes sin stock; adjuntos e imágenes; tipos de cambio;
  estacionalidad en la predicción; consumo por equipo o metodología; copia de respaldos fuera del servidor
  y su cifrado (hoy quedan en la carpeta `backups` del servidor: cópiela a otro medio).
- **Fase 6 (resto):** recorridos guiados y asistentes de configuración dentro del centro de ayuda; asistente
  inicial completo de la sección 37.7 (logotipo, idioma, moneda, secciones, correo, respaldos); prueba de los
  scripts PowerShell en Windows; prueba de penetración externa.

# Registro de funcionalidades — LabStock Manager 0.3.0

Leyenda: **Verificado** = implementado y cubierto por pruebas automáticas que pasan.
**Pendiente** = no implementado. Nada de lo pendiente aparece en la interfaz.

Pruebas: 53 de backend (`backend/tests`, incluye concurrencia real sobre PostgreSQL) y un recorrido de
40 verificaciones en navegador (`e2e/smoke.mjs`). El despliegue con Docker Compose se verificó con la
versión 0.1.0. Las imágenes de las versiones 0.2.0 y 0.3.0 (incluido el servicio `worker`) no se han
reconstruido ni probado en contenedores: Docker Hub limitó las descargas en el entorno de desarrollo.

## Verificado

| Área | Funcionalidad |
|---|---|
| Acceso | Asistente inicial que crea al administrador (sin credenciales predeterminadas, una sola vez); inicio y cierre de sesión; CSRF; bloqueo tras intentos fallidos; cierre por inactividad; política de contraseñas |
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
| Dashboard | Indicadores y gráficos calculados de la base de datos; filtros por sección y categoría persistentes |
| Interfaz | Español, modo claro y oscuro, menú lateral contraíble, colores semánticos con icono y texto, filtros persistentes, paginación |
| Configuración | Nombre del laboratorio y del software, color institucional, estrategia de rotación, anticipación de vencimiento, ventana anti-duplicados |
| Despliegue | Docker Compose (PostgreSQL, Redis, backend, Caddy); `install.sh` repetible con claves aleatorias; `start.sh`, `stop.sh`; `backup.sh` con verificación; datos de demostración (`seed_demo`); esquema OpenAPI en `/api/schema/` |

## Implementado sin prueba automática

- `/api/docs/` (Swagger UI): carga sus recursos desde Internet; en una red sin salida no se mostrará.
- Generación programada de alertas (Celery, cada hora): probada ejecutando el worker con beat fuera de
  Docker; no dentro del contenedor `worker`.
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
- **Fase 5:** estadísticas (ABC/XYZ, rotación, cobertura), predicción de reposición; informes PDF y Excel;
  importación masiva; adjuntos e imágenes; tipos de cambio; respaldos programados y restauración;
  tokens de API; todo el motor de personalización de la sección 36.
- **Fase 6:** 2FA; HTTPS con certificados internos; scripts PowerShell y `update`, `restore`,
  `healthcheck`; manuales 01–20 en Markdown, PDF y HTML; centro de ayuda integrado; protocolo de validación.
- Restauración de respaldos: el respaldo se genera y verifica, pero la restauración no está guionizada ni probada.

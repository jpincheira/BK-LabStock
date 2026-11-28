# Registro de funcionalidades — LabStock Manager 0.1.0

Leyenda: **Verificado** = implementado y cubierto por pruebas automáticas que pasan.
**Pendiente** = no implementado. Nada de lo pendiente aparece en la interfaz.

Pruebas: 34 de backend (`backend/tests`, incluye concurrencia real sobre PostgreSQL) y un recorrido de
28 verificaciones en navegador (`e2e/smoke.mjs`), ejecutado contra el entorno de desarrollo y contra el
despliegue con Docker Compose.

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
| Dashboard | Indicadores y gráficos calculados de la base de datos; filtros por sección y categoría persistentes |
| Interfaz | Español, modo claro y oscuro, menú lateral contraíble, colores semánticos con icono y texto, filtros persistentes, paginación |
| Configuración | Nombre del laboratorio y del software, color institucional, estrategia de rotación, anticipación de vencimiento, ventana anti-duplicados |
| Despliegue | Docker Compose (PostgreSQL, Redis, backend, Caddy); `install.sh` repetible con claves aleatorias; `start.sh`, `stop.sh`; `backup.sh` con verificación; datos de demostración (`seed_demo`); esquema OpenAPI en `/api/schema/` |

## Implementado sin prueba automática

- `/api/docs/` (Swagger UI): carga sus recursos desde Internet; en una red sin salida no se mostrará.
- Pantallas sin recorrido de navegador: guardar cambios de roles, motivos de egreso, categorías, unidades,
  proveedores, ubicaciones, secciones, usuarios y configuración. Sus endpoints sí están cubiertos en parte
  por las pruebas de backend, pero los formularios no se han ejercitado.

## Pendiente

- **Fase 3:** etiquetas e impresión; transferencias entre secciones; reactivos abiertos y consumo parcial
  por unidad, conversiones de unidades; centro de notificaciones y correo; inventario físico y ajustes.
- **Fase 4:** formularios de evaluación de lotes e informe PDF; retiro de lotes con localización;
  evaluación de proveedores; solicitudes y órdenes de compra; recepción contra orden de compra.
- **Fase 5:** estadísticas (ABC/XYZ, rotación, cobertura), predicción de reposición; informes PDF y Excel;
  importación masiva; adjuntos e imágenes; tipos de cambio; respaldos programados y restauración;
  tokens de API; todo el motor de personalización de la sección 36.
- **Fase 6:** 2FA; HTTPS con certificados internos; scripts PowerShell y `update`, `restore`,
  `healthcheck`; manuales 01–20 en Markdown, PDF y HTML; centro de ayuda integrado; protocolo de validación.
- Restauración de respaldos: el respaldo se genera y verifica, pero la restauración no está guionizada ni probada.

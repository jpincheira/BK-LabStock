# 11. Personalización

## 11.1 Lo que ya puede personalizarse sin programar

| Qué | Dónde | Ejemplo de laboratorio clínico |
|---|---|---|
| Nombre del laboratorio y del software | Configuración → Institución | «Laboratorio Clínico BK», «Inventario BK» |
| Color institucional | Configuración → Institución | `#0f766e` |
| Modo claro u oscuro | Icono de sol/luna (por usuario) | |
| Estrategia FEFO o FIFO, días de alerta de vencimiento, ventana anti-duplicados, descuento automático | Configuración → Reglas de inventario | Alerta a 60 días en Microbiología |
| Exigir verificación en dos pasos | Configuración → Seguridad | |
| Retención de respaldos | Configuración | 60 días |
| Roles y permisos | Usuarios y permisos → Roles | Rol «Operador con bajas» |
| Secciones, ubicaciones, categorías, unidades | Catálogo | Repisa dentro de un refrigerador |
| Listas de opciones (motivos de egreso) | Catálogo → Categorías y listas | Motivo «Control de calidad externo» |
| Menú lateral | Se ajusta solo a los permisos de cada rol | Un operador no ve Administración |
| Filtros de cada pantalla | Se recuerdan por usuario y pantalla | |

**Elementos protegidos:** el rol Superadministrador, las listas requeridas por el sistema y los motivos
usados en movimientos históricos no se eliminan (se desactivan) para no romper la trazabilidad. El stock,
el libro de movimientos y la auditoría no son configurables: son las garantías de integridad del sistema.

## 11.2 Motor de personalización Low-Code (pendiente)

La especificación (sección 36) pide un motor completo: campos y formularios personalizados, reglas
condicionales, campos calculados, módulos propios, renombrar módulos y términos, editar el menú,
dashboards e informes configurables, flujos de aprobación, automatizaciones y versionado de la
configuración con restauración.

**Ninguna de esas funciones está disponible todavía.** Este tutorial (sección 37.15) se escribirá con
procedimientos paso a paso y ejemplos cuando el motor exista. El avance se registra en `docs/ESTADO.md`.

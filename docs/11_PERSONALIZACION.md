# 11. Personalización

LabStock se adapta al laboratorio **sin programar y sin reiniciar**: campos y formularios propios,
módulos nuevos con su flujo de aprobación, automatizaciones, informes y tableros, nombres, menú y
apariencia. Todo se configura en **Administración → Personalización** (permiso `custom.manage`) y cada
cambio queda en el **Historial de configuración**, desde donde puede compararse y revertirse.

Lo que **no** es configurable, por diseño: el cálculo del stock, el libro de movimientos inmutable, la
auditoría y las reglas de seguridad (stock nunca negativo, bloqueo de vencidos, FEFO con justificación).
Ninguna personalización puede saltarse los permisos ni el alcance por sección.

## 11.1 Qué puede personalizarse

| Qué | Dónde | Ejemplo |
|---|---|---|
| Nombre del laboratorio y del software, color, moneda | Configuración → Institución | «Inventario BK», `#0f766e`, CLP |
| Logotipo, ícono, color secundario, densidad, tamaño de letra, modo oscuro por defecto | Personalización → Apariencia | Logo en el menú y en la pantalla de acceso |
| Campos propios en 13 entidades | Personalización → Campos y formularios | «Requiere cadena de frío» en productos |
| Orden y grupos de los formularios | Personalización → Campos y formularios | Pestaña «Calidad» en lotes |
| Módulos nuevos con estados y permisos | Personalización → Módulos propios | Mantención de equipos |
| Reglas automáticas | Personalización → Automatizaciones | Avisar si un lote llega sobre 8 °C |
| Nombres de la interfaz | Personalización → Terminología | «Producto» → «Insumo» |
| Menú lateral | Personalización → Menú | Ocultar Cotizaciones; renombrar «Consumos» |
| Ajustes por sección | Personalización → Ajustes por sección | Ventana anti-duplicados de 10 s en Urgencia |
| Informes propios | Análisis → Diseñador de informes | Stock por familia de reactivo |
| Tableros | Operación → Mis tableros | Tablero del jefe de Microbiología |
| Vistas de listados | Botones «Vistas» y «Columnas» de cada listado | «Vencen este mes, solo Hematología» |
| Roles, permisos individuales | Usuarios y permisos | Ver 6.5 |

## 11.2 Campos personalizados

Entidades: productos, lotes, ingresos, egresos/consumos, transferencias, proveedores, órdenes y
solicitudes de compra, evaluaciones de calidad, ubicaciones, secciones, usuarios, inventarios físicos y
los módulos propios.

**Crear un campo.** Personalización → Campos y formularios → elija la entidad → **Nuevo campo**:

1. *Nombre visible* (el identificador interno se propone solo: minúsculas y guion bajo; se usa en
   fórmulas, filtros, importaciones y la API, y no puede cambiarse cuando el campo tiene datos).
2. *Tipo*: texto corto o largo, texto enriquecido, número entero o decimal, porcentaje, moneda, fecha,
   hora, fecha y hora, casilla, interruptor Sí/No, lista desplegable, selección múltiple, botones de
   opción, correo, teléfono, dirección web, código de barras, código QR, archivo adjunto, imagen, campo
   calculado, autoincremental, relación con otro registro, tabla de datos, firma o aprobación, solo lectura.
3. *Grupo o pestaña*, ancho (un tercio, dos tercios, completo), descripción y texto de ayuda.
4. *Validaciones*: obligatorio, valor único, mínimo y máximo, largo máximo, formato (expresión regular con
   su mensaje), rango de fechas; para listas, opciones propias (con color) o una **lista centralizada** de
   Categorías y listas; para autoincrementales, prefijo y dígitos (`INS-0001`).
5. *Condiciones*: **Mostrar solo si** y **Obligatorio si** (fórmulas, 11.11).
6. *Alcance*: solo en algunas secciones o categorías de producto.
7. *Seguridad*: permiso para ver y permiso para editar (p. ej. un «Costo interno» visible solo con
   `products.view_prices`). Quien no tiene el permiso no ve el campo en pantallas, informes ni API.
8. *Uso*: columna en listados, disponible en filtros, en informes y exportaciones, en etiquetas.

El servidor valida todo al guardar —desde la interfaz, la API o la importación masiva—, recalcula los
campos calculados y asigna los autoincrementales. Los campos marcados «columna» y «filtro» aparecen en los
listados; en la API se filtran con `?cf_<identificador>=valor` (también `__gte`, `__lte`, `__contains`).
La importación masiva agrega una columna por campo con el nombre visible del campo.

**Modificar sin perder datos.** El editor muestra el **impacto** del campo: cuántos registros tienen
datos y qué fórmulas, automatizaciones, informes, tableros o plantillas de etiqueta lo usan. Un campo
con datos no puede cambiar de tipo ni de identificador. **Archivar** oculta el campo y conserva los
valores (puede restaurarse); solo un campo sin datos se elimina.

**Ejemplos de laboratorio clínico:**

| Entidad | Campo | Tipo y regla |
|---|---|---|
| Producto | Requiere cadena de frío | Interruptor |
| Lote | Temperatura de llegada (°C) | Decimal, visible si `producto.requiere_frio = verdadero` |
| Lote | N.º de certificado de análisis | Texto, obligatorio si `categoria.name = 'Calibradores'` |
| Producto | Costo por determinación | Calculado: `reference_price / tests_per_kit` |
| Egreso | Equipo en que se usó | Relación con el módulo «Equipos» |
| Proveedor | Registro sanitario | Texto con formato `^[A-Z]{2}-\d{4}$` |

## 11.3 Formularios

En la misma pestaña, los campos se ordenan **arrastrándolos**, también de un grupo a otro. Cada grupo
puede presentarse como sección, pestaña o bloque desplegable y llevar instrucciones para el usuario.
**Vista previa** permite probar las condiciones y los cálculos sin guardar nada. El orden queda en el
historial.

## 11.4 Módulos personalizados

Para registros que el sistema no trae: mantención y calibración de equipos, control diario de
temperatura de refrigeradores, no conformidades, préstamos de reactivos entre laboratorios…

1. Personalización → **Módulos propios → Nuevo módulo**: nombre, código (dirección `/m/<código>` y
   permisos), prefijo de numeración (`EQ-00001`), ícono, posición en el menú y si los registros
   pertenecen a una sección.
2. **Estados**: nombre, color, significado (normal, pendiente de aprobación, aprobado, rechazado),
   inicial y finales.
3. **Transiciones**: desde → hacia, texto del botón, quién puede (quien ve el módulo, quien edita o quien
   aprueba), si exige comentario, a quién notifica (creador, editores o aprobadores) y una condición
   opcional (p. ej. `resultado = 'conforme'`).
4. **Campos**: botón *Campos* del módulo (mismas opciones que 11.2).
5. Asigne los permisos *Módulos personalizados* a los roles en Usuarios y permisos.

El módulo aparece en el menú, grupo *Módulos*, con listado, filtros, vistas guardadas, adjuntos,
historial de estados y auditoría. Sus datos están disponibles en el diseñador de informes y en los
tableros. Un módulo con registros no se elimina: se archiva.

**Ejemplo — Mantención de equipos:** estados *Programada → Realizada → Verificada*; campos *Equipo*
(lista), *Fecha programada*, *Técnico*, *Resultado* (conforme / no conforme), *Informe* (archivo);
transición *Verificar* solo para aprobadores, con comentario obligatorio; automatización semanal que
avisa de las mantenciones vencidas.

## 11.5 Automatizaciones y tareas

Una automatización es **evento → condición → acciones**.

| Eventos | |
|---|---|
| Inmediatos | creación de un producto, recepción de un lote, registro de un consumo, cambio de un campo personalizado, cambio de estado de calidad de un lote, aprobación o rechazo, creación o cambio de estado de un registro de módulo, fin de una sesión de consumo |
| Programados (revisión cada hora) | diario, semanal, stock bajo un umbral (o el stock mínimo de cada producto), proximidad de vencimiento |

**Acciones:** notificar en el sistema, enviar correo (con un informe adjunto si se desea), crear una
solicitud de compra, crear una tarea, cambiar el estado de un registro de módulo, asignar un campo y
llamar a un webhook. En títulos y mensajes, `{campo}` inserta valores: `Lote {lot_number} llegó a
{temperatura} °C`.

**Destinatarios:** roles, responsables de la sección del registro, quien lo registró y correos
adicionales; siempre limitados a quienes tienen acceso a la sección.

**Protecciones:** cada regla tiene un período de **no repetición** por registro (24 h por defecto); una
acción que dispara otra regla se encadena como máximo tres niveles; los webhooks solo pueden llamar a los
hosts autorizados en *Integraciones*. Cada ejecución (correcta, omitida o fallida) queda en el registro
de la regla. **Probar** evalúa la condición sin ejecutar acciones.

**Tareas** (Operación → Tareas): pendientes asignados a una persona o a un rol, con vencimiento y
enlace al registro; los crean las automatizaciones o los usuarios.

## 11.6 Diseñador de informes

Análisis → **Diseñador de informes** (permiso `custom.design`):

1. Fuente de datos: existencias, lotes, productos, movimientos, ingresos, órdenes de compra o un módulo
   propio. Las columnas disponibles incluyen los campos personalizados marcados «en informes».
2. Columnas en el orden deseado, filtros fijos (las fechas admiten `hoy`, `hoy+30`, `hoy-7`),
   agrupación con totales (cantidad, suma, promedio, mínimo, máximo, distintos) y orden.
3. Orientación del PDF y espacio para firmas. **Vista previa** muestra las primeras filas.

Al guardar, el informe aparece en **Informes** junto a los del sistema, con exportación a PDF, Excel y
CSV, envío por correo y programación. Siempre se ejecuta con los permisos y secciones de quien lo abre:
dos usuarios pueden ver resultados distintos del mismo informe.

## 11.7 Tableros

Operación → **Mis tableros** → *Nuevo tablero*. Widgets: indicador (un número), gráfico de barras o
de línea, tabla, texto, lotes próximos a vencer, stock bajo el mínimo, notificaciones,
tareas y aprobaciones pendientes. Los indicadores y gráficos usan las mismas fuentes del diseñador de
informes. Cada usuario crea tableros personales; con `custom.design` pueden compartirse con todos o con
algunos roles. Un tablero puede marcarse como predeterminado.

## 11.8 Terminología, menú, apariencia y ajustes por sección

- **Terminología:** pares *término del sistema → término del laboratorio*. Se aplica a menú, títulos,
  columnas y etiquetas de los formularios, respetando mayúscula inicial y plurales simples.
- **Menú:** activar o desactivar módulos, renombrarlos, cambiar su orden y limitar qué roles los ven
  (además de los permisos). Configuración, Personalización y Ayuda no pueden desactivarse.
- **Apariencia:** logotipo (hasta 300 KB), color secundario, densidad de tablas y formularios, tamaño de
  letra, modo oscuro por defecto y recorridos guiados.
- **Icono del sistema (1.5.0):** Administración → Apariencia → *Icono del sistema*. PNG, ICO o SVG (el SVG
  se sanea: sin scripts, eventos ni enlaces externos), de 16 a 1024 px, aproximadamente cuadrado y de
  hasta 512 KB; se admite fondo transparente. Vista previa a 16, 32 y 64 px y en una pestaña simulada
  antes de guardar. Se usa en las pestañas del navegador, accesos directos, la aplicación instalable (PWA)
  y la bandeja de Windows. Es independiente del logotipo. *Restaurar predeterminado* vuelve al icono azul.
- **Tema institucional (1.5.0):** colores centralizados en variables (principal, secundario, menú lateral,
  acento y superficie). *Aplicar tema institucional* fija la paleta azul de Laboratorio Barnafi Krause;
  cada color puede ajustarse después. El menú lateral puede ser institucional (azul oscuro) o claro. Los
  colores de estado (verde éxito, ámbar advertencia, rojo error) no cambian. Al actualizar se conservan
  los colores elegidos por la institución.
- **Ajustes por sección:** ventana anti-duplicados, descuento automático al leer, anticipación de
  vencimiento y estrategia de rotación propios de cada sección; vacío = valor institucional.

## 11.9 Historial de cambios, exportación e importación

Administración → **Historial de configuración** (permiso `custom.history`): cada versión de campos,
formularios, módulos, automatizaciones, informes, tableros y ajustes, con fecha, autor y motivo (el
campo *Motivo del cambio* de cada editor). **Comparar** muestra qué cambió respecto de la versión
anterior; **Restaurar** aplica una versión anterior (pide motivo y genera una versión nueva, de modo que
también puede deshacerse).

**Exportar configuración** descarga un JSON con toda la personalización (sin datos de inventario ni
usuarios). **Importar** muestra primero qué se creará, modificará o quedará igual; nada se aplica hasta
confirmar con un motivo, y nada se elimina. Útil para replicar la configuración en un servidor de
pruebas o en otra sede.

## 11.10 Vistas guardadas y columnas

En cada listado, **Columnas** elige qué columnas ver (se recuerda por usuario) y **Vistas** guarda la
combinación actual de filtros y columnas con un nombre. Una vista puede marcarse como predeterminada
(se aplica al abrir la pantalla) y, con `custom.manage`, compartirse con todos.

## 11.11 Fórmulas y condiciones

Se usan en campos calculados, condiciones de visibilidad u obligatoriedad, transiciones y
automatizaciones. Se evalúan con un intérprete propio: no pueden ejecutar código ni acceder a otros datos.

| Elemento | Sintaxis |
|---|---|
| Campos | su identificador: `pruebas_por_kit`, `expiry_date`; de registros relacionados: `product.name`, `categoria.name` |
| Números y textos | `10`, `2,5`, `'conforme'` |
| Operadores | `+ - * / %`, `= != < > <= >=`, `y`, `o`, `no` |
| Constantes | `verdadero`, `falso`, `nulo` |
| Funciones | `hoy()`, `dias(fecha)` (días que faltan), `dias(desde, hasta)`, `sumar_dias(fecha, n)`, `si(cond, a, b)`, `redondear(x, dec)`, `min(…)`, `max(…)`, `abs(x)`, `vacio(x)`, `contiene(texto, buscado)`, `numero(x)`, `texto(x)`, `anio(fecha)`, `mes(fecha)` |

Ejemplos: `dias(expiry_date) <= 30` · `si(stock < 5, 'Bajo', 'OK')` · `temperatura > 8 y requiere_frio`
· `sumar_dias(fecha_apertura, 28)`. Una división por cero da vacío. El botón **Probar** del editor valida
la fórmula y lista los campos disponibles.

## 11.12 Buenas prácticas

- Pruebe los cambios grandes primero en un servidor de pruebas y trasládelos con exportar/importar.
- Escriba siempre el motivo del cambio: es lo que leerá un auditor.
- Prefiera listas centralizadas para opciones que se repiten en varios campos.
- Use «Archivar» en vez de eliminar; no reutilice identificadores de campos archivados.
- Mantenga pocas automatizaciones con notificaciones: demasiados avisos hacen que se ignoren.

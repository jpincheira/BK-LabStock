# 29. Organización del laboratorio y almacenamiento compartido (1.7.0)

Desde la versión 1.7.0, secciones, infraestructura, unidades de almacenamiento y ubicaciones se administran en
un solo módulo: **Organización del laboratorio**. Lo usan por igual el inventario de reactivos e insumos y el
almacenamiento de muestras.

> **La sección identifica quién utiliza o administra un elemento. La ubicación identifica dónde se encuentra
> físicamente. Ambas son independientes, pero relacionables.**

Un refrigerador, un congelador o una bodega se registra **una sola vez**, aunque lo usen varias secciones. Y un
reactivo que usan varias secciones es **un único stock físico**: no se duplica por sección.

## 29.1 Conceptos

| Concepto | Qué es | Ejemplos |
|---|---|---|
| **Sección** | Unidad funcional del laboratorio. Dice **quién** usa o administra un reactivo, un rack o una muestra. No es un lugar. | Biología Molecular, Inmunología, Microbiología |
| **Infraestructura física** | Dónde está instalada una unidad. Todos los niveles son opcionales. | Sede, edificio, piso, área física, sala, bodega |
| **Unidad de almacenamiento** | Equipo o espacio donde se guardan cosas. | Refrigerador, congelador, ultracongelador, cámara, bodega, armario, estantería, gabinete, contenedor |
| **Ubicación o compartimento** | División interna de una unidad, con los niveles que se necesiten. | Estante, cajón, bandeja, posición |

Ruta física completa de ejemplo: `Laboratorio Central → Primer piso → Refrigerador 01 → Estante 02`.

Menú **Organización del laboratorio**:

| Pantalla | Para qué | Permiso para verla |
|---|---|---|
| Secciones | Crear y editar las secciones | `sections.manage` |
| Infraestructura física | Sedes, edificios, pisos, áreas, salas y bodegas | `organization.view` |
| Unidades de almacenamiento | Lista de unidades, alta, edición, etiquetas y revisión de duplicados | `organization.view` |
| Ubicaciones y compartimentos | Árbol interactivo con el contenido de cada lugar | `organization.view` |

Las pantallas anteriores **Catálogo → Ubicaciones**, **Catálogo → Secciones** y **Muestras → Equipos y
ubicaciones** ya no aparecen en el menú. Sus direcciones (`/ubicaciones`, `/secciones`,
`/muestras/ubicaciones`) redirigen al módulo nuevo, de modo que los marcadores guardados siguen funcionando.

## 29.2 Secciones

Igual que en versiones anteriores (código, nombre, sección superior, responsables, correos de alerta). La
sección ya no «contiene» ubicaciones: una ubicación puede servir a una, a varias o a todas las secciones.

## 29.3 Infraestructura física

**Organización del laboratorio → Infraestructura física → Nuevo nivel.** Elija el tipo (sede, edificio, piso,
área física, sala o bodega), un código, un nombre y, si corresponde, el nivel que lo contiene. Use solo los
niveles que su institución necesite: un laboratorio pequeño puede no registrar ninguno.

Un nivel no se puede desactivar mientras contenga unidades activas con existencias o racks.

## 29.4 Unidades de almacenamiento

**Organización del laboratorio → Unidades de almacenamiento → Nueva unidad.**

| Campo | Notas |
|---|---|
| Tipo, código, nombre | El código es único. |
| Ubicación en la infraestructura | Opcional. |
| **Modalidad de uso** | **Uso general:** cualquier sección. **Uso compartido:** dos o más secciones elegidas. **Uso exclusivo:** exactamente una sección. |
| **Finalidad** | Reactivos e insumos, muestras biológicas, ambos u otros materiales. Define qué se puede guardar; es independiente de la modalidad de uso. |
| Temperatura nominal, mínima y máxima | Opcionales (una bodega o un armario pueden no tenerlas). Es una característica declarada, **no una medición**: las lecturas manuales están en Gestión técnica → Temperaturas. |
| Otras condiciones | Texto libre (p. ej. «Protegido de la luz»). |
| Marca, modelo, serie, responsables, descripción, observaciones | Opcionales. |
| Estado operativo y activo | Una unidad desactivada sigue en el historial y no admite nuevos almacenamientos. |

**Etiqueta:** el botón **Etiqueta** genera un PDF con el nombre, la ruta y un código de barras propio de la
unidad o del compartimento (se asigna la primera vez que se imprime).

**Ejemplos de modalidad**

| Caso | Configuración |
|---|---|
| Bodega común de consumibles | Tipo *Bodega*, **Uso general**, finalidad *Reactivos e insumos*, sin temperatura |
| Refrigerador que comparten dos secciones | Tipo *Refrigerador*, **Uso compartido** con *Biología Molecular* e *Inmunología*, 2–8 °C |
| Congelador de una sola sección | Tipo *Congelador*, **Uso exclusivo** de *Genética* |
| Congelador de muestras de todo el laboratorio | Tipo *Congelador*, **Uso general**, finalidad *Muestras biológicas* |

## 29.5 Ubicaciones y compartimentos

**Organización del laboratorio → Ubicaciones y compartimentos** muestra el árbol completo. Con él puede:

- **Expandir y contraer** niveles (los botones de la esquina expanden o contraen todo).
- **Buscar** por nombre o código, y **filtrar** por tipo de unidad, temperatura, sección autorizada,
  finalidad y ocupación (vacías u ocupadas). «Ver desactivadas» incluye lo que ya no se usa.
- Seleccionar cualquier elemento para ver su **ruta completa**, quién puede usarlo, qué puede almacenar, su
  temperatura nominal y su **contenido**.
- **Crear** una ubicación interior, **editar**, imprimir la **etiqueta** y **desactivar**.

Un compartimento **hereda** las restricciones de su unidad (secciones, finalidad, temperatura) y solo puede
**restringirlas más**: por ejemplo, un cajón exclusivo de Inmunología dentro de un refrigerador compartido.
No puede autorizar una sección o una finalidad que la unidad no admite.

**Contenido de una unidad o compartimento** (pestañas): Resumen, Reactivos e insumos, Lotes y existencias,
Racks, Muestras, Compartimentos e Historial. Solo aparecen las pestañas que corresponden a su finalidad.
Cada usuario ve **únicamente lo que está autorizado a ver**: compartir un refrigerador con otra sección no
muestra sus reactivos, lotes, racks ni muestras. Las cantidades se muestran por producto, cada una en su
unidad de medida; no se suman unidades distintas.

## 29.6 Catálogo: quién usa cada producto

En **Catálogo de reactivos → producto → Secciones que utilizan este producto** se elige de forma explícita:

- **Todas las secciones** (uso general),
- **Una sección** (uso exclusivo), o
- **Varias secciones** (uso compartido).

La **ubicación física predeterminada** del producto es una sugerencia para los ingresos. Las existencias
reales pueden estar en otras ubicaciones y trasladarse.

**Compartir una ubicación no autoriza a usar un producto.** Si un reactivo exclusivo de Biología Molecular
está en un refrigerador compartido con Inmunología, Inmunología no puede verlo, consumirlo ni modificarlo.

## 29.7 Stock compartido y consumo por sección

Las secciones autorizadas para un producto comparten **un mismo saldo físico**. Ejemplo:

| Movimiento | Cantidad | Saldo físico |
|---|---|---|
| Ingreso a la Bodega de plásticos | +100 | 100 |
| Consumo de Biología Molecular | −20 | 80 |
| Consumo de Inmunología | −10 | 70 |
| Consumo de Microbiología | −5 | **65** |

Las tres secciones ven 65 disponibles. El informe **Consumo por sección** muestra 20, 10 y 5.

**Registrar un consumo.** En **Consumos**, la franja «Sección consumidora» indica a nombre de qué sección se
descuenta:

- Con una sola sección, se asigna sola.
- Con varias, se usa su sección predeterminada. Puede cambiarla en el selector y queda activa durante toda
  la sesión de escaneo; no hay que elegirla en cada lectura.
- Si el stock está reservado a una sección (ver 29.11), el consumo se registra a esa sección.

Se mantienen la rotación FEFO, la prevención de lecturas duplicadas, las alertas de vencimiento y las
funciones de la lista de consumos (descargar, enviar por correo y limpiar).

En **Movimientos** hay una columna y un filtro de sección consumidora. Los consumos anteriores a la 1.7.0
aparecen como **«No determinada»** cuando no se puede saber con certeza qué sección los hizo.

## 29.8 Ingresos y traslados físicos

- **Ingresos:** se elige una ubicación de la estructura central. Solo se ofrecen las que la sección puede
  usar y que admiten reactivos. Si el producto tiene ubicación predeterminada, se propone.
- **Traslado físico** (permiso `inventory.relocate`): en **Inventario** o en la pestaña *Lotes y existencias*
  de una ubicación, botón **Trasladar**. Se indica el destino, la cantidad, el motivo y, si se quiere, una
  observación. Queda registrado quién lo hizo y cuándo, y aparece en el informe *Traslados físicos*. Un
  traslado **no cambia** las secciones autorizadas del producto ni el stock total.

La **transferencia entre secciones** (menú Transferencias) sigue existiendo para el stock reservado a una
sección.

## 29.9 Verificación de condiciones

Antes de almacenar o trasladar, el sistema comprueba:

| Comprobación | Resultado |
|---|---|
| La ubicación está activa y operativa | Bloqueo |
| Su finalidad admite ese tipo de elemento (reactivos o muestras) | Bloqueo |
| La sección está autorizada en la ubicación | Bloqueo |
| Capacidad del compartimento, cuando se definió en racks (al ubicar un rack) | Bloqueo |
| Temperatura requerida por el producto frente a la de la ubicación | **Advertencia** o **bloqueo**, según la política |

La política de temperatura se elige al pie de **Unidades de almacenamiento** (requiere `settings.manage`):
*Advertir y pedir confirmación* (predeterminada; la confirmación queda registrada) o *Impedir el
almacenamiento*. Es el ajuste `storage_temperature_policy` (`warn` o `block`). Si la ubicación no tiene
temperatura declarada, no hay advertencia.

## 29.10 Muestras

El módulo de muestras usa las mismas unidades y compartimentos. En una unidad autorizada para muestras
pueden convivir racks de distintas secciones; cada rack conserva su **sección responsable**. Al trasladar un
rack se mantienen su identificador, su sección, su numeración y la posición de cada muestra; la búsqueda
muestra enseguida la nueva ubicación. El destino debe admitir muestras y estar autorizado para la sección
del rack.

## 29.11 Stock reservado y stock compartido

Cada existencia es **compartida** (la pueden consumir todas las secciones autorizadas para el producto) o
está **reservada a una sección**:

- Lo que ingresa a una ubicación de **uso exclusivo** queda reservado a esa sección.
- Lo que ingresa a una ubicación de uso general o compartido queda como stock compartido.
- Las existencias que venían de la versión 1.6.0 **siguen reservadas a su sección**: nada cambia de dueño al
  actualizar.

Para convertir en compartidas las existencias reservadas de una unidad o compartimento: selecciónelo en el
árbol y, en *Resumen*, use **Liberar como stock compartido** (permiso `organization.restrictions_manage`).
Se pide un motivo y queda en la auditoría. No cambia cantidades, lotes ni ubicaciones.

## 29.12 Posibles duplicados

Si una misma unidad física figuraba dos veces (por ejemplo, un refrigerador registrado en dos secciones, o
en inventario y en muestras), **Unidades de almacenamiento** muestra el aviso «Revisar posibles
duplicados». **El sistema nunca fusiona por nombre.** Para cada par, un administrador decide:

- **Son lugares distintos:** el par deja de proponerse.
- **Son el mismo lugar…:** se elige la unidad que se conserva y se confirma. La otra pasa a ser un
  compartimento de la primera. No se suman saldos ni se alteran lotes, racks o movimientos.

## 29.13 Dashboard e informes

El **Dashboard** permite filtrar por sección y, por separado, por sede, edificio, piso, unidad,
compartimento, modalidad de uso, categoría, marca y temperatura. Los filtros se pueden combinar y **se
conservan** al actualizarse la pantalla sola. El stock compartido se cuenta **una sola vez**.

Informes nuevos (PDF, Excel y CSV): existencias por ubicación, existencias por unidad de almacenamiento,
existencias compartidas, existencias exclusivas, vencimientos por ubicación, consumo por sección, consumo de
productos compartidos, consumo por producto, por categoría y por marca, traslados físicos, racks por unidad,
ocupación de racks y muestras por sección.

## 29.14 Permisos

| Permiso | Permite |
|---|---|
| `organization.view` | Ver infraestructura, unidades y ubicaciones |
| `organization.infrastructure_manage` | Administrar la infraestructura física |
| `organization.units_manage` | Crear y editar unidades de almacenamiento |
| `organization.compartments_manage` | Crear y editar ubicaciones y compartimentos |
| `organization.restrictions_manage` | Cambiar secciones autorizadas, finalidad y temperatura; integrar duplicados; liberar reservas |
| `organization.deactivate` | Desactivar y reactivar |
| `inventory.relocate` | Trasladar existencias entre ubicaciones físicas |

Al actualizar, cada rol recibe los permisos equivalentes a lo que ya podía hacer (29.16). Todo se valida en
el servidor, no solo en la pantalla. Cada creación, cambio, desactivación, traslado, integración y liberación
queda en **Auditoría** con el usuario, la fecha y los valores anterior y nuevo.

**Desactivar** una unidad o un compartimento con existencias o racks activos no está permitido: el sistema
indica qué contiene y pide trasladarlo antes. Nada se elimina físicamente.

## 29.15 «Acerca de»

Al final del menú lateral, inmediatamente después de **Ayuda** (desde la 1.9.0 forma parte del menú y se
desplaza con él; ya no es un pie fijo), **Acerca de** (disponible para cualquier usuario) abre una ventana
compacta y solo informativa. Con el menú expandido, debajo del acceso se ve `BK-LabStock · vX.Y.Z`, que también
la abre.

Desde la **1.7.1** la ventana muestra únicamente:

- el logotipo, el nombre **BK-LabStock**, «Gestión de inventario y muestras» y la **versión instalada**;
- la autoría: «Conceptualización y dirección del proyecto por **TM. Jorge Pincheira Torres**»;
- «Desarrollo asistido por IA»: **ChatGPT** y **Claude** (herramientas empleadas; sus fabricantes no patrocinan
  ni avalan el software);
- una fila con el **repositorio en GitHub**, que se abre en una pestaña nueva;
- el pie con el copyright y el país de origen.

La identificación de BK-LabStock y los créditos se conservan aunque la institución personalice el nombre o el
logotipo. Todo el contenido es local: la ventana funciona sin Internet.

La ventana se cierra con la **X**, con **Escape** o con un clic fuera de ella. Mientras está abierta, la
pantalla de origen queda oscurecida y bloqueada: no acepta clics, foco ni lecturas de códigos de barras, y al
cerrar conserva los filtros y los datos que tenía.

**Ya no incluye** «Buscar actualizaciones», la información técnica desplegable ni los enlaces a versiones,
problemas y documentación. Las actualizaciones se consultan e instalan desde **BK-LabStock Manager**
(capítulos 15 y 26). No hay telemetría.

La versión se define en un solo lugar (`APP_VERSION` en `backend/config/settings.py`). El instalador, la
documentación y el frontend la leen de ahí o se verifican contra ella en las pruebas.

## 29.16 Modelo de datos

| Tabla | Rol en 1.7.0 |
|---|---|
| `samples_storagenode` | Infraestructura física (se agregó el tipo *bodega*) |
| `samples_storageequipment` | **Unidad de almacenamiento**: nuevos `usage_mode`, `sections` (M2M), `purpose`, `responsibles` (M2M), `conditions`, `description`, `barcode` |
| `samples_storagecompartment` | **Ubicación o compartimento**: nuevos `usage_mode`, `sections`, `purpose` (por omisión «heredar»), `capacity`, `capacity_unit`, `barcode` |
| `inventory_location` | **Dirección de stock**: enlaza cada saldo con una unidad completa (`storage_unit`) o con un compartimento (`compartment`). `section` pasa a ser opcional |
| `inventory_stockbalance` | `section` opcional: vacío = stock compartido; con valor = reservado a esa sección |
| `inventory_stockmovement` | Nuevos `consumer_section` (quién consumió) y `relocation`; `section` opcional |
| `inventory_stockrelocation` | Traslados físicos (inmutable) |
| `organization_duplicatereview` | Decisiones sobre posibles duplicados |

Las tablas conservan sus nombres para no romper integraciones ni respaldos. El libro de movimientos sigue
siendo inmutable.

**Reglas efectivas** (`backend/apps/organization/rules.py`): un compartimento parte de las reglas de su unidad
y las restringe. La autorización para consumir un producto viene de `Product.sections` (vacío = todas) y,
si el saldo está reservado, de esa reserva.

## 29.17 API

Todas requieren sesión. Permiso de lectura: `organization.view`, salvo indicación.

| Método y ruta | Permiso | Descripción |
|---|---|---|
| `GET/POST/PATCH /api/organization/nodes/` | `organization.infrastructure_manage` para escribir | Infraestructura física |
| `GET/POST/PATCH /api/organization/units/` | `organization.units_manage` para escribir | Unidades. Filtros: `for=reagents\|samples`, `section`, `usable=1`, `usage_mode`, `purpose`, `equipment_type`, `is_active` |
| `GET/POST/PATCH /api/organization/compartments/` | `organization.compartments_manage` para escribir | Compartimentos (`equipment`, `parent`) |
| `GET /api/organization/options/` | sesión | Catálogos y textos de ayuda |
| `GET /api/organization/tree/` | | Árbol completo con ocupación visible para el usuario |
| `GET /api/organization/contents/?unit=` o `?compartment=` | | Contenido autorizado |
| `GET /api/organization/locate/?q=` | | Dónde está un reactivo, lote o muestra, con la ruta completa |
| `GET /api/organization/resolve/?code=` | | Unidad o compartimento por su código de barras |
| `GET /api/organization/stock-location/?unit=` o `?compartment=` | `inventory.view` | Identificador de `/api/locations/` para ingresar o trasladar |
| `POST /api/organization/check/` | | Verificación previa de condiciones (`blocked`, `warnings`) |
| `GET/POST /api/organization/duplicates/` | `organization.units_manage` (integrar: `…restrictions_manage`) | Posibles duplicados; `action: distinct\|consolidate` (`confirm: true`) |
| `GET/POST /api/organization/release-reservations/` | `organization.restrictions_manage` | Existencias reservadas y su liberación |
| `POST /api/organization/labels/` | | PDF de etiquetas (`units`, `compartments`) |
| `GET/POST /api/consumer-sections/` | `consumption.create` | Secciones consumidoras posibles, predeterminada y activa |
| `GET/POST /api/relocations/` | `movements.view` / `inventory.relocate` | Traslados físicos (`lot`, `from_location`, `to_location`, `quantity`, `reason`, `notes`, `idempotency_key`) |
| `GET /api/about/` | sesión | Identidad, versión instalada, créditos, repositorio y datos de compilación (`technical`). Desde la 1.7.1 ya no existe `POST /api/about/check-updates/`: las actualizaciones se gestionan con BK-LabStock Manager |

**Compatibilidad con 1.6.0.** Las rutas anteriores siguen funcionando:

- `/api/locations/`: mismas respuestas, con campos nuevos (`storage_unit`, `compartment`, `physical_path`,
  `usage_mode`, `authorized_sections`). Crear una ubicación registra también su unidad o compartimento. El
  filtro `section` devuelve las ubicaciones que esa sección **puede usar**.
- `/api/samples/equipment/`, `/api/samples/compartments/`, `/api/samples/nodes/`: sin cambios de forma.
- `/api/stock/` agrega `reservation`, `authorized_sections` y `physical`; `location_path` ahora es la ruta
  física completa. `section` puede ser `null` (stock compartido).
- `/api/movements/` agrega `consumer_section`, `consumer_section_name`, `location_path`.
- `/api/consume/` y `/api/scan/` aceptan `consumer_section` (opcional).
- `/api/dashboard/` y `/api/reports/<código>/` aceptan `site`, `building`, `floor`, `unit`, `compartment`,
  `usage_mode` y `brand`.

## 29.18 Pruebas

- Backend: `backend/tests/test_organization.py` (casos 1 a 6 y 8 a 11, traslados, herencia, auditoría,
  duplicados, reservas), `test_organization_migration.py` (actualización desde 1.6.0) y `test_about.py`.
- Frontend: `npm test` en `frontend/` (Vitest): menú, árbol y filtros, permisos de la pantalla, modalidad
  del producto, sección consumidora, filtros del dashboard y «Acerca de».
- Navegador: `e2e/run.sh organization` y `e2e/run.sh samples`.

# 23. Solicitudes y aprobación de compras (versión 1.3.0)

La versión 1.3.0 convierte las solicitudes de compra en un flujo completo: el solicitante crea la
solicitud (borrador o envío inmediato), el sistema identifica al aprobador según reglas configurables, lo
avisa por la campana y por correo, el aprobador aprueba (total o parcialmente), rechaza con un motivo o
pide correcciones, y Compras genera las órdenes de compra con lo autorizado hasta la recepción. Todo queda
en el historial y en la auditoría.

Este documento es a la vez el **tutorial de actualización** (pasos 1 a 15, secciones 23.1 a 23.15) y la
referencia del módulo (23.16 en adelante).

## 23.1 Qué incluye

| Antes (1.2.0) | Ahora (1.3.0) |
|---|---|
| Solicitud con sección, productos y cantidades | Además: centro de costo, prioridad, fecha requerida, justificación, moneda, precio estimado, proveedor sugerido, referencia y fabricante, productos no catalogados (con permiso) y cotizaciones adjuntas |
| 5 estados | 13 estados con colores: Borrador, Pendiente de aprobación, En revisión, Correcciones solicitadas, Aprobada, Aprobada parcialmente, Rechazada, En gestión de compra, Orden de compra emitida, Recepción parcial, Recibida, Finalizada y Cancelada |
| Aprobaba cualquiera con el permiso | **Flujos de aprobación**: reglas por sección, centro de costo, categoría, monto, prioridad o rol del solicitante; aprobadores principales y sustitutos; varios niveles; «basta uno» o «deben aprobar todos» |
| Sin avisos | Notificación interna (campana con contador rojo) y correo, con plantillas editables |
| — | Contador de solicitudes por aprobar junto al menú, independiente de las notificaciones leídas |
| — | Bandejas «Mis solicitudes de compra», «Solicitudes por aprobar» y «Solicitudes aprobadas» |
| — | Aprobación parcial por producto o cantidad, con motivo visible para el solicitante |
| — | Recordatorios y escalamiento automáticos |
| — | Estadísticas de compras con exportación a Excel, CSV y PDF |

Los números SC existentes se conservan; las solicitudes nuevas se numeran **SC-AAAA-NNNN** (p. ej.
SC-2026-0001), con correlativo por año.

## 23.2 Paso 1: respaldo previo

El script de actualización hace un respaldo verificado automáticamente, pero conviene tener uno propio
antes de empezar:

```bash
./scripts/backup.sh                                                # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1      # Windows
```

**Resultado esperado:** un archivo `backups/labstock-AAAAMMDD-HHMMSS-N.dump` con su `.sha256`.

## 23.3 Paso 2: descargar la versión nueva

Si la versión 1.3.0 ya está publicada en la rama principal, use la actualización habitual (paso 3).
Para instalarla **antes** de publicarla (p. ej. en un equipo de pruebas) desde su rama:

```bash
git fetch origin
git checkout feature/solicitudes-aprobacion
git pull --ff-only
```

Los comandos son iguales en Windows (PowerShell) y Linux.

> La 1.3.0 se apoya en la 1.2.0 (marcas y proveedores). Si su instalación aún está en la 1.1.0, la
> actualización aplica ambas; revise antes el documento 22.

## 23.4 Paso 3: actualizar

Si hizo el paso 2 a mano, use el modo `--local` (no vuelve a descargar):

```bash
./scripts/update.sh --local                                          # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Local    # Windows
```

Si la versión ya está en la rama principal, basta con `./scripts/update.sh` (Linux) o
`powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1` (Windows).

Sin los scripts, los comandos equivalentes son:

```bash
docker compose build --pull
docker compose up -d
```

El script pide escribir **ACTUALIZAR**, respalda, reconstruye las imágenes y reinicia. **No se borra
ningún dato ni se reinicializa la base de datos.**

## 23.5 Paso 4: migraciones

Las migraciones se aplican solas al iniciar el backend. Para aplicarlas o comprobarlas a mano:

```bash
docker compose exec backend python manage.py migrate
docker compose exec backend python manage.py migrate --check
```

Se aplican cinco migraciones, cada una completa o nada:

1. **Permisos** (`accounts 0013`): agrega los 16 permisos nuevos a los roles y usuarios que ya tenían el
   permiso equivalente (p. ej. quien podía aprobar ahora también puede rechazar y pedir correcciones).
2. **Plantillas y cola de correo** (`core 0013`): crea las 12 plantillas de notificación y la cola de envíos.
3. **Motivos de rechazo** (`core 0014`): crea la lista configurable con 8 motivos iniciales.
4. **Estructura** (`purchasing 0004`): campos nuevos de la solicitud, reglas de aprobación, historial,
   versiones y vínculos solicitud–orden.
5. **Traspaso** (`purchasing 0005`): asigna aprobador a las solicitudes pendientes, registra su historial
   como «Registrada antes de la versión 1.3.0» y vincula las solicitudes ya ordenadas con su orden de compra
   (y su recepción, si existe).

## 23.6 Paso 5: verificar

```bash
./scripts/healthcheck.sh                                           # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\healthcheck.ps1  # Windows
```

**Resultado esperado:** `Actualización completada. Versión instalada: 1.3.0` y «Diagnóstico: sin
problemas.» Entre a la aplicación: en el menú **Abastecimiento** aparecen «Mis solicitudes de compra»,
«Solicitudes por aprobar» y «Solicitudes aprobadas» según sus permisos, y en **Administración**
«Flujos de aprobación de compras» y «Plantillas de notificación».

Verifique también que el servicio `worker` esté en ejecución (envía la cola de correo cada minuto y los
recordatorios cada 15 minutos):

```bash
docker compose ps worker
```

## 23.7 Paso 6: configurar el correo

En **Configuración → Correo** (documento 10) se usa la misma cuenta SMTP del sistema. La 1.3.0 agrega:

- **Dirección pública del sistema**: base de los enlaces de los correos (p. ej.
  `https://labstock.institucion.cl`). Sin ella los correos no llevan enlace.
- **Destinatarios adicionales de compras**: reciben copia de todas las notificaciones de solicitudes.
- **Enviar por correo las notificaciones de solicitudes de compra**: desactívelo para dejar solo las
  internas (campana).

Pulse **Enviar correo de prueba**. Los enlaces de los correos abren la solicitud **solo después de iniciar
sesión** y con permiso para verla; ningún enlace aprueba o rechaza por sí solo. Si el servidor de correo
falla, la solicitud y la decisión se guardan igual: el correo queda en la cola y se reintenta (1, 5, 15, 60
y 240 minutos). Las credenciales se guardan cifradas y no se muestran en la pantalla ni en los registros.

## 23.8 Paso 7: configurar los responsables por sección

Hay dos formas, combinables:

1. **Sin reglas** (lo más simple): en **Catálogo → Secciones**, indique los **Responsables** de cada
   sección. Ellos aprueban las solicitudes de su sección (un nivel, basta uno).
2. **Con reglas**: en **Administración → Flujos de aprobación de compras**, pulse **Nueva regla** e indique
   cuándo se aplica (secciones, centros de costo, categorías, prioridades, rango de importe, rol del
   solicitante; vacío = cualquiera) y quién aprueba (usuarios o roles, sustitutos, a quién escalar,
   modo «basta uno» o «deben aprobar todos»). Para cada **nivel** se usa la primera regla activa, en orden,
   que coincida. Una regla de nivel 2 agrega una segunda aprobación (p. ej. montos sobre $1.000.000 →
   Dirección).

Opciones generales de la misma pantalla: aprobación parcial, autoaprobación (desactivada por defecto),
qué hacer si ninguna regla coincide, cuántas horas marcan una solicitud como atrasada, los indicadores del
panel del aprobador y los recordatorios. Los **motivos de rechazo** se editan en **Catálogo → Categorías y listas**.

Un aprobador debe tener el permiso «Aprobar solicitudes» y acceso a la sección. Si no hay ninguno válido,
la solicitud **queda en borrador**, el solicitante ve el aviso y se notifica a quienes configuran los
flujos.

## 23.9 Paso 8: asignar permisos

En **Administración → Usuarios y permisos** (documento 6), grupo «Solicitudes de compra». Los permisos no
dependen del nombre del rol: puede crear roles propios con cualquier combinación.

| Permiso | Para |
|---|---|
| Crear solicitudes de compra | Solicitantes |
| Solicitar productos que no están en el catálogo | Solicitantes autorizados |
| Editar solicitudes propias / de otros usuarios | Solicitantes / supervisores |
| Eliminar borradores · Enviar para aprobación · Cancelar | Solicitantes |
| Ver solicitudes propias / de sus secciones / todas | Según alcance |
| Aprobar · Rechazar · Solicitar correcciones | Aprobadores |
| Gestionar solicitudes aprobadas | Compras |
| Registrar órdenes de compra (marcar enviada/confirmada) | Compras |
| Configurar flujos de aprobación y reasignar | Administradores |
| Configurar plantillas y reglas de notificación | Administradores |
| Consultar historial y auditoría | Jefaturas, auditoría |

## 23.10 Paso 9: personalizar las plantillas de correo

**Administración → Plantillas de notificación**. Para cada uno de los 12 eventos (solicitud enviada,
aprobada, rechazada, correcciones solicitadas, corregida, reasignada, orden emitida, recepción completa,
fuera de plazo, escalada, cancelada y sin aprobador) puede:

- activarlo o desactivarlo, y elegir canal: notificación interna, correo o ambos;
- elegir destinatarios por función (aprobador, solicitante, Compras, responsables de la sección…), usuarios
  y roles adicionales, CC y CCO;
- editar asunto y contenido con variables (`{{numero}}`, `{{solicitante}}`, `{{seccion}}`, `{{enlace}}`…;
  clic para insertarlas) e incluir la tabla de productos;
- ver una **vista previa** con una solicitud real o datos de ejemplo, y **enviar una prueba**;
- **restablecer el original**.

En la pestaña **Logo y firma** se configuran la imagen de cabecera y la firma; en **Cola de correo** se ve
cada envío (en cola, enviado, fallido con su error) y se puede reintentar.

## 23.11 Crear una solicitud de compra

**Abastecimiento → Mis solicitudes de compra → Nueva solicitud**.

1. Elija la sección (centro de costo, prioridad, fecha requerida y moneda son opcionales) y escriba la
   **justificación** (obligatoria para enviar).
2. Agregue productos del catálogo: al elegir uno se muestran su stock actual, stock mínimo, marca,
   referencia y precio de referencia. **Sugerir por stock mínimo** propone los productos bajo el mínimo.
   Con permiso, **Producto no registrado** permite pedir algo fuera del catálogo.
3. Pulse **Guardar borrador** o **Enviar para aprobación**. Adjunte cotizaciones desde el detalle.

La solicitud abre su página de detalle: estado, productos con stock, aprobadores, historial de estados y
versiones. Mientras está en borrador o con correcciones solicitadas puede editarse; un borrador puede
eliminarse.

## 23.12 Aprobar, rechazar o solicitar correcciones

El aprobador ve el contador rojo junto a **Solicitudes por aprobar**, recibe la notificación en la campana
y el correo. En la bandeja puede filtrar por sección, solicitante, prioridad, proveedor, fechas y monto; el
**tiempo de espera** se marca en rojo al superar el plazo configurado.

- **Aprobar**: desde la bandeja (con confirmación) o desde el detalle.
- **Aprobar parcialmente**: indique la cantidad autorizada de cada producto (0 = no se aprueba) y el motivo
  de cada reducción; el solicitante ve la diferencia.
- **Rechazar**: elija un motivo de la lista (algunos exigen observaciones). La solicitud no puede
  modificarse; el solicitante puede **crear una nueva a partir de ella**.
- **Solicitar correcciones**: la solicitud vuelve al solicitante, que la corrige y reenvía; se guarda la
  versión anterior.

Si dos aprobadores actúan a la vez, solo la primera decisión vale; la segunda recibe un aviso. Por defecto
nadie aprueba su propia solicitud. Todas las acciones son POST con sesión iniciada: no existen enlaces
que aprueben o rechacen.

## 23.13 Gestionar una solicitud aprobada

**Abastecimiento → Solicitudes aprobadas** (Compras). Pestañas: por gestionar, en gestión, ordenadas,
recepción parcial, recibidas y finalizadas.

1. **Tomar en gestión** (opcional) indica que Compras está trabajando en ella.
2. **Generar orden de compra**: elija productos autorizados pendientes de una o varias solicitudes
   (puede consolidar secciones), la cantidad y el precio, y el proveedor. Solo se ofrece lo autorizado que
   aún no está en otra orden: **una misma cantidad aprobada no puede comprarse dos veces**. Los productos no
   catalogados se **asocian** primero a un producto del catálogo.
3. La orden sigue su ciclo habitual en **Órdenes de compra** (aprobación, envío, confirmación). Al
   marcarla enviada, la solicitud pasa a «Orden de compra emitida» y se avisa al solicitante.
4. La **recepción** contra la orden (documento 21) actualiza la solicitud a «Recepción parcial» o
   «Recibida».
5. **Finalizar** cierra la solicitud (si la recepción está incompleta se exige el motivo).

## 23.14 Revisar las notificaciones

La campana muestra un número rojo con las notificaciones sin leer y, al pulsarla, las últimas con enlace a
cada solicitud. Puede marcarlas como leídas una por una o todas. Se actualiza sola cada 30 segundos. El
contador de **Solicitudes por aprobar** es distinto: solo baja cuando la solicitud se decide.

Quien tenga el permiso de aprobar ve además, al inicio del Dashboard, el **panel del aprobador**:
pendientes, urgentes, atrasadas, monto pendiente por moneda y decisiones del mes.

## 23.15 Revertir la actualización

Si algo falla, vuelva a la versión anterior y, si hace falta, restaure el respaldo del paso 1:

```bash
./scripts/update.sh --rollback                                   # Linux
sudo ./scripts/restore.sh backups/labstock-AAAAMMDD-HHMMSS-N.dump
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Rollback   # Windows
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 backups\labstock-AAAAMMDD-HHMMSS-N.dump
```

| Síntoma | Causa probable |
|---|---|
| La solicitud queda en borrador con «No hay un aprobador válido» | Ninguna regla coincide y la sección no tiene responsables, o el aprobador no tiene permiso o acceso a la sección (23.8) |
| No llegan correos | SMTP desactivado o con error (Configuración → Correo), notificaciones por correo desactivadas, plantilla sin canal de correo, o el `worker` detenido. Revise **Cola de correo** |
| Los correos no traen enlace | Falta la dirección pública del sistema (23.7) |
| No se envían recordatorios | Recordatorios desactivados o `worker` detenido |

## 23.16 Recordatorios y escalamiento

Configurables en **Flujos de aprobación de compras → Opciones generales**. Por defecto: recordatorio al
aprobador a las 24 y 48 horas y escalamiento a las 72 horas. El escalamiento avisa a los usuarios «Escalar
a» de la regla (o a los sustitutos, o a los responsables de la sección) y les permite decidir. Puede contar
solo horario hábil (días y horas configurables) y limitar los recordatorios por día. Cada recordatorio queda
en el historial de la solicitud.

## 23.17 Estadísticas de compras

**Abastecimiento → Estadísticas de compras** (permiso «Consultar historial y auditoría»). Filtros: fechas, sección,
solicitante, proveedor y categoría. Muestra total, aprobadas, rechazadas, pendientes y atrasadas, tasa de
aprobación, tiempo medio de aprobación y hasta la orden, montos por moneda, solicitudes por sección y
usuario, productos más solicitados, motivos de rechazo y diferencias entre solicitado, aprobado y recibido.

Los montos **no se suman entre monedas**: se muestran por moneda y solo se agrega el total en la moneda
principal cuando hay tipos de cambio configurados para todas (Configuración → Tipos de cambio).
Exportación del resumen y del detalle en Excel, CSV y PDF (también disponibles en **Informes**).

## 23.18 Estados y transiciones

| Estado | Color | Siguiente |
|---|---|---|
| Borrador | gris | Pendiente de aprobación, Cancelada |
| Pendiente de aprobación | ámbar | En revisión, Aprobada, Aprobada parcialmente, Rechazada, Correcciones solicitadas, Cancelada |
| En revisión | azul | (igual que Pendiente) |
| Correcciones solicitadas | naranjo | Pendiente de aprobación (al reenviar), Cancelada |
| Aprobada / Aprobada parcialmente | verde / lima | En gestión de compra, Orden de compra emitida, Cancelada |
| Rechazada | rojo | — (se puede crear una nueva a partir de ella) |
| En gestión de compra | índigo | Orden de compra emitida, Cancelada |
| Orden de compra emitida | violeta | Recepción parcial, Recibida |
| Recepción parcial | cian | Recibida, Finalizada |
| Recibida | verde azulado | Finalizada |
| Finalizada / Cancelada | esmeralda / gris | — |

## 23.19 Auditoría

Cada creación, edición, envío, decisión, reasignación, escalamiento, cancelación, vínculo con órdenes,
notificación y error de correo queda en la auditoría (**Administración → Auditoría**) y, para la
solicitud, en el botón **Auditoría** de su detalle. Los cambios de reglas, plantillas y opciones también se
registran con el valor anterior y el nuevo.

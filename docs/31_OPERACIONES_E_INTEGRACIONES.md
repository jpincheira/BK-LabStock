# 31. Operaciones e integraciones en evaluación

## Uso y despliegue

Trabaje en una instalación de ensayo con muestras ficticias. Las migraciones de organización
añaden fichas, eventos, lecturas, costos, corridas y la bandeja del LIS. No reinterpretan consumos anteriores.
Antes de actualizar una instalación, pruebe el respaldo y la restauración en una copia. Compruebe sección,
permisos, etiquetas y todos los recorridos con los dispositivos del laboratorio. Para volver a una versión
anterior use el respaldo previo junto con su versión de la aplicación.

| Función | Ubicación | Prueba de aceptación |
|---|---|---|
| Disponibilidad | Dashboard | Con 3 unidades en cuarentena y 1 aprobada se ven 4 físicas y 1 utilizable. Un borrador no cubre una compra. |
| Reacción ante cuarentena | Reactivos abiertos | Abra en una sección diferente de la predeterminada y compruebe el movimiento. Pase el lote a cuarentena y verifique el bloqueo de usos. |
| Varios racks | Almacenar muestras | Seleccione 1–10 y 40–49, confirme 12 y continúe con las 8 restantes. Cada rack se verifica por separado. |
| Retiro guiado | Buscar muestras → Búsqueda múltiple | Escanee el tubo solicitado. Se reserva su posición. Un código ajeno o que cambió de posición debe rechazarse. |
| Cotejo | Racks → Cotejo físico | Con la sesión cerrada, revise todas las posiciones. Verifique las diferencias y consulte el registro de auditoría. No se hacen correcciones automáticas. |
| Atajos | Centro de operaciones | Pruebe Ctrl + K, marque dos estrellas y cambie de usuario para verificar los permisos y los favoritos. |
| Prestaciones | Análisis → Costos por examen | Con precio de referencia $1.000 por 100 determinaciones, 12 utilizadas y 10 informadas, compruebe $12 por examen. |
| Corridas | Almacenamiento de muestras → Trazabilidad de corridas | Vincule equipo, muestras y códigos internos de lotes. Verifique el estado actual tras retirar un lote. Compruebe que el saldo permanece igual. |

El menú ya no incluye Gestión técnica. Las lecturas, los equipos, las etiquetas y los avisos históricos
se conservan. Los enlaces existentes siguen sujetos a los permisos de organización.

### Editar una ficha de costos

En **Análisis → Costos por examen**, seleccione **Ver ficha** para consultar el detalle o **Editar ficha**
para cambiar la prestación, la sección, los exámenes informados, el precio de venta y los insumos.
Indique las cantidades del grupo completo en unidades de stock o determinaciones. El servidor muestra
el subtotal por línea, el total, el costo por examen y el margen si hay precio de venta.

Los insumos existentes conservan sus precios y, al mantener la modalidad, su unidad y rendimiento.
Los nuevos toman datos del catálogo en CLP. **Actualizar precios desde catálogo** permite revisar
precios y rendimientos vigentes. **Cancelar** descarta la edición completa. **Guardar cambios** actualiza
la misma ficha sin generar movimientos de inventario. Las corridas previas conservan el nombre y el costo
unitario de referencia. La migración guarda los valores disponibles al actualizar la instalación.

Ejecute `python manage.py migrate` antes de habilitar la edición. La consulta requiere
`products.view_prices`. Crear y editar requieren además `costs.create` y `costs.edit`, respectivamente.
La migración asigna ambos permisos a los roles del sistema superadministrador, administrador de inventario
y supervisor que ya podían ver precios. Revise los roles personalizados. En Auditoría filtre por
**Ficha de costos modificada** e identificador de ficha para consultar usuario, fecha, hora y valores anteriores
y nuevos. Se requiere acceso a las secciones de origen y destino.

La API admite `PATCH /api/cost-sheets/{id}/` con campos parciales. Si se envía `inputs`, sustituye
la lista completa con filas de `product`, `quantity` y `per_kit`. Use `refresh_prices: true` para solicitar
valores vigentes. El mismo cuerpo en `POST /api/cost-sheets/{id}/preview/` permite calcular sin guardar.

### Corridas

La corrida documenta cantidades retrospectivas en
unidades de inventario y exige los permisos de consulta de muestras, inventario y organización, además de
registro de muestras para crear. La cuenta que registra puede diferir de quien ejecutó el trabajo.
El costo real declarado depende de cantidades y precios registrados. No incluye gastos indirectos.
Verifique el acceso de cada rol y su sección antes de abrir la aplicación a usuarios.

## Piloto de archivos con el LIS Java

El perfil es una **propuesta local de pruebas** basada en HL7 v2.5.1. El equipo del LIS debe acordar los
mensajes, el uso de códigos y alícuotas, las confirmaciones, las rutas, la frecuencia y la retención antes de
intercambiar datos reales. No se procesa producción. Solo se acepta el indicador de prueba T.
Se propone un archivo por mensaje en UTF-8 con segmentos separados por retorno de carro. Solo se identifica
el tubo por código de barras exacto, sin nombres, documentos de identidad ni resultados.

La función se ejecuta a pedido y no requiere conectar la instalación al LIS. En una carpeta **exclusiva
para ensayos**, monte el recurso compartido en el host de Docker. El usuario del contenedor debe poder
leer, crear y renombrar archivos en esa carpeta. Use una cuenta activa de BK-LabStock limitada a las
secciones de prueba con permisos de búsqueda y exportación de muestras. En el siguiente ejemplo de
PowerShell los nombres de la carpeta y de la cuenta son ilustrativos.

~~~powershell
docker compose run --rm --no-deps -v "C:\BKLab\LIS-Pruebas:/intercambio" backend python manage.py lis_exchange --folder /intercambio --user lis_pruebas
~~~

La primera ejecución prepara las subcarpetas. Use un solo proceso por carpeta y nombres de archivo únicos.
El emisor escribe un archivo temporal y lo renombra con extensión .hl7 después de cerrarlo.
El comando hace una pasada y termina. Ejecute otra pasada al agregar mensajes de prueba.

| Subcarpeta | Contenido |
|---|---|
| entrada | Consultas y solicitudes del LIS |
| salida | Respuestas y avisos para el LIS |
| procesados | Copias exactas de los mensajes aceptados |
| rechazados | Mensajes no admitidos y explicación sin datos clínicos |

Los archivos mayores a 16 KiB se dejan en entrada para revisión. Los identificadores de control MSH-10
son únicos. Al repetir el mismo mensaje con el mismo usuario se reutiliza la respuesta inicial. Si se
cambia el contenido, use un identificador nuevo. No se eliminan archivos de salida ni de archivo histórico.
El piloto no verifica la lectura por el LIS ni sus acuses de vuelta.

Ejemplo ficticio de consulta de ubicación, con el tubo 001234 ya almacenado.

~~~text
MSH|^~\&|LIS||BKLABSTOCK||20261217121500||ZRQ^Z01^ZRQ_Z01|P-101|T|2.5.1
ZRQ|UBICACION|001234
~~~

Ejemplo ficticio de solicitud de recuperación.

~~~text
MSH|^~\&|LIS||BKLABSTOCK||20261217121600||ZRQ^Z01^ZRQ_Z01|P-102|T|2.5.1
ZRQ|RECUPERAR|001234
~~~

La respuesta lleva MSH, MSA con AA y el identificador original, y un segmento ZLO.
El orden de los campos ZLO es operación, código del tubo, código externo, estado, código del rack,
posición y ruta física. Las solicitudes RECUPERAR se ven en **Buscar muestras → Búsqueda múltiple**.
Agregue la muestra a la lista, genere la lista y confirme el tubo mediante retiro guiado. Marcar
revisada una solicitud solo la retira de la bandeja de pendientes. Ningún archivo mueve muestras.

Para emitir un aviso independiente de ubicación agregue el parámetro indicado a continuación.
El aviso usa ZLO^Z03^ZLO_Z03 con MSH y ZLO. El archivo se genera una vez por invocación.

~~~powershell
docker compose run --rm --no-deps -v "C:\BKLab\LIS-Pruebas:/intercambio" backend python manage.py lis_exchange --folder /intercambio --user lis_pruebas --send-location 001234
~~~

## Revisión de campos para Softland

No hay conexión, importación ni escritura en Softland. La versión y el módulo de destino son desconocidos.
El archivo es una propuesta interna para revisar códigos de producto, lote, unidad, centro de costo, bodega,
moneda, precio, cantidades con signo e identificación de reversiones. Use un archivo nuevo en cada exportación.

~~~powershell
docker compose run --rm --no-deps -v "C:\BKLab\Revision:/revision" backend python manage.py softland_review --user revision_pruebas --start 2026-12-01 --end 2026-12-17 --output /revision/movimientos.csv
~~~

El archivo usa UTF-8 con BOM y separador de punto y coma. Importe códigos como texto para conservar ceros
iniciales. Se aplican los permisos de movimientos, precios, informes y sección de la cuenta indicada.
Debe acordarse el mapeo de cada tipo de movimiento y la conciliación de correcciones con el proveedor.

# 18. Validación funcional antes de la puesta en producción

LabStock **no debe usarse con datos reales** hasta completar y aprobar todas las pruebas marcadas como
**críticas**. La validación confirma que esta instalación concreta (servidor, red, lectores, impresoras,
usuarios) funciona; no reemplaza la validación que exija su sistema de gestión de calidad (ISO 15189:2022).

## Cómo ejecutarla

1. Use la instalación definitiva, con la configuración real de red y HTTPS, **antes** de cargar el inventario real.
2. Cree usuarios de prueba (uno por rol) y una sección y productos de prueba, o cargue los datos de
   demostración en una copia y valide primero ahí.
3. Descargue la lista de verificación **[protocolo_validacion.xlsx](validacion/protocolo_validacion.xlsx)**
   (también desde el centro de ayuda de la aplicación) y complete por cada prueba: resultado obtenido,
   estado (Aprobado/Rechazado/No aplica), observaciones, fecha, responsable y supervisor.
4. Si una prueba crítica es rechazada: corrija, repita la prueba y registre ambos intentos.
5. Al terminar, el supervisor firma la hoja de resumen. Archive el protocolo con la documentación de calidad.
6. Elimine o desactive los datos y usuarios de prueba antes de cargar el inventario real (los movimientos
   de prueba se revierten; los usuarios se desactivan).

## Pruebas

<!-- PRUEBAS:INICIO (generado desde validacion/pruebas.json; no editar a mano) -->
81 pruebas, 58 críticas.

| ID | Área | Crítica | Descripción | Procedimiento | Resultado esperado |
|---|---|---|---|---|---|
| VAL-A01 | Acceso | **Sí** | Acceso desde múltiples computadores | Desde al menos tres computadores de la red, abra la dirección oficial (https://inventario.bklab.test) e ingrese con usuarios distintos. | La página carga con candado (sin advertencias de certificado) en todos; cada usuario ve su nombre. |
| VAL-A02 | Acceso | **Sí** | Autenticación: credenciales incorrectas y bloqueo | Ingrese 5 veces con contraseña errónea para un usuario de prueba; luego intente con la correcta. | Mensaje «Usuario o contraseña incorrectos» y después bloqueo temporal; los intentos aparecen en Auditoría. |
| VAL-A03 | Acceso | **Sí** | Verificación en dos pasos | Active la verificación en dos pasos en un usuario de prueba, cierre sesión e ingrese; pruebe un código erróneo, uno correcto y un código de recuperación. | Se pide el código tras la contraseña; el erróneo se rechaza; el correcto y el de recuperación permiten entrar; el de recuperación no sirve dos veces. |
| VAL-A04 | Acceso | No | Cierre por inactividad | Ingrese y deje la sesión sin uso más de SESSION_IDLE_MINUTES; luego intente navegar. | Se pide ingresar nuevamente. |
| VAL-U01 | Usuarios y permisos | **Sí** | Permisos por rol | Con un usuario Operador intente abrir Usuarios, Configuración y Auditoría (menú y dirección directa). | No aparecen en el menú y la dirección directa no muestra datos (sin permisos). |
| VAL-U02 | Usuarios y permisos | **Sí** | Restricción por sección | Con un operador asignado solo a Hematología revise Inventario y Movimientos e intente consumir un lote de Microbiología. | Solo ve Hematología; el consumo de otra sección es rechazado. |
| VAL-U03 | Usuarios y permisos | No | Ocultamiento de precios | Con un rol sin «Ver precios y costos» abra Inventario, un producto y el informe valorizado. | No se muestran precios ni valores. |
| VAL-U04 | Usuarios y permisos | No | Desactivación de usuarios | Desactive un usuario de prueba e intente ingresar con él. | No puede ingresar; su historial sigue visible en Movimientos y Auditoría. |
| VAL-P01 | Catálogo | **Sí** | Creación de productos | Cree un producto con identificador, unidad, stock mínimo, GTIN, estabilidad tras apertura y cuarentena. | Se guarda y aparece en el catálogo con los datos ingresados; queda en Auditoría. |
| VAL-I01 | Ingresos | **Sí** | Registro de ingresos con varios lotes | Registre un ingreso con dos lotes (uno con vencimiento próximo) del producto de VAL-P01. | Ambos lotes aparecen con su cantidad; los movimientos muestran stock anterior y posterior; el lote del producto con cuarentena queda bloqueado. |
| VAL-I02 | Ingresos | No | Ingreso todo o nada | Intente guardar un ingreso con una línea válida y otra con cantidad 0. | Se rechaza completo; no se crea ningún lote. |
| VAL-I03 | Ingresos | **Sí** | Recepción por escaneo: conteo y agrupación | En Ingresos → Registrar ingreso, lea 3 veces el mismo envase GS1 y 1 vez un envase del mismo producto con otro lote. | Escaneos 4, Unidades 4, dos filas (3 y 1); Enter nunca confirma el ingreso; el stock no cambia hasta confirmar. |
| VAL-I04 | Ingresos | **Sí** | Recepción por escaneo: código ambiguo | Lea un GS1 sin separadores con lote variable (p. ej. 010880613210152110H731B17270726). | La fila queda «Pendiente de revisión» con «Elegir lectura»; no se puede confirmar hasta elegir la interpretación. |
| VAL-I05 | Ingresos | No | Recepción por escaneo: producto no reconocido | Lea un GTIN válido que no esté en el catálogo y asócielo a un producto existente. | El diálogo muestra lo extraído; tras asociar, la siguiente lectura lo reconoce y la asociación aparece en Auditoría. |
| VAL-I06 | Ingresos | **Sí** | Recepción por escaneo: borrador y confirmación única | Lea 2 envases, recargue la página, continúe desde Recepciones pendientes y confirme con doble clic. | El borrador se recupera completo; se crea un solo ingreso; el comprobante PDF y el código original se ven desde Movimientos. |
| VAL-I07 | Ingresos | No | Formato propietario de fabricante | En Formatos de códigos cree una regla por posiciones para 116470?2500013959 (lote 1–6, referencia 8–17), pruébela en el simulador y lea el código en recepción. | El simulador muestra lote 116470 y referencia 2500013959; la recepción usa la regla y registra su versión. |
| VAL-E01 | Egresos | **Sí** | Registro de egresos (consumo) | Consuma 1 unidad de un lote liberado desde Consumos. | El stock baja en 1; el movimiento registra usuario, motivo y stock anterior/posterior. |
| VAL-E02 | Egresos | **Sí** | Prevención de stock negativo | Intente consumir más unidades de las disponibles en un lote. | Se rechaza con mensaje de stock insuficiente; el stock no cambia. |
| VAL-E03 | Egresos | **Sí** | Consumo simultáneo | Con un lote de 1 unidad, desde dos computadores lean su código al mismo tiempo (o pulse consumir casi a la vez). | Solo un consumo se registra; el otro recibe stock insuficiente; el stock queda en 0, nunca negativo. |
| VAL-E04 | Egresos | **Sí** | Corrección por reversión | Revierta el movimiento de VAL-E01 con justificación. | Se crea un movimiento compensatorio; el original sigue visible; no puede revertirse dos veces. |
| VAL-B01 | Códigos de barras | **Sí** | Lectura con lector USB | Lea la etiqueta interna de un lote y el código GS1 del fabricante de otro producto en Consumos. | Ambos se reconocen, con confirmación visual y sonora. |
| VAL-B02 | Códigos de barras | No | Escaneo duplicado | Lea el mismo código dos veces en menos de 3 segundos. | Se pide confirmar el duplicado antes de descontar. |
| VAL-F01 | FEFO | **Sí** | Alertas FEFO | Con dos lotes del mismo producto, consuma el de vencimiento más lejano. | Advertencia de que existe un lote que debe usarse antes; solo con permiso y justificación se puede continuar. |
| VAL-F02 | FEFO | **Sí** | Bloqueo de reactivos vencidos | Intente consumir un lote vencido (o un envase abierto con vencimiento efectivo pasado). | Consumo bloqueado; solo puede darse de baja con el permiso correspondiente. |
| VAL-T01 | Transferencias | **Sí** | Transferencia entre secciones | Solicite, apruebe, despache y reciba 2 unidades entre dos secciones; revise el stock en cada paso. | En tránsito el stock no está en origen ni en destino; al recibir aparece en destino; total sin duplicación. |
| VAL-L01 | Liberación de lotes | **Sí** | Liberación de un lote en cuarentena | Intente consumir el lote en cuarentena de VAL-I01; luego libérelo (supervisor) y consuma. | Primero bloqueado; tras liberar se consume; el cambio de estado queda en Auditoría. |
| VAL-L02 | Liberación de lotes | No | Rechazo y retiro | Rechace un lote y retire otro; intente consumirlos. | Ambos bloqueados para consumo. |
| VAL-R01 | Trazabilidad | **Sí** | Trazabilidad de un lote | Abra un lote usado en las pruebas y su informe de trazabilidad. | Muestra ingreso, consumos, transferencias, aperturas, cambios de estado y reversiones con usuario y fecha. |
| VAL-R02 | Auditoría | **Sí** | Auditoría inmutable | Revise que las acciones de esta validación estén en Auditoría. (Opcional, personal técnico) intente modificar un registro de auditoría por SQL. | Todas las acciones registradas con valores anterior y nuevo; la modificación por SQL es rechazada. |
| VAL-N01 | Notificaciones | No | Notificaciones | Tras crear un lote por vencer y dejar un producto bajo el mínimo, espere la tarea horaria (o ejecútela) y revise la campana. | Aparecen las alertas correspondientes, sin repeticiones, solo para usuarios de la sección. |
| VAL-N02 | Informes | **Sí** | Informes | Exporte Inventario actual y Vencimientos a PDF, Excel y CSV. | Los tres formatos abren; los totales coinciden con la pantalla; el PDF tiene encabezado institucional, filtros, usuario y fecha. |
| VAL-C01 | Personalización | No | Campos personalizados | No disponible en esta versión (motor de personalización pendiente). | No aplica: registrar «No aplica» hasta que la función exista. |
| VAL-C02 | Personalización | No | Formularios personalizados | No disponible en esta versión (motor de personalización pendiente). | No aplica: registrar «No aplica» hasta que la función exista. |
| VAL-S01 | Respaldos | **Sí** | Respaldo manual y automático | Ejecute un respaldo manual; al día siguiente verifique el respaldo automático en Configuración → Respaldos y su integridad. | Ambos con estado OK y verificación SHA-256 correcta. |
| VAL-S02 | Respaldos | **Sí** | Restauración | Anote el stock de un producto; respalde; consuma 1 unidad; restaure el respaldo. | Tras restaurar, el stock vuelve al valor anotado; se creó además un respaldo de seguridad previo. |
| VAL-S03 | Respaldos | **Sí** | Copia fuera del servidor | Verifique que la copia externa (disco o red) contiene el respaldo más reciente y que su huella es correcta. | Archivo presente y sha256 «OK». |
| VAL-M01 | Marcas y proveedores | **Sí** | Crear una marca | Abastecimiento → Marcas → Nueva marca: nombre «Roche Diagnostics», país «Suiza». Guardar. | La marca aparece en la lista, activa, con 0 proveedores y 0 reactivos. |
| VAL-M02 | Marcas y proveedores | **Sí** | Marcas duplicadas | Cree otra marca «  ROCHE diagnostics » (mayúsculas, espacios) y luego «Róche Diagnostics». | Ambas se rechazan con «Ya existe la marca…»; queda una sola marca. |
| VAL-M03 | Marcas y proveedores | **Sí** | Proveedor con varias marcas | Abastecimiento → Proveedores → Editar un proveedor → Marcas comercializadas: agregue dos marcas. Guardar. | La columna «Marcas comercializadas» muestra ambas; el filtro por marca lo encuentra. |
| VAL-M04 | Marcas y proveedores | **Sí** | Marca con varios proveedores | Abastecimiento → Marcas → Ficha de una marca → agregue dos proveedores (o asócielos desde cada proveedor). | La ficha de la marca lista los dos proveedores; la relación es la misma vista desde cada proveedor. |
| VAL-M05 | Marcas y proveedores | **Sí** | Reactivo con marca y varios proveedores | Catálogo → Nuevo producto → Información comercial: elija la marca y luego dos proveedores que la comercializan. | Solo se ofrecen los proveedores de esa marca; el reactivo se guarda con ambos. |
| VAL-M06 | Marcas y proveedores | **Sí** | Proveedor preferente | En el mismo reactivo elija el proveedor preferente; luego cámbielo por el otro. | Siempre hay un solo preferente; bajo el campo se ve «Tiempo de reposición: N días» o «No configurado». |
| VAL-M07 | Marcas y proveedores | No | Cambios de nombre reflejados | Cambie el nombre de la marca y el nombre comercial del proveedor. Abra el reactivo. | El reactivo muestra los nombres nuevos sin editarlo (no hay texto copiado). |
| VAL-M08 | Marcas y proveedores | **Sí** | Temperatura de almacenamiento | Catálogo → Categorías y listas → Temperaturas de almacenamiento: revise las 8 opciones. Asigne «2 a 8 °C» a un reactivo. | El reactivo muestra la temperatura elegida; al recibirlo en una ubicación a -20 °C aparece la advertencia de temperatura incompatible. |
| VAL-M09 | Marcas y proveedores | **Sí** | Campos eliminados | Abra Nuevo producto y la exportación del catálogo. | No existen Fabricante, Criticidad, Temperatura mínima/máxima, Punto de reposición ni Tiempo de reposición; sí «Requiere evaluación y liberación de lote». |
| VAL-M10 | Marcas y proveedores | No | Equipos y metodologías | Asigne dos equipos y una metodología a un reactivo. Filtre el catálogo por cada uno. | El reactivo aparece en cada filtro; el buscador lo encuentra por marca y por proveedor. |
| VAL-M11 | Marcas y proveedores | **Sí** | Alertas y reposición | Deje un reactivo bajo su stock mínimo (con y sin proveedor preferente con tiempo de entrega). Revise Estadísticas → Predicción y Solicitudes → Sugerir por stock mínimo. | Figura como «Requiere reposición»; con proveedor muestra su plazo y fecha de pedido; sin plazo indica «No configurado» y no inventa fecha. |
| VAL-M12 | Marcas y proveedores | **Sí** | Ingresos y consumos | Registre un ingreso con motivo «Donación» y un consumo indicando un equipo o una metodología. | El ingreso guarda el motivo; la ubicación habitual del reactivo se propone al recibir; el consumo queda asociado al equipo o metodología. |
| VAL-M13 | Marcas y proveedores | **Sí** | Importación | Administración → Importación masiva: importe Marcas, Proveedores (columna Marcas) y Productos (Marca, Proveedores, Proveedor preferente, Temperatura, Equipos, Metodologías). Incluya una fila con una marca que el proveedor no comercializa. | La vista previa marca esa fila con un error comprensible y no se guarda nada; corregida, se importa con sus relaciones. |
| VAL-M14 | Marcas y proveedores | No | Exportación e informes | Informes → Catálogo de reactivos (Excel) y Stock bajo el mínimo. | Incluyen marca, proveedores, preferente, plazo de reposición, temperatura, equipos y metodologías. |
| VAL-M15 | Marcas y proveedores | **Sí** | Historial | Cambie la marca y los proveedores de un reactivo. Abra Auditoría. | El cambio figura con valor anterior y nuevo, usuario y fecha. |
| VAL-M16 | Marcas y proveedores | No | Listas configurables | Agregue una opción a Equipos, ordénela con ↑↓, búsquela, modifíquela y muévala a Metodologías. | Cada acción se refleja de inmediato en el formulario del reactivo sin tocar el programa; al moverla conserva sus reactivos. |
| VAL-M17 | Marcas y proveedores | **Sí** | Permisos | Ingrese como operador e intente crear una marca, editar un proveedor o una lista. | Puede consultar, pero las acciones de edición no aparecen y la API responde «sin permiso». |
| VAL-M18 | Marcas y proveedores | **Sí** | Sin asociaciones incoherentes | Intente guardar un reactivo con una marca y un proveedor que no la comercializa; intente quitar a un proveedor una marca que usan sus reactivos. | Ambos se rechazan con un mensaje claro; el formulario ofrece «Asociar marca a proveedor» a quien tiene permiso. |
| VAL-M19 | Marcas y proveedores | No | Desactivar | Desactive una marca, un proveedor y una opción de lista que estén en uso. | No se ofrecen para registros nuevos, pero los reactivos existentes los conservan; «Reactivar» los devuelve. |
| VAL-M20 | Marcas y proveedores | **Sí** | Eliminar con dependencias | Intente eliminar una marca o una temperatura usada por reactivos; luego una sin uso. | La usada no se elimina y se listan sus registros asociados; la sin uso se elimina. |
| VAL-M21 | Marcas y proveedores | No | Reactivar | Reactive la opción desactivada en VAL-M19. | Vuelve a ofrecerse en el formulario del reactivo. |
| VAL-M22 | Marcas y proveedores | **Sí** | Migración de datos | Antes de actualizar ejecute el análisis previo (docs/22). Tras actualizar abra Catálogo → Revisión de migración. | El informe muestra cada valor anterior y nuevo; los elementos marcados «Requiere revisión» se resuelven uno a uno; ningún reactivo perdió marca, proveedores ni temperatura. |
| VAL-P02 | Solicitudes de compra | **Sí** | Borrador y edición | Guarde una solicitud como borrador, edítela y elimínela. | El borrador se edita; al eliminarlo queda constancia en la auditoría. |
| VAL-P03 | Solicitudes de compra | **Sí** | Producto no catalogado | Con y sin el permiso «Solicitar productos que no están en el catálogo», intente pedir un producto nuevo. | Sin el permiso se rechaza; con el permiso se guarda con nombre, referencia y fabricante. |
| VAL-P04 | Solicitudes de compra | **Sí** | Sin autorización | Con un usuario sin permiso de aprobar, intente aprobar o rechazar (pantalla y API). | Se rechaza; los botones no aparecen y la API responde 403. |
| VAL-P05 | Solicitudes de compra | **Sí** | Sin autoaprobación | Con la autoaprobación desactivada, intente aprobar una solicitud propia. | Se rechaza con un mensaje claro. |
| VAL-P06 | Solicitudes de compra | **Sí** | Rechazo con motivo | Rechace una solicitud sin motivo y luego con el motivo «Otro» sin observaciones y con observaciones. | Solo se acepta con motivo (y observaciones cuando el motivo las exige). El solicitante recibe el motivo. |
| VAL-P07 | Solicitudes de compra | **Sí** | Aprobación total | Apruebe una solicitud pendiente. | Queda «Aprobada»; se avisa al solicitante y a Compras; aparece en «Solicitudes aprobadas». |
| VAL-P08 | Solicitudes de compra | **Sí** | Aprobación parcial | Apruebe 5 de 10 unidades de un producto y 0 de otro, con motivo. | Queda «Aprobada parcialmente»; el solicitante ve la diferencia y el motivo; Compras solo puede ordenar lo autorizado. |
| VAL-P09 | Solicitudes de compra | **Sí** | Correcciones y versiones | Solicite correcciones; como solicitante corrija y reenvíe. | La solicitud vuelve al aprobador; el detalle muestra ambas versiones. |
| VAL-P10 | Solicitudes de compra | **Sí** | Decisión duplicada | Dos aprobadores abren la misma solicitud y deciden casi a la vez. | Solo vale la primera decisión; el segundo recibe un aviso. |
| VAL-P11 | Solicitudes de compra | **Sí** | Sin aprobador válido | Envíe una solicitud de una sección sin reglas ni responsables. | Queda en borrador con aviso; se notifica a quienes configuran los flujos. |
| VAL-P12 | Solicitudes de compra | **Sí** | Flujos de aprobación | Configure una regla de nivel 2 por monto y una regla con «deben aprobar todos». | Las solicitudes que coinciden pasan por ambos niveles y esperan a todos los aprobadores. |
| VAL-P13 | Solicitudes de compra | No | Sustitutos y reasignación | Reasigne una solicitud pendiente a otro aprobador. | El nuevo aprobador recibe el aviso; el anterior ya no puede decidir; queda en el historial. |
| VAL-P14 | Solicitudes de compra | **Sí** | Orden de compra desde solicitudes | En «Solicitudes aprobadas», genere una orden consolidando dos solicitudes; intente ordenar de nuevo la misma cantidad. | La orden queda vinculada a ambas solicitudes; no se puede ordenar dos veces lo mismo. |
| VAL-P15 | Solicitudes de compra | **Sí** | Recepción y cierre | Marque la orden enviada, reciba parcial y luego totalmente; finalice la solicitud. | La solicitud pasa por «Orden de compra emitida», «Recepción parcial», «Recibida» y «Finalizada», con avisos al solicitante. |
| VAL-P16 | Solicitudes de compra | **Sí** | Correo con falla | Detenga el servidor SMTP (o use una contraseña errónea) y apruebe una solicitud. | La decisión se guarda; el correo queda en la cola con el error y se reintenta; puede reintentarse a mano. |
| VAL-P17 | Solicitudes de compra | No | Notificaciones sin duplicar | Repita una acción de envío o recordatorio. | Cada destinatario recibe un solo aviso por evento. |
| VAL-P18 | Solicitudes de compra | No | Plantillas | Edite la plantilla «Solicitud enviada», vea la vista previa, envíe una prueba y restablezca el original. | La vista previa y la prueba reflejan los cambios; el restablecimiento vuelve al texto original. |
| VAL-P19 | Solicitudes de compra | No | Recordatorios y escalamiento | Configure recordatorios cortos (p. ej. 1 h) y deje una solicitud sin respuesta. | Se envían los recordatorios y luego se escala; queda en el historial. |
| VAL-P20 | Solicitudes de compra | No | Estadísticas y exportación | Abra «Estadísticas de compras» con filtros y exporte a Excel, CSV y PDF. | Los montos se muestran por moneda; los archivos se descargan con los filtros indicados. |
| VAL-P21 | Solicitudes de compra | **Sí** | Actualización desde 1.2.0 | Actualice una copia de producción 1.2.0 con solicitudes pendientes, aprobadas y ordenadas. | No se pierden datos; las pendientes tienen aprobador; las ordenadas quedan vinculadas a su orden. |
| VAL-X01 | Continuidad | **Sí** | Reinicio del servidor | Reinicie el servidor (o Windows) sin detener la aplicación; al volver, espere 3 minutos e ingrese desde un cliente. | La aplicación vuelve sola; el diagnóstico no informa problemas. |
| VAL-X02 | Continuidad | **Sí** | Persistencia de datos | Tras VAL-X01, verifique los datos creados durante la validación. | Todos los datos siguen presentes. |
| VAL-X03 | Continuidad | No | Diagnóstico | Ejecute healthcheck.sh / healthcheck.ps1. | «Diagnóstico: sin problemas.» |
<!-- PRUEBAS:FIN -->

## Criterio de aceptación

- 100 % de las pruebas críticas aprobadas.
- Las no críticas rechazadas tienen un plan de corrección con fecha y responsable.
- Repetir las pruebas afectadas después de cada actualización mayor o cambio de servidor.

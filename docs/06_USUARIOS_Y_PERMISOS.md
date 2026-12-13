# 06. Usuarios, roles y permisos

Menú **Administración → Usuarios y permisos** (permiso `users.view` para ver, `users.manage` para modificar).
Todos los permisos se validan en el servidor en cada operación; ocultar un botón no es la única barrera.

## 6.1 Roles predeterminados

| Rol | Pensado para | Puede |
|---|---|---|
| Superadministrador | Responsable del sistema | Todo. Solo otro superadministrador puede modificar su cuenta. |
| Administrador de inventario | Encargado de bodega | Productos, ingresos, egresos, bajas, ajustes, proveedores, ubicaciones, transferencias, compras, importación |
| Jefe de sección o supervisor | Jefe de sección | Aprobaciones, liberación de lotes, aprobación de inventario físico y de compras de su sección |
| Usuario operador | Tecnólogo/técnico | Consultar inventario de sus secciones, consumir, abrir reactivos, solicitar transferencias y compras |
| Usuario de compras | Abastecimiento | Existencias, proveedores, precios, solicitudes y órdenes de compra |
| Auditor o calidad | Calidad/auditoría | Solo lectura, auditoría y trazabilidad |

Los roles predeterminados pueden ajustarse, salvo el Superadministrador, que está protegido.

Desde la versión 1.3.0 las solicitudes de compra tienen su propio grupo de permisos («Solicitudes de
compra»: crear, solicitar productos no catalogados, editar, enviar, ver propias/de la sección/todas,
aprobar, rechazar, pedir correcciones, cancelar, gestionar aprobadas, configurar flujos y plantillas,
historial). Ningún comportamiento depende del nombre del rol: combine los permisos en roles propios. La
actualización asignó los permisos nuevos a quien ya tenía el equivalente (detalle en 23.9).

Desde la versión 1.6.0 existe el grupo «Almacenamiento de muestras» (18 permisos `samples.*`: ver,
buscar, ubicaciones, registrar, almacenar, crear racks, plantillas, equipos, administrar ubicaciones,
trasladar muestras y racks, retirar, devolver, descartar, conservación, exportar, historial y configurar).
La actualización los asignó a los roles predeterminados (operador, supervisor, administrador de
inventario y auditor; detalle en 28.10). Los roles personalizados no reciben permisos nuevos: asígnelos
desde **Usuarios y permisos → Roles**.

## 6.2 Crear un usuario

1. **Nuevo usuario**.
2. Complete nombre de usuario, nombre, correo y una contraseña inicial (mínimo 10 caracteres, no común).
3. **Roles**: uno o varios (los permisos se suman).
4. **Secciones a las que accede**: el usuario solo verá y operará el stock de esas secciones. Marque
   **Acceso a todas las secciones** para jefaturas o calidad.
5. **Sección predeterminada**: la que aparece preseleccionada en ingresos y consumos.
6. **Guardar**. Entregue la contraseña por un medio seguro.

**Resultado esperado:** el usuario aparece en la lista con estado *Activo* y puede ingresar.

## 6.3 Modificar, restablecer contraseña y desactivar

- **Editar** (lápiz) → cambie lo necesario. Para restablecer la contraseña escriba una nueva en
  *Contraseña*; déjela vacía para no cambiarla. El cambio queda en auditoría, sin la contraseña.
- **Desactivar**: desmarque *Activo*. El usuario no puede ingresar, pero su historial se conserva.
  Los usuarios nunca se eliminan. Nadie puede desactivar su propia cuenta.

## 6.4 Roles personalizados

En **Roles y matriz de permisos** → **Nuevo rol**: código, nombre, descripción y los permisos marcados
uno a uno, agrupados por módulo. Ejemplos:

| Rol de ejemplo | Permisos |
|---|---|
| Operador con bajas | Los de *Usuario operador* + `consumption.dispose` |
| Supervisor sin precios | Los de *Supervisor* sin `products.view_prices` |
| Responsable de calidad | `lots.release`, `lots.evaluate`, `audit.view`, `movements.view`, `inventory.view`, `reports.view` |

Permisos sensibles:

- `products.view_prices`: sin él, precios y valorizaciones se ocultan en pantallas, informes y API.
- `consumption.fefo_override`: continuar un consumo pese a la advertencia FEFO (con justificación).
- `movements.reverse`: revertir movimientos (con justificación; nunca se borran).
- `lots.release`: liberar, rechazar o retirar lotes.
- `lots.edit_expiry`: cambiar vencimientos (queda en auditoría).

## 6.5 Restricción por sección

Un usuario sin *Acceso a todas las secciones* solo ve existencias, lotes, movimientos, transferencias e
informes de sus secciones, y no puede operar sobre otras.

**Permisos individuales.** En la ficha del usuario, *Permisos adicionales* agrega permisos sin crear un
rol nuevo y *Permisos revocados* quita permisos que sus roles otorgan (p. ej. un supervisor que no debe
revertir movimientos). Ambos quedan en la auditoría.

**Restricción por campo.** Cada campo personalizado puede exigir un permiso para verlo y otro para
editarlo (11.2). **Módulos personalizados:** cada módulo agrega tres permisos («Ver registros», «Crear y
editar registros», «Cambiar estados con aprobación») en el grupo *Módulos personalizados* del editor de
roles. **Personalización:** `custom.manage` configura campos, formularios, módulos, automatizaciones y
apariencia; `custom.design` crea informes y tableros compartidos; `custom.history` ve y restaura versiones
de la configuración; `tasks.view` permite ver y completar tareas.

## 6.6 Verificación en dos pasos

Además de la contraseña, pide un código de 6 dígitos que genera una aplicación del teléfono (TOTP,
estándar RFC 6238). Funciona sin Internet en el servidor.

**Activarla (cada usuario, para su cuenta):**

1. Icono de **escudo** (arriba a la derecha) → **Configurar**.
2. Instale en el teléfono Google Authenticator, Microsoft Authenticator, FreeOTP o Aegis.
3. Escanee el QR (o escriba la clave manual) e ingrese el código de 6 dígitos → **Activar**.
4. Guarde los 10 **códigos de recuperación** (**Descargar** o imprimir). Cada uno sirve una sola vez si
   pierde el teléfono. Pulse **Ya los guardé**.

Desde entonces, al ingresar se pide el código después de la contraseña. Los intentos fallidos cuentan
para el bloqueo temporal igual que las contraseñas.

**Exigirla a todos:** Configuración → Seguridad → *Exigir verificación en dos pasos*. El administrador
debe tenerla activa antes. Quien no la tenga verá solo la pantalla de configuración al ingresar.

**Usuario que perdió el teléfono y los códigos:** en la lista de usuarios, columna *2 pasos* →
**Restablecer** → **Confirmar**. La próxima vez ingresará solo con contraseña (y si es obligatoria, deberá
configurarla de nuevo). Queda en auditoría.

**Generar nuevos códigos de recuperación:** escudo → ingrese el código actual → *Generar nuevos códigos*.
Los anteriores dejan de servir.

Si el reloj del teléfono está desfasado más de 30 segundos, los códigos serán rechazados: active la hora automática.

## 6.7 Registros de acceso

**Administración → Auditoría** muestra inicios y cierres de sesión, intentos fallidos, bloqueos,
uso de códigos de recuperación, activación o restablecimiento de la verificación en dos pasos, cambios de
permisos y de configuración. Filtre por acción, usuario o fecha. La auditoría no puede modificarse ni
borrarse, ni siquiera por SQL.

## 6.8 Contraseña del administrador olvidada

Si queda otro superadministrador, que la restablezca desde *Usuarios*. Si no, en el servidor
(terminal de Linux o PowerShell, carpeta del programa):

```bash
docker compose exec backend python manage.py changepassword <usuario>
```

Para restablecer además su verificación en dos pasos:

```bash
docker compose exec backend python manage.py shell -c "from apps.accounts.models import User; from apps.accounts.views import disable_2fa; disable_2fa(User.objects.get(username='<usuario>'))"
```

Quien puede ejecutar comandos en el servidor tiene control total del sistema: proteja el acceso al servidor.

# 30. Actualización de 1.6.0 a 1.7.0 sin pérdida de datos

La actualización conserva la base de datos, `.env`, `backups\`, `certs\`, `logs\` y toda la configuración
institucional. **No reinicializa la base de datos** ni elimina tablas o registros. Tiempo estimado: 10 a 20
minutos (la aplicación queda detenida unos minutos durante las migraciones).

El procedimiento y las protecciones del script son los mismos de la versión 1.5.0
([27_ACTUALIZACION_A_1.5.0.md](27_ACTUALIZACION_A_1.5.0.md) §27.2): respaldo verificado antes de cualquier
cambio, migraciones en un paso explícito y reversión si la versión nueva no arranca.

## 30.1 Qué cambia en los datos

| Migración | Qué hace | ¿Borra datos? |
|---|---|---|
| `samples 0003_v170_organization` | Campos nuevos en unidades y compartimentos: modalidad de uso, secciones autorizadas, finalidad, responsables, condiciones, capacidad, código de barras. Tipo de infraestructura «bodega». | No |
| `inventory 0013_v170_organization` | Enlace de cada ubicación de inventario con la estructura central; sección opcional en saldos y movimientos; sección consumidora; tabla de traslados físicos. | No |
| `organization 0001_v170_organization` | Tabla de decisiones sobre posibles duplicados. | No |
| `inventory 0014_v170_centralize_locations` | Centraliza las ubicaciones (ver abajo). Reversible e idempotente. | No |
| `accounts 0016_v170_organization_permissions` | Otorga a cada rol los permisos nuevos equivalentes a lo que ya podía hacer. No quita ninguno. | No |

Las migraciones solo agregan tablas y columnas (vacías o con valor por omisión) y completan datos. Lo
verifican las pruebas automatizadas `test_organization_migration.py`.

**Qué ocurre con lo que ya tenía**

| Dato de la 1.6.0 | En la 1.7.0 |
|---|---|
| Secciones, usuarios, roles | Sin cambios. |
| Cada **equipo de muestras** | Es una unidad de almacenamiento con finalidad *muestras*. Si tenía sección, uso exclusivo de esa sección; si no, uso general. |
| Cada **ubicación de inventario** sin ubicación superior | Genera **una unidad propia**, finalidad *reactivos*, uso exclusivo de su sección (igual que antes). |
| Cada ubicación de inventario **dentro de otra** | Es un compartimento de la unidad correspondiente, con la misma jerarquía. |
| Dos ubicaciones con el **mismo nombre** | **Siguen separadas.** Nada se fusiona por nombre. Si el código coincide con el de un equipo de muestras, la de inventario recibe el sufijo `-INV`. Los pares parecidos se listan para revisión (§30.4). |
| Existencias (saldos) | Mismas cantidades, lotes, vencimientos y ubicaciones. **Siguen reservadas a su sección.** |
| Movimientos, transferencias, recepciones, inventarios, auditoría | No se modifican. Los consumos antiguos muestran sección consumidora **«No determinada»** cuando no hay forma segura de saberla. |
| Racks, muestras y su historial | Sin cambios. |
| Productos | Conservan sus secciones. Un producto sin secciones marcadas queda como «Todas las secciones». |

**Permisos que recibe cada rol**

| Si el rol ya tenía… | Recibe |
|---|---|
| `inventory.view`, `samples.locations_view`, `locations.manage` o `samples.equipment_manage` | `organization.view` |
| `samples.equipment_manage` | `organization.infrastructure_manage` |
| `locations.manage` o `samples.equipment_manage` | `organization.units_manage`, `organization.compartments_manage`, `organization.restrictions_manage`, `organization.deactivate` |
| `inventory.view` junto con `transfers.execute` o `locations.manage` | `inventory.relocate` |

## 30.2 Antes de actualizar

1. Avise a los usuarios y elija un horario sin operación.
2. **Respaldo manual adicional** (recomendado) y copia a otro disco o equipo:
   ```powershell
   cd C:\BK-LabStock
   powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
   ```
   En Linux: `./scripts/backup.sh`.
3. Exporte desde la aplicación el informe *Inventario general*, para comparar después.

## 30.3 Actualizar

- **Con BK-LabStock Manager:** *Actualizaciones → Buscar actualizaciones* y siga el asistente. Respalda antes
  y revierte automáticamente si la versión nueva no arranca.
- **Con los scripts (repositorio git):**
  ```powershell
  cd C:\BK-LabStock
  git fetch
  git checkout main
  powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1
  ```
  En Linux: `./scripts/update.sh`. Escriba **ACTUALIZAR** cuando se solicite.
- **Sin repositorio git:** descomprima el paquete 1.7.0 sobre la carpeta de instalación (no borre `.env`,
  `backups\`, `certs\` ni `logs\`) y ejecute `scripts\update.ps1 -Local`.

El final debe decir `Actualización completada. Versión instalada: 1.7.0` y `sin migraciones pendientes`.

## 30.4 Después de actualizar

1. **Compare las existencias** con el informe exportado: los totales por producto deben coincidir.
2. Abra **Organización del laboratorio → Ubicaciones y compartimentos**: deben verse todas sus ubicaciones y
   equipos anteriores.
3. **Revise los posibles duplicados** en *Unidades de almacenamiento* (aviso amarillo, si lo hay). Para cada
   par decida «Son lugares distintos» o «Son el mismo lugar…». Hasta que decida, ambas unidades funcionan
   por separado, como en la 1.6.0. Ver capítulo 29, §29.12.
4. **Ajuste la modalidad de uso** de las unidades que se comparten: edite la unidad y elija *Uso general* o
   *Uso compartido* con sus secciones. Indique la finalidad *Ambos* si guarda reactivos y muestras.
5. **Decida qué stock se comparte.** Las existencias anteriores siguen reservadas a su sección. Para que
   varias secciones consuman del mismo saldo: marque en el producto las secciones que lo usan y, en la
   ubicación, use **Liberar como stock compartido** (§29.11). Hágalo solo donde corresponda; es una decisión
   del laboratorio y queda en la auditoría.
6. Registre un consumo de prueba y verifique la franja «Sección consumidora».
7. Abra **Acerca de** (pie del menú) y confirme la versión `1.7.0`.

Si no hace los pasos 3 a 5, el sistema sigue operando como en la 1.6.0: cada sección con sus ubicaciones y
su stock.

## 30.5 Si algo falla

```powershell
cd C:\BK-LabStock
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Rollback
```

Si la versión anterior no arranca con la base de datos migrada, restaure el respaldo previo que el script
indica en pantalla (también queda en `logs\update-previous.txt`):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 backups\<archivo indicado>
```

En Linux: `./scripts/update.sh --rollback` y `./scripts/restore.sh backups/<archivo>`. Envíe a soporte el
archivo `logs\update-<fecha>.log` y, desde «Acerca de», la información técnica copiada.

## 30.6 Integraciones

Las rutas de la API de la 1.6.0 siguen disponibles (capítulo 29, §29.17). Cambios a considerar:

- En `/api/stock/` y `/api/movements/`, `section` puede ser `null` (stock compartido).
- `/api/locations/?section=` devuelve las ubicaciones que la sección **puede usar**, no solo las que le
  pertenecían.
- Las direcciones de pantalla `/ubicaciones`, `/secciones` y `/muestras/ubicaciones` redirigen al módulo
  nuevo.

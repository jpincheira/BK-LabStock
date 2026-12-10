# 27. Actualización de 1.4.0 a 1.5.0 sin pérdida de datos

La actualización conserva la base de datos (volumen `<proyecto>_db_data`), `.env`, `backups\`, `certs\`,
`logs\` y toda la configuración institucional. Tiempo estimado: 10 a 20 minutos (la aplicación queda
detenida unos 2 a 5 minutos durante las migraciones).

## 27.1 Qué cambia en los datos

| Migración | Qué hace | ¿Borra datos? |
|---|---|---|
| `catalog 0008_v150_supplier_contacts` | Tabla nueva de contactos de proveedor. | No |
| `purchasing 0006_v150_oc_flow` | Campos nuevos de la orden (emitida por/el, enviada por, motivos de autorización, cancelaciones) y de la solicitud (cierre, no recibido); tabla de comunicaciones con proveedores. | No |
| `purchasing 0007_v150_migrate_orders` | Completa «emitida por/el» con el aprobador de las órdenes antiguas. Las solicitudes en estado «Recibida» pasan a «Finalizada» (automática), con un evento que lo explica. Reversible. | No |
| `receiving 0004_v150_reception_exceptions` | Campos de excepción autorizada en las filas de recepción. | No |
| `inventory 0012_v150_count_scan` | Alcance del inventario y tabla de lecturas de conteo. | No |
| `core 0015_v150_theme_catalogs` | Cambia el color principal al azul institucional **solo si seguía el verde predeterminado**; marca el motivo «Compra»; agrega la plantilla «Productos pendientes». Los colores, logos e íconos propios se conservan. | No |

Las migraciones solo agregan tablas o columnas (con valor por omisión o vacías) y completan datos. No hay
`RemoveField`, `DeleteModel` ni SQL destructivo (lo verifica la prueba automatizada VAL-32).

Los roles reciben los permisos nuevos derivados de los que ya tenían (ver
[24_RECEPCION_CONTRA_ORDEN_DE_COMPRA.md](24_RECEPCION_CONTRA_ORDEN_DE_COMPRA.md) §24.6).

## 27.2 Protecciones del script de actualización

- Identifica el **proyecto Docker** de esta carpeta (`COMPOSE_PROJECT_NAME` del `.env`, la carpeta de
  trabajo de los contenedores existentes o el nombre de la carpeta) y lo **fija en `.env`**. Si otra
  carpeta usa el mismo nombre de proyecto, se detiene.
- Comprueba que exista el volumen de datos `<proyecto>_db_data` **antes** de hacer cambios, para no crear
  una base de datos vacía.
- Crea un respaldo y verifica su huella SHA-256 y su tamaño. Sin respaldo válido no actualiza.
- Aplica las migraciones en un paso explícito, con la base de datos en marcha y la aplicación detenida.
- Solo actúa sobre los contenedores de BK-LabStock. **Nunca** usa `docker compose down --volumes`,
  `docker system prune` ni toca otros proyectos (por ejemplo InvenTree en `C:\BKLab\inventree`).
- Guarda todo en `logs\update-AAAAMMDD-HHMMSS.log` e indica cómo recuperar si algo falla.

## 27.3 Paso a paso en Windows 11 (instalación en `C:\BK-LabStock`)

1. **Avise** a los usuarios y elija un horario sin operación.
2. Inicie sesión en Windows con el usuario que ejecuta Docker Desktop y espere que Docker Desktop indique
   *Engine running*.
3. Abra **PowerShell como administrador** y vaya a la carpeta:
   ```powershell
   cd C:\BK-LabStock
   ```
4. Verifique el estado actual (deben verse los servicios `db`, `redis`, `backend`, `worker`, `web`):
   ```powershell
   docker compose ps
   ```
5. **Respaldo manual adicional** (recomendado):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
   ```
   Copie el archivo más reciente de `C:\BK-LabStock\backups\` a otro disco o equipo.
6. Exporte el informe *Inventario actual* desde la aplicación (para comparar después).
7. Actualice:
   - **Si la carpeta es un repositorio git** (existe `C:\BK-LabStock\.git`):
     ```powershell
     git status
     git fetch
     git checkout main
     powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1
     ```
     Escriba **ACTUALIZAR** cuando se solicite.
   - **Si no es un repositorio git:** descomprima el paquete de la versión 1.5.0 **sobre**
     `C:\BK-LabStock` reemplazando archivos (no borre `.env`, `backups\`, `certs\` ni `logs\`) y ejecute:
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Local
     ```
8. Revise que el final diga `Actualización completada. Versión instalada: 1.5.0`, `sin migraciones
   pendientes` y el diagnóstico sin problemas.
9. Compruebe que InvenTree sigue funcionando (sus contenedores no se detuvieron):
   ```powershell
   docker ps --format "table {{.Names}}\t{{.Status}}"
   ```
10. **Verificación funcional** (ver §27.5).
11. **Opcional — bandeja:** copie la carpeta `tray` del paquete 1.5.0 a `C:\BK-LabStock\tray`, ejecute
    `BK-LabStock-Manager.exe` y, en su menú, active *Iniciar automáticamente con Windows*. Ver
    [26_APLICACION_DE_BANDEJA.md](26_APLICACION_DE_BANDEJA.md).

Con el instalador gráfico (BK-LabStock Manager), use **Actualizaciones → Buscar actualizaciones** y siga el
asistente: también respalda antes y revierte automáticamente si la versión nueva no arranca.

## 27.4 Si algo falla

```powershell
cd C:\BK-LabStock
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Rollback
```

Si la versión anterior no arranca con la base de datos migrada, restaure el respaldo previo que el script
indica en pantalla (también queda en `logs\update-previous.txt`):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 backups\<archivo indicado>
```

Envíe a soporte el archivo `logs\update-<fecha>.log`.

## 27.5 Verificación después de actualizar

- Ingrese y compruebe que el total de existencias coincide con el informe exportado en el paso 6.
- **Compras:** abra una solicitud aprobada, genere su orden: debe quedar «Emitida» sin pedir otra
  aprobación. Las solicitudes antes «Recibidas» aparecen «Finalizadas».
- **Ingresos:** con motivo «Compra» elija la orden; deben aparecer los productos esperados.
- **Inventarios:** cree un inventario de una ubicación y escanee un producto.
- **Apariencia:** si usaba el verde predeterminado, ahora verá el azul institucional; si tenía un color
  propio, se conserva (puede aplicar el tema con *Administración → Apariencia → Aplicar tema institucional*).
- Revise **Auditoría**: deben verse los eventos de la actualización y de la prueba.

Las pruebas manuales en Windows 11 del protocolo (VAL-23 a VAL-28, bandeja) se registran en
[18_VALIDACION_FUNCIONAL.md](18_VALIDACION_FUNCIONAL.md).

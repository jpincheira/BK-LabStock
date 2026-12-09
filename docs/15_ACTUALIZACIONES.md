# 15. Actualizaciones

Una actualización cambia el **programa**; los **datos** (volúmenes Docker), `.env`, `backups/`, `certs/`
y la configuración institucional guardada en la base de datos se conservan. Las migraciones de la base
de datos se aplican automáticamente al iniciar la nueva versión.

## 15.1 Antes de actualizar

1. **Versión instalada:** aparece en la pantalla de acceso («Versión 1.0.0») y en el centro de ayuda.
2. **Notas de la versión:** lea `docs/CAMBIOS.md` de la versión nueva, en especial «Cambios que requieren
   acción».
3. **Compatibilidad:** Docker 24+ y Compose v2 siguen siendo suficientes salvo que las notas indiquen otra cosa.
4. Elija un horario sin operación (la aplicación queda detenida unos minutos) y avise a los usuarios.

> **Actualización a 1.5.0:** siga [27_ACTUALIZACION_A_1.5.0.md](27_ACTUALIZACION_A_1.5.0.md) (paso a paso
> para Windows 11, migraciones y verificación). Desde 1.5.0 el script fija el nombre del proyecto Docker en
> `.env` (`COMPOSE_PROJECT_NAME`), verifica el volumen de datos antes de actualizar y deja un registro en
> `logs/update-*.log`.

> **Actualización a 1.2.0:** reorganiza marcas, proveedores y campos del catálogo y migra los datos.
> Antes de actualizar lea [22_MARCAS_PROVEEDORES_Y_MIGRACION.md](22_MARCAS_PROVEEDORES_Y_MIGRACION.md),
> que incluye un análisis previo sin modificar datos y los comandos exactos.

## 15.2 Actualización automática (instalación con git)

Linux, en la carpeta del programa:

```bash
./scripts/update.sh
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1
```

El script: muestra la versión instalada y los cambios disponibles; pide escribir **ACTUALIZAR**; crea un
respaldo y **verifica su huella**; registra el código y el respaldo actuales en `logs/update-previous.txt`;
descarga la versión nueva (`git pull`); reconstruye las imágenes; reinicia los servicios; espera al backend;
comprueba que no queden migraciones pendientes; ejecuta el diagnóstico completo.

**Resultado esperado:** `Actualización completada. Versión instalada: X.Y.Z` y «Diagnóstico: sin problemas.»

Si modificó archivos del programa a mano, el script se detiene antes de tocar nada (`git status` los muestra).

## 15.3 Actualización sin git (archivo ZIP)

1. Respalde: `./scripts/backup.sh` (o `.ps1`).
2. Descomprima la versión nueva **sobre** la carpeta del programa, reemplazando archivos. No borre
   `.env`, `backups/`, `certs/` ni `logs/`.
3. Ejecute `./scripts/update.sh --local` (o `.\scripts\update.ps1 -Local`).

## 15.4 Verificación posterior

- Ingrese y revise el dashboard, un lote y un movimiento recientes.
- Compare el total de existencias con el informe *Inventario actual* exportado antes de actualizar.
- Revise la auditoría: deben verse los accesos de la prueba.

## 15.5 Si algo falla: reversión

```bash
./scripts/update.sh --rollback          # Linux
.\scripts\update.ps1 -Rollback           # Windows
```

Vuelve al código anterior (pide escribir **REVERTIR**) y lo inicia. Si la versión nueva ya modificó la
estructura de la base de datos, la versión anterior puede no arrancar: el script lo indica y muestra el
comando para **restaurar el respaldo previo** a la actualización, que deja todo como estaba (se pierden
los movimientos registrados después de actualizar; anótelos antes).

## 15.6 Personalizaciones

La configuración institucional, roles, listas y demás ajustes viven en la base de datos y no se
sobrescriben al actualizar. No modifique archivos del programa: los cambios locales se pierden o impiden
actualizar.

# 22. Marcas, proveedores y actualización a la versión 1.2.0

La versión 1.2.0 reorganiza la información comercial del catálogo de reactivos: las marcas pasan a ser un
registro maestro, cada proveedor declara qué marcas comercializa, cada reactivo se asocia a una marca y a
uno o varios proveedores (con un proveedor preferente) y varios campos de texto libre se reemplazan por
listas configurables. Este documento explica el cambio, los comandos exactos para actualizar y cómo
revisar lo que la migración no pudo decidir sola.

## 22.1 Qué cambia

| Antes (1.1.0) | Ahora (1.2.0) |
|---|---|
| «Marca» y «Fabricante» como texto libre en cada reactivo | **Marca** elegida del registro maestro (Abastecimiento → Marcas). El fabricante no se convierte en proveedor |
| Proveedores del reactivo sin relación con la marca | **Proveedores asociados** (varios) y un **proveedor preferente**; solo se ofrecen los proveedores que comercializan la marca elegida |
| Temperatura mínima y máxima | **Temperatura de almacenamiento** desde una lista configurable (8 opciones iniciales con sus límites) |
| Tiempo de reposición del reactivo | Se usa el **tiempo habitual de entrega del proveedor preferente**; si no hay, se muestra «No configurado» |
| Punto de reposición | Se usa el **stock mínimo** |
| Criticidad | Eliminada. La evaluación y liberación de lotes («Requiere evaluación y liberación de lote») se mantiene |
| «Equipos o metodología» como texto | Dos listas: **Equipos compatibles** y **Metodologías asociadas** (varias de cada una) |
| — | **Ubicación habitual** del reactivo, que se propone al recibirlo |
| — | **Motivo de ingreso** opcional (Compra, Donación, Devolución, Préstamo, Ajuste) |

Las listas se administran en **Catálogo → Categorías y listas** (sección 7.3) y las marcas en
**Abastecimiento → Marcas** (sección 7.4). Nada de esto exige programar.

## 22.2 Antes de actualizar: análisis previo (opcional, recomendado)

El análisis lee la base de datos actual **sin modificar nada** y genera un Excel con lo que hará la
migración: marcas que se crearán o consolidarán (p. ej. «QIAGEN» y «qiagen »), temperaturas que se
asociarán o crearán, equipos y metodologías detectados, proveedores preferentes y la lista de elementos
que requerirán revisión manual.

Linux, en la carpeta del programa:

```bash
git pull --ff-only
docker compose build backend
docker compose run --rm backend python manage.py analizar_migracion_catalogo
```

Windows (PowerShell, en la carpeta del programa):

```powershell
git pull --ff-only
docker compose build backend
docker compose run --rm backend python manage.py analizar_migracion_catalogo
```

**Resultado esperado:** un resumen en la consola (reactivos, marcas, elementos a revisar) y el archivo
`backups/analisis_migracion_catalogo_AAAAMMDD_HHMM.xlsx` con las hojas *Resumen*, *Detalle*, *Marcas*,
*Opciones nuevas* y *Proveedor–marca*. Revíselo con quien administra el catálogo. Si algo no le convence, corrija
los datos en la versión actual (aún no se ha migrado nada) y repita el análisis.

> Sin git (archivo ZIP): descomprima la versión nueva sobre la carpeta del programa (sin borrar `.env`,
> `backups/`, `certs/` ni `logs/`) y ejecute solo las dos últimas líneas.

## 22.3 Actualizar

Como ya descargó la versión nueva en 22.2, use el modo `--local` (no vuelve a descargar):

```bash
./scripts/update.sh --local                                   # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1 -Local   # Windows
```

Si **no** hizo el análisis previo, basta con la actualización habitual (descarga y migra):

```bash
./scripts/update.sh                                           # Linux
```

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update.ps1          # Windows
```

El script pide escribir **ACTUALIZAR**, crea un **respaldo verificado** (SHA-256), reconstruye las
imágenes y reinicia. Al iniciar, el backend aplica tres migraciones del catálogo, cada una completa o
nada:

1. **Estructura nueva**: tablas de marcas, proveedor–marca e informe de migración; campos nuevos del
   reactivo. No borra nada.
2. **Traspaso de datos**: crea las marcas, asocia proveedores, temperaturas, equipos y metodologías, fija
   el proveedor preferente y registra cada decisión en el informe de migración.
3. **Retiro de campos antiguos**: elimina fabricante, marca en texto, temperaturas mínima y máxima,
   punto y tiempo de reposición, criticidad y «equipos o metodología» en texto. Sus valores quedan
   guardados en el informe de migración.

**Resultado esperado:** `Actualización completada. Versión instalada: 1.2.0` y «Diagnóstico: sin
problemas.»

## 22.4 Qué decide la migración

| Dato anterior | Regla |
|---|---|
| Marca (texto) | Se agrupa por nombre normalizado (sin mayúsculas, tildes ni espacios extra); se usa la variante más frecuente. Nombres parecidos (p. ej. «Thermo» y «Thermo Fisher») se crean por separado y se marcan para revisión |
| Fabricante | Si el reactivo no tenía marca, el fabricante pasa a ser su marca (con revisión). Nunca se crea un proveedor a partir de un fabricante |
| Proveedores del reactivo | Se conservan. Cada proveedor queda asociado a la marca de sus reactivos |
| Proveedor preferente | Un único proveedor queda como preferente. Si había varios preferentes se conserva el primero; si había varios sin preferente, se marca para revisión |
| Temperatura mín./máx. | Si coincide con los límites de una opción de la lista, se asocia; si no, se crea una opción «X a Y °C» y se marca para revisión |
| Equipos o metodología | El texto se separa por comas, punto y coma o saltos de línea; cada parte se asocia a una opción existente o se crea en Equipos o Metodologías según su nombre (con revisión si se creó) |
| Tiempo de reposición | Si difiere del tiempo de entrega del proveedor preferente, o el proveedor no tiene uno, se marca para revisión. No se modifica el proveedor |
| Punto de reposición | Si era mayor que el stock mínimo se marca para revisión. **El stock mínimo no se sube automáticamente** |
| Criticidad | Queda registrada en el informe |

El análisis también advierte si campos personalizados, automatizaciones, informes, tableros o vistas
guardadas mencionan los campos retirados; ajústelos después de actualizar.

## 22.5 Revisión de la migración

**Catálogo → Revisión de migración** (permiso `products.manage`). Muestra, por reactivo y campo, el
valor anterior, el nuevo y el motivo o la acción realizada. Por omisión aparecen los **Pendientes de
revisión**: lo que la migración no pudo decidir sola. Se puede buscar y filtrar por campo.

1. Lea el motivo de cada elemento pendiente.
2. Si hace falta, corrija el reactivo en el Catálogo de reactivos (p. ej. elegir otra marca, asociar el
   proveedor correcto, definir el preferente o ajustar el stock mínimo).
3. Pulse **Marcar revisado** y, si quiere, escriba una nota. Queda registrado quién y cuándo.
4. **Informe Excel** descarga el informe completo para archivarlo.

**Resultado esperado:** el contador de pendientes llega a 0.

## 22.6 Verificación posterior

- Compare el número de reactivos y el total de existencias con lo exportado antes de actualizar.
- Abra tres reactivos al azar: marca, proveedores, preferente, temperatura y equipos deben coincidir con el
  Excel del análisis previo.
- Ejecute los casos **VAL-M01 a VAL-M22** del protocolo de validación (documento 18).

## 22.7 Si algo falla: volver atrás

La tercera migración retira columnas, por lo que la versión 1.1.0 no puede abrir una base ya migrada.
Para volver atrás se restaura el respaldo que la actualización creó (sección 15.5):

```bash
./scripts/update.sh --rollback                     # Linux: vuelve al código anterior
./scripts/restore.sh backups/<respaldo previo>.dump   # y restaura los datos previos
```

```powershell
.\scripts\update.ps1 -Rollback
.\scripts\restore.ps1 backups\<respaldo previo>.dump
```

El nombre del respaldo previo figura en la consola de la actualización y en `logs/update-previous.txt`.
Se pierden los movimientos registrados después de actualizar: anótelos antes.

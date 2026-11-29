# 14. Respaldos y restauración

## 14.1 Qué se respalda

Cada respaldo genera en la carpeta `backups/` del servidor:

| Archivo | Contenido |
|---|---|
| `labstock-AAAAMMDD-HHMMSS-N.dump` | **Toda la base de datos**: inventario, lotes, movimientos, auditoría, usuarios, roles y permisos, configuración institucional, listas, informes y plantillas guardadas |
| `….dump.sha256` | Huella para verificar que el archivo no se dañó |
| `…-adjuntos.tar.gz` | Archivos adjuntos (solo si existen) |

**No incluye** `.env` (claves) ni `certs/` (certificados). Respáldelos aparte, en un medio protegido,
cada vez que cambien: sin `DJANGO_SECRET_KEY` y `POSTGRES_PASSWORD` originales se puede restaurar igual,
pero conviene conservarlos.

Los archivos de respaldo contienen todos los datos (incluidas las huellas de contraseñas): en Linux quedan
legibles solo por su propietario (permiso 600).

## 14.2 Respaldo automático diario

Lo ejecuta el servicio `worker` a la hora `BACKUP_HOUR` de `.env` (por defecto 02:00). Cada respaldo se
**verifica** (que el archivo pueda leerse y contenga datos), se registra en **Configuración → Respaldos**
y, si falla, genera una notificación. Los respaldos automáticos más antiguos que la **retención**
(Configuración, 30 días por defecto) se eliminan.

## 14.3 Respaldo manual

- Desde la aplicación: Configuración → Respaldos → **Respaldar ahora**.
- Linux: `./scripts/backup.sh` · Windows: `.\scripts\backup.ps1`

Haga uno antes de cualquier operación delicada (importación grande, actualización, restauración).

## 14.4 Estrategia 3-2-1 (recomendada)

**3** copias de los datos, en **2** medios distintos, **1** fuera del servidor (o del edificio).

1. Copia 1: la base de datos en uso.
2. Copia 2: `backups/` en el servidor (automático).
3. Copia 3: copia diaria de `backups/` a otro medio. Ejemplos:

**Disco externo (Linux)**, montado en `/mnt/respaldo`:

```bash
sudo rsync -a /opt/bklab/labstock/backups/ /mnt/respaldo/labstock/
```

Programe la copia con `sudo crontab -e` y la línea:

```
30 3 * * * rsync -a /opt/bklab/labstock/backups/ /mnt/respaldo/labstock/
```

**Carpeta de red (Windows)**, PowerShell (administrador):

```powershell
robocopy C:\BKLab\LabStock\backups \\servidor-archivos\respaldos\labstock /E /Z /R:2 /W:5
```

y prográmelo en el Programador de tareas (diario, 03:30, «Ejecutar tanto si el usuario inició sesión como si no»).

**Cifrar la copia externa** (recomendado si sale del edificio). Linux, con una frase de paso guardada en
un lugar seguro:

```bash
gpg --symmetric --cipher-algo AES256 -o labstock-AAAAMMDD.dump.gpg backups/labstock-AAAAMMDD-….dump
# descifrar:  gpg -o labstock.dump -d labstock-AAAAMMDD.dump.gpg
```

En Windows puede usar 7-Zip con cifrado AES-256 o BitLocker To Go en el disco externo.

### Cifrado y copia externa automáticos (recomendado)

La aplicación puede cifrar cada respaldo y copiarlo a otro disco sin intervención:

| Variable de `.env` | Efecto |
|---|---|
| `BACKUP_PASSPHRASE` | Frase de paso (mínimo 12 caracteres). Cada respaldo se cifra con AES-256-GCM (clave derivada con scrypt) y queda como `….dump.enc`; el archivo sin cifrar se elimina. |
| `BACKUP_OFFSITE_DIR` | Carpeta del servidor donde está montado un NAS, recurso de red o disco externo. Cada respaldo se copia allí y se verifica su SHA-256. |

Después de editar `.env`, reinicie con `scripts/start.sh` (o `start.ps1`). En Configuración → Respaldos
se indica si el cifrado y la copia externa están activos, y cada fila muestra el resultado de la copia
externa. Si la copia falla, el respaldo local se conserva y los administradores reciben una notificación.

> **Guarde la frase de paso fuera del servidor** (caja fuerte, gestor de contraseñas institucional).
> Sin ella, los respaldos cifrados no pueden restaurarse. Cambiarla no afecta a los respaldos ya
> hechos: conserve también la anterior mientras existan respaldos cifrados con ella.

`restore.sh` y `restore.ps1` reconocen los archivos `.enc` y piden la frase (o la toman de
`BACKUP_PASSPHRASE`). Para descifrar manualmente:
`docker compose exec backend python manage.py backup_decrypt /backups/labstock-….dump.enc /backups/labstock.dump`.

## 14.5 Verificar un respaldo

En la aplicación: Configuración → Respaldos → **Verificar integridad** en la fila del respaldo.
Linux, en `backups/`: `sudo sha256sum -c labstock-….dump.sha256` → `OK`.
Windows: `Get-FileHash -Algorithm SHA256 backups\labstock-….dump` y compare con el contenido del `.sha256`.

## 14.6 Restaurar

> **La restauración reemplaza TODOS los datos actuales** por los del respaldo. Antes de restaurar, el
> script crea automáticamente un respaldo de seguridad del estado actual.

Linux, en la carpeta del programa:

```bash
sudo ./scripts/restore.sh backups/labstock-20261128-020000-41.dump
```

Windows (el archivo debe estar en la carpeta `backups`):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 backups\labstock-20261128-020000-41.dump
```

Pasos que realiza: verifica la huella SHA-256 y que el archivo sea un respaldo válido; pide escribir
**RESTAURAR**; respalda el estado actual; detiene la aplicación; reemplaza la base de datos; restaura
los adjuntos si el respaldo los incluye; vuelve a iniciar.

Después: ingrese, revise el inventario y la auditoría y avise a los usuarios.

## 14.7 Prueba de recuperación (cada 6 meses)

1. En **otro** computador, instale LabStock (03 o 02).
2. Copie un respaldo reciente a su carpeta `backups/` y restáurelo.
3. Verifique: ingreso con un usuario real, totales del inventario iguales a los de producción en esa fecha,
   trazabilidad de un lote y auditoría.
4. Registre el resultado (fecha, respaldo usado, responsable) en el protocolo de validación (prueba VAL-R03).

## 14.8 Volúmenes Docker: advertencia

- `docker compose down`, `stop.sh` o borrar contenedores **no** borra los datos.
- `docker compose down -v`, `docker volume rm …` o *Clean / Purge data* en Docker Desktop **borran la
  base de datos de forma irreversible**. No los use sin un respaldo verificado y copiado fuera del servidor.

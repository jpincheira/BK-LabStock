#!/usr/bin/env bash
# Restaura un respaldo de la base de datos (y de los adjuntos, si existe el archivo correspondiente).
# REEMPLAZA TODOS LOS DATOS ACTUALES. Antes de restaurar se genera un respaldo de seguridad.
#
# Uso:  ./scripts/restore.sh backups/labstock-AAAAMMDD-HHMMSS-N.dump
#       ./scripts/restore.sh backups/labstock-AAAAMMDD-HHMMSS-N.dump.enc   (cifrado: requiere BACKUP_PASSPHRASE en .env)
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh

FILE="${1:-}"
if [ -z "$FILE" ] || [ ! -f "$FILE" ]; then
  echo "Uso: $0 <archivo .dump o .dump.enc>"
  echo "Respaldos disponibles:"
  ls -1t backups/*.dump backups/*.dump.enc 2>/dev/null || echo "  (ninguno en ./backups)"
  exit 1
fi

if [ ! -r "$FILE" ]; then
  echo "ERROR: su usuario no puede leer $FILE (los respaldos solo son legibles por su propietario)."
  echo "Ejecute este script con sudo."
  exit 1
fi

if [ -f "$FILE.sha256" ]; then
  EXPECTED=$(cut -d' ' -f1 "$FILE.sha256")
  ACTUAL=$(sha256sum "$FILE" | cut -d' ' -f1)
  if [ "$EXPECTED" != "$ACTUAL" ]; then
    echo "ERROR: la huella SHA-256 no coincide; el archivo está dañado o fue modificado. No se restaura."
    exit 1
  fi
  echo "Integridad verificada (SHA-256)."
else
  echo "ADVERTENCIA: no existe $FILE.sha256; no es posible verificar la integridad del archivo."
fi

# Respaldo cifrado: se descifra con la frase de .env a un archivo temporal (solo legible por el propietario),
# que se elimina al terminar.
TMPFILES=()
cleanup() { for f in "${TMPFILES[@]}"; do rm -f "$f"; done; }
trap cleanup EXIT
decrypt() {  # $1 = archivo .enc; imprime la ruta del archivo descifrado
  local out
  out="$(mktemp "backups/.restaurar-XXXXXX")"
  chmod 600 "$out"
  TMPFILES+=("$out")
  docker compose run --rm --no-deps -T backend python manage.py backup_decrypt - - < "$1" > "$out" \
    || { echo "ERROR: no se pudo descifrar $1 (¿BACKUP_PASSPHRASE en .env es la misma que al respaldar?)." >&2; exit 1; }
  echo "$out"
}
ORIGINAL="$FILE"
if [[ "$FILE" == *.enc ]]; then
  echo "Descifrando el respaldo…"
  FILE="$(decrypt "$FILE")"
fi

docker compose exec -T db pg_restore --list < "$FILE" > /dev/null || { echo "ERROR: el archivo no es un respaldo válido."; exit 1; }

echo
echo "Se reemplazarán TODOS los datos actuales por el contenido de: $ORIGINAL"
if [ "${LABSTOCK_RESTORE_CONFIRM:-}" != "RESTAURAR" ]; then
  read -r -p "Escriba RESTAURAR para continuar: " ANSWER
  [ "$ANSWER" = "RESTAURAR" ] || { echo "Operación cancelada. No se modificó nada."; exit 1; }
fi

echo "1/5 Respaldo de seguridad del estado actual…"
./scripts/backup.sh

echo "2/5 Deteniendo la aplicación (la base de datos sigue en ejecución)…"
docker compose stop web worker backend

echo "3/5 Restaurando la base de datos…"
docker compose exec -T db sh -c 'dropdb --force --if-exists -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose exec -T db sh -c 'pg_restore --no-owner --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$FILE"

BASE="${ORIGINAL%.enc}"
MEDIA="${BASE%.dump}-adjuntos.tar.gz"
if [ ! -f "$MEDIA" ] && [ -f "$MEDIA.enc" ]; then
  MEDIA="$(decrypt "$MEDIA.enc")"
fi
if [ -f "$MEDIA" ]; then
  echo "4/5 Restaurando archivos adjuntos…"
  docker compose run --rm --no-deps -T --user root --entrypoint sh backend -c \
    'find /app/media -mindepth 1 -delete && tar -xzf - -C /app && chown -R labstock /app/media' < "$MEDIA"
else
  echo "4/5 Este respaldo no incluye archivos adjuntos; se conservan los actuales."
fi

echo "5/5 Iniciando la aplicación…"
docker compose up -d
echo "Restauración finalizada. Verifique el acceso y revise el inventario antes de retomar la operación."

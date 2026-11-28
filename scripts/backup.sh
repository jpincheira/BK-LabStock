#!/usr/bin/env bash
# Respaldo manual de la base de datos en ./backups (formato comprimido de pg_dump) con verificación básica.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p backups
FILE="backups/labstock-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$FILE"
# pg_restore --list falla si el archivo está dañado o incompleto.
docker compose exec -T db pg_restore --list < "$FILE" > /dev/null
sha256sum "$FILE" > "$FILE.sha256"
echo "Respaldo creado y verificado: $FILE ($(du -h "$FILE" | cut -f1))"

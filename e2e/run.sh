#!/usr/bin/env bash
# Ejecuta la prueba E2E contra una base de datos temporal (se crea y elimina sola).
# Uso: e2e/run.sh            (recorrido general)
#      e2e/run.sh samples    (módulo de almacenamiento de muestras)
#      e2e/run.sh organization   (organización del laboratorio, versión 1.7.0)
#      e2e/run.sh samples-csv    (importación CSV del extractor 1.8.0, selección gráfica con el mouse 1.9.0)
#      e2e/run.sh about          («Acerca de» 1.7.1 y menú lateral plegable 1.9.0)
# Requisitos: PostgreSQL local accesible con las credenciales de desarrollo, backend/.venv y frontend/node_modules.
set -euo pipefail
cd "$(dirname "$0")/.."
export POSTGRES_DB=labstock_e2e LABSTOCK_ENV=development
PY=backend/.venv/bin/python
PGPASSWORD="${POSTGRES_PASSWORD:-labstock_dev}" psql -h 127.0.0.1 -U "${POSTGRES_USER:-labstock}" -d postgres -qc "DROP DATABASE IF EXISTS labstock_e2e" -c "CREATE DATABASE labstock_e2e"
$PY backend/manage.py migrate -v0
$PY backend/manage.py runserver 127.0.0.1:8010 --noreload >/tmp/labstock-e2e-api.log 2>&1 &
API=$!
(cd frontend && VITE_API_TARGET=http://127.0.0.1:8010 npx vite --port 5183 --strictPort >/tmp/labstock-e2e-web.log 2>&1) &
WEB=$!
trap 'kill $API $WEB 2>/dev/null || true' EXIT
for i in $(seq 1 40); do curl -sf http://127.0.0.1:5183/api/public-info/ >/dev/null && break; sleep 0.5; done
SCRIPT=e2e/smoke.mjs
[ "${1:-}" = "supply" ] && SCRIPT=e2e/supply.mjs
[ "${1:-}" = "samples" ] && SCRIPT=e2e/samples.mjs
[ "${1:-}" = "organization" ] && SCRIPT=e2e/organization.mjs
[ "${1:-}" = "about" ] && SCRIPT=e2e/about.mjs
[ "${1:-}" = "samples-csv" ] && SCRIPT=e2e/samples-csv.mjs
BASE_URL=http://127.0.0.1:5183 SEED_CMD="$PY backend/manage.py seed_demo" node "$SCRIPT"

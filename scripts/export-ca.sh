#!/usr/bin/env bash
# Copia el certificado raíz de la autoridad interna de LabStock (modo LABSTOCK_TLS=internal) a
# certs/labstock-ca.crt, para instalarlo en los computadores clientes (vea docs/05_CONFIGURACION_RED.md).
# El certificado raíz es público: no contiene la clave privada.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
require_docker
[ "$(env_get LABSTOCK_TLS)" = "internal" ] || fail "solo aplica con LABSTOCK_TLS=internal en .env."
mkdir -p certs
docker compose exec -T web cat /data/caddy/pki/authorities/local/root.crt > certs/labstock-ca.crt \
  || fail "aún no existe la autoridad interna. Abra una vez la dirección https del sistema y reintente."
info "Certificado raíz guardado en certs/labstock-ca.crt"
command -v openssl >/dev/null && openssl x509 -in certs/labstock-ca.crt -noout -subject -enddate -fingerprint -sha256

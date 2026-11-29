#!/usr/bin/env bash
# Instalación inicial en Linux (o WSL2). Puede ejecutarse varias veces: no sobrescribe .env ni borra datos.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/lib.sh
require_docker
command -v curl >/dev/null || fail "falta curl (sudo apt install curl)."

rand() { head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(rand 60)|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 32)|" .env
  chmod 600 .env
  echo "Se creó .env con claves aleatorias. Revise DJANGO_ALLOWED_HOSTS si accederá desde otros computadores."
else
  echo "Se conserva el archivo .env existente."
fi

require_env
PORT=$(env_get LABSTOCK_PORT); PORT=${PORT:-8080}
HTTPS_PORT=$(env_get LABSTOCK_HTTPS_PORT); HTTPS_PORT=${HTTPS_PORT:-8443}
if ! docker compose ps --status running 2>/dev/null | grep -q web; then
  for p in "$PORT" "$HTTPS_PORT"; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then
      fail "el puerto $p está ocupado. Cambie LABSTOCK_PORT o LABSTOCK_HTTPS_PORT en .env y vuelva a ejecutar."
    fi
  done
fi
mkdir -p certs

# Carpeta de respaldos: debe poder escribirla el usuario del contenedor (uid 10001).
mkdir -p backups
chown 10001:10001 backups 2>/dev/null || chmod 777 backups

info "Construyendo e iniciando los servicios (la primera vez tarda varios minutos)…"
docker compose up -d --build
info "Esperando a que la aplicación responda…"
wait_backend 300 || fail "la aplicación no respondió. Revise los registros con: docker compose logs backend web"
SITE=$(env_get LABSTOCK_SITE)
if [ "$(env_get LABSTOCK_TLS)" = "internal" ] || [ "$(env_get LABSTOCK_TLS)" = "files" ]; then
  info "LabStock Manager está disponible en ${SITE%%,*}$([ "$HTTPS_PORT" != 443 ] && echo ":$HTTPS_PORT")"
  [ "$(env_get LABSTOCK_TLS)" = "internal" ] && info "Instale en cada computador cliente el certificado raíz: ./scripts/export-ca.sh (vea docs/05_CONFIGURACION_RED.md)."
else
  info "LabStock Manager está disponible en http://localhost:$PORT"
fi
info "Abra esa dirección para crear la cuenta del administrador (no existen credenciales predeterminadas)."

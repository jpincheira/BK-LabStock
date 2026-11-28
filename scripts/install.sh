#!/usr/bin/env bash
# Instalación inicial en Linux (o WSL2). Puede ejecutarse varias veces: no sobrescribe .env ni borra datos.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v docker >/dev/null || { echo "ERROR: Docker no está instalado. Vea https://docs.docker.com/engine/install/"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: falta el complemento Docker Compose v2."; exit 1; }
docker info >/dev/null 2>&1 || { echo "ERROR: el servicio Docker no está en ejecución o su usuario no tiene permiso para usarlo."; exit 1; }

rand() { head -c 96 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^DJANGO_SECRET_KEY=.*|DJANGO_SECRET_KEY=$(rand 60)|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rand 32)|" .env
  chmod 600 .env
  echo "Se creó .env con claves aleatorias. Revise DJANGO_ALLOWED_HOSTS si accederá desde otros computadores."
else
  echo "Se conserva el archivo .env existente."
fi

PORT=$(grep -E '^LABSTOCK_PORT=' .env | cut -d= -f2)
PORT=${PORT:-8080}
if ! docker compose ps --status running 2>/dev/null | grep -q web; then
  if (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
    echo "ERROR: el puerto $PORT está ocupado. Cambie LABSTOCK_PORT en .env y vuelva a ejecutar."
    exit 1
  fi
fi

# Carpeta de respaldos: debe poder escribirla el usuario del contenedor (uid 10001).
mkdir -p backups
chown 10001:10001 backups 2>/dev/null || chmod 777 backups

docker compose up -d --build
echo "Esperando a que la aplicación responda…"
for _ in $(seq 1 60); do
  if curl -sf "http://127.0.0.1:$PORT/api/public-info/" >/dev/null 2>&1; then
    echo "LabStock Manager está disponible en http://localhost:$PORT"
    echo "Abra esa dirección para crear la cuenta del administrador (no existen credenciales predeterminadas)."
    exit 0
  fi
  sleep 2
done
echo "ERROR: la aplicación no respondió. Revise los registros con: docker compose logs backend web"
exit 1

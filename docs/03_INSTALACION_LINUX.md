# 03. Instalación en Linux (Ubuntu Server)

Procedimiento **verificado** en un entorno limpio con Docker. Todos los comandos se ejecutan en la
**terminal de Linux** (o en la terminal de Ubuntu dentro de WSL2), salvo que se indique otra cosa.

## Paso 1. Instalar Docker Engine y Compose

Siga la guía oficial para su distribución: <https://docs.docker.com/engine/install/ubuntu/>. En Ubuntu,
resumida:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"     # luego cierre sesión y vuelva a entrar
```

**Verificar:**

```bash
docker version && docker compose version && docker run --rm hello-world
```

**Resultado esperado:** versiones de cliente y servidor, `Docker Compose version v2…` y «Hello from Docker!».

## Paso 2. Obtener el programa

```bash
sudo mkdir -p /opt/bklab && sudo chown "$USER" /opt/bklab
cd /opt/bklab
git clone https://github.com/jpincheira/bk-labstock.git labstock
cd /opt/bklab/labstock
```

La ruta es un ejemplo; puede usar otra.

## Paso 3. Instalar y arrancar

Desde `/opt/bklab/labstock`:

```bash
./scripts/install.sh
```

**Qué hace:** verifica Docker y curl; si no existe `.env`, lo crea desde `.env.example` con claves
aleatorias y permisos `600`; comprueba que los puertos estén libres; prepara las carpetas `backups`,
`certs` y `logs`; construye las imágenes; inicia los cinco servicios; espera a que el backend esté sano.
Puede ejecutarse de nuevo sin riesgo: no sobrescribe `.env` ni borra datos.

**Resultado esperado:**

```
LabStock Manager está disponible en http://localhost:8080
Abra esa dirección para crear la cuenta del administrador (no existen credenciales predeterminadas).
```

**Verificar:**

```bash
./scripts/healthcheck.sh
```

Debe terminar con «Diagnóstico: sin problemas.» (la advertencia «no hay respaldos» es normal el primer día).

## Qué se crea

| Servicio | Función |
|---|---|
| `db` | PostgreSQL 17. Datos en el volumen `db_data`. |
| `redis` | Cola de tareas. |
| `backend` | API Django; aplica las migraciones al iniciar. |
| `worker` | Tareas programadas: alertas (cada hora) y respaldo diario (`BACKUP_HOUR`). |
| `web` | Caddy: sirve la interfaz, deriva `/api` al backend y gestiona HTTPS. Único servicio con puertos publicados. |

Volúmenes: `db_data` (base de datos), `media_data` (adjuntos), `caddy_data` (autoridad certificadora
interna). **`docker compose down` conserva los volúmenes; `docker compose down -v` los borra para siempre.**

## Operación

Desde la carpeta del programa:

| Acción | Comando |
|---|---|
| Iniciar | `./scripts/start.sh` |
| Detener (conserva los datos) | `./scripts/stop.sh` |
| Diagnóstico | `./scripts/healthcheck.sh` |
| Respaldar ahora | `./scripts/backup.sh` |
| Restaurar | `sudo ./scripts/restore.sh backups/<archivo>.dump` |
| Actualizar | `./scripts/update.sh` |
| Estado de los contenedores | `docker compose ps` |
| Registros | `docker compose logs -f --tail 100 backend web worker` |

## Inicio automático

Docker se inicia con el sistema (`systemctl enable docker`) y los contenedores tienen
`restart: unless-stopped`, así que la aplicación vuelve sola tras reiniciar el servidor, reiniciar Docker
o un corte de luz. Verifíquelo una vez:

```bash
sudo reboot
# al volver:
cd /opt/bklab/labstock && ./scripts/healthcheck.sh
```

Si detuvo la aplicación con `stop.sh`, no arrancará sola hasta ejecutar `start.sh` (así lo define
`unless-stopped`). Para el equipo físico, configure en la BIOS «Restore on AC power loss = Power On» y use un UPS.

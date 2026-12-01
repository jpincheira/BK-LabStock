# Inicio rápido

Para instalar LabStock en 15 minutos sin leer toda la documentación. Necesita un computador con
**Docker** (Linux) o **Docker Desktop** (Windows 11). Si no lo tiene, siga el paso 1 de
[02 Windows](02_INSTALACION_WINDOWS.md) o [03 Linux](03_INSTALACION_LINUX.md).

## Linux (terminal)

```bash
git clone https://github.com/jpincheira/bk-labstock.git labstock
cd labstock
./scripts/install.sh
```

## Windows 11 (PowerShell)

```powershell
cd C:\BKLab
git clone https://github.com/jpincheira/bk-labstock.git LabStock
cd C:\BKLab\LabStock
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

## Después

1. Abra <http://localhost:8080> y complete el asistente: crea la cuenta del administrador (no hay
   contraseñas predeterminadas).
2. Active su verificación en dos pasos (icono de escudo, arriba a la derecha).
3. Cree secciones, ubicaciones y productos, o impórtelos ([07](07_CONFIGURACION_INVENTARIO.md)).
4. Para usarlo desde otros computadores y con HTTPS: [05](05_CONFIGURACION_RED.md).
5. Antes de usar datos reales: [18 Validación](18_VALIDACION_FUNCIONAL.md) y respaldos fuera del servidor ([14](14_RESPALDOS_Y_RESTAURACION.md)).

Comandos diarios: `start`, `stop`, `healthcheck`, `backup` en `scripts/` (`.sh` en Linux, `.ps1` en Windows).

# Inicia LabStock en Windows (Docker Desktop debe estar en ejecución). No borra datos.
#   powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
. "$PSScriptRoot\lib.ps1"
Assert-Docker
Assert-EnvFile
Info "Iniciando servicios…"
if (-not (Invoke-Docker @("compose", "up", "-d"))) { Fail "no fue posible iniciar los servicios (docker compose logs)." }
& docker compose ps

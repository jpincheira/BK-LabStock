# Detiene LabStock en Windows. Los datos (volúmenes Docker) se conservan.
#   powershell -ExecutionPolicy Bypass -File .\scripts\stop.ps1
. "$PSScriptRoot\lib.ps1"
Assert-Docker
Info "Deteniendo servicios (los datos se conservan)…"
if (-not (Invoke-Docker @("compose", "stop"))) { Fail "no fue posible detener los servicios." }
Info "Servicios detenidos."

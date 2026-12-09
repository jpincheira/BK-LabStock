# Respaldo manual en .\backups: base de datos y adjuntos, verificado y con huella SHA-256.
# Es el mismo procedimiento del respaldo automático diario y queda registrado en la aplicación.
#   powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1
. "$PSScriptRoot\lib.ps1"
Assert-Docker
Assert-EnvFile
if (-not (Invoke-Docker @("compose", "exec", "-T", "backend", "python", "manage.py", "backup"))) {
  Fail "el respaldo falló. ¿Está la aplicación en ejecución? (.\scripts\start.ps1)"
}

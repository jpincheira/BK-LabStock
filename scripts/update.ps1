# Actualiza LabStock en Windows sin perder datos ni la configuración institucional.
#   .\scripts\update.ps1             descarga la versión nueva (git pull), respalda, reconstruye y verifica
#   .\scripts\update.ps1 -Local      igual, pero con los archivos ya copiados en esta carpeta (sin git)
#   .\scripts\update.ps1 -Rollback   vuelve al código anterior a la última actualización
# (anteponga: powershell -ExecutionPolicy Bypass -File). Detalle: docs\15_ACTUALIZACIONES.md
param([switch]$Local, [switch]$Rollback)
. "$PSScriptRoot\lib.ps1"
Assert-Docker
Assert-EnvFile
$state = Join-Path $Root "logs\update-previous.txt"
$hasGit = (Test-Path (Join-Path $Root ".git")) -and (Get-Command git -ErrorAction SilentlyContinue)

if ($Rollback) {
  if (-not (Test-Path $state)) { Fail "no hay registro de una actualización anterior ($state)." }
  $prev = Get-Content $state
  if (-not $hasGit) { Fail "la reversión automática requiere git. Copie los archivos de la versión anterior y ejecute .\scripts\update.ps1 -Local" }
  Info "Se volverá al código $($prev[0])."
  if (-not (Confirm-Word "La reversión reconstruye la aplicación con la versión anterior." "REVERTIR")) { Fail "operación cancelada." }
  & git checkout --quiet $prev[0]
  Invoke-Docker @("compose", "build") | Out-Null
  Invoke-Docker @("compose", "up", "-d") | Out-Null
  if (-not (Wait-Backend 240)) {
    Warn "La versión anterior no arranca con la base de datos actual (migraciones de la versión nueva)."
    Fail "restaure el respaldo previo a la actualización: .\scripts\restore.ps1 $($prev[1])"
  }
  Info "Reversión completada (versión $(Get-InstalledVersion)). Si los datos no son compatibles, restaure: .\scripts\restore.ps1 $($prev[1])"
  exit 0
}

Info "Versión instalada: $(Get-InstalledVersion)"
if (-not $Local) {
  if (-not $hasGit) { Fail "esta carpeta no es un repositorio git. Copie la versión nueva sobre ella y ejecute: .\scripts\update.ps1 -Local" }
  if (& git status --porcelain --untracked-files=no) { Fail "hay archivos del programa modificados localmente (git status). Respáldelos o descártelos antes de actualizar." }
  & git fetch --quiet
  $pending = & git log --oneline "HEAD..@{u}"
  if (-not $pending) { Info "Ya tiene la versión más reciente."; exit 0 }
  Info "Cambios disponibles:"; $pending | Select-Object -First 20 | ForEach-Object { Info "  $_" }
  Info "Lea las notas de la versión (docs\CAMBIOS.md) antes de continuar."
}
if (-not (Confirm-Word "Se respaldarán los datos y se actualizará la aplicación." "ACTUALIZAR")) { Fail "operación cancelada." }

Info "1/6 Respaldo previo (verificado con SHA-256)…"
& "$PSScriptRoot\backup.ps1"
$backup = Get-LatestBackup
if (-not $backup) { Fail "no se encontró el respaldo previo; no se actualiza." }
$expected = ((Get-Content "$($backup.FullName).sha256" -TotalCount 1) -split " ")[0].ToLower()
if ($expected -ne (Get-FileHash -Algorithm SHA256 $backup.FullName).Hash.ToLower()) { Fail "el respaldo previo no pudo verificarse; no se actualiza." }
Ok "respaldo: backups\$($backup.Name)"
$commit = "local"; if ($hasGit) { $commit = (& git rev-parse HEAD) }
Set-Content -Path $state -Value @($commit, "backups\$($backup.Name)") -Encoding ASCII

if (-not $Local) { Info "2/6 Descargando la versión nueva…"; & git pull --ff-only --quiet; if ($LASTEXITCODE -ne 0) { Fail "git pull falló." } }
Info "3/6 Construyendo imágenes…"
if (-not (Invoke-Docker @("compose", "build", "--pull"))) { Fail "la construcción falló; la versión anterior sigue funcionando. Revise el mensaje anterior." }
Info "4/6 Reiniciando servicios (las migraciones se aplican al iniciar el backend)…"
Invoke-Docker @("compose", "up", "-d") | Out-Null
Info "5/6 Esperando al backend…"
if (-not (Wait-Backend 300)) {
  & docker compose logs --tail 30 backend
  Fail "actualización fallida. Para volver atrás: .\scripts\update.ps1 -Rollback (y si hace falta .\scripts\restore.ps1 backups\$($backup.Name))"
}
Info "6/6 Verificación…"
if (Invoke-Docker @("compose", "exec", "-T", "backend", "python", "manage.py", "migrate", "--check") -Quiet) { Ok "migraciones aplicadas" } else { Warn "hay migraciones pendientes" }
& "$PSScriptRoot\healthcheck.ps1"
Info "Actualización completada. Versión instalada: $(Get-InstalledVersion)"

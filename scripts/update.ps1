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

# --- 1. Estado actual e identificación del proyecto -------------------------------------------------------------
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$updLog = Join-Path $Root "logs\update-$stamp.log"
try { Start-Transcript -Path $updLog -Append | Out-Null } catch { }
$project = Set-ComposeProjectPin
Info "Carpeta: $Root"
Info "Proyecto Docker: $project (solo se actúa sobre este proyecto; otras aplicaciones no se tocan)"
if (-not (Test-DataVolume)) {
  Fail "no existe el volumen de datos '$($project)_db_data'. Si la instalación usa otro nombre de proyecto, defínalo en .env (COMPOSE_PROJECT_NAME) antes de actualizar; así no se crea una base de datos nueva."
}
Ok "volumen de datos: $($project)_db_data"
& docker compose ps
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

# --- 2. Respaldo verificado ---------------------------------------------------------------------------------------
Info "1/7 Respaldo previo (verificado con SHA-256)…"
& "$PSScriptRoot\backup.ps1"
$backup = Get-LatestBackup
if (-not $backup) { Fail "no se encontró el respaldo previo; no se actualiza." }
$expected = ((Get-Content "$($backup.FullName).sha256" -TotalCount 1) -split " ")[0].ToLower()
if ($expected -ne (Get-FileHash -Algorithm SHA256 $backup.FullName).Hash.ToLower()) { Fail "el respaldo previo no pudo verificarse; no se actualiza." }
if ($backup.Length -lt 1024) { Fail "el respaldo previo es demasiado pequeño ($($backup.Length) bytes); no se actualiza." }
Ok "respaldo: backups\$($backup.Name)"
$commit = "local"; if ($hasGit) { $commit = (& git rev-parse HEAD) }
Set-Content -Path $state -Value @($commit, "backups\$($backup.Name)") -Encoding ASCII

$recovery = "Recuperación: .\scripts\update.ps1 -Rollback (vuelve al código anterior) y, si la base de datos no es compatible, .\scripts\restore.ps1 backups\$($backup.Name)"

# --- 3. Código nuevo ----------------------------------------------------------------------------------------------
if (-not $Local) { Info "2/7 Descargando la versión nueva…"; & git pull --ff-only --quiet; if ($LASTEXITCODE -ne 0) { Fail "git pull falló. La versión anterior sigue funcionando." } }
else { Info "2/7 Usando los archivos copiados en esta carpeta." }

# --- 4. Construcción (la versión anterior sigue en servicio mientras tanto) ---------------------------------------
Info "3/7 Construyendo imágenes de LabStock…"
if (-not (Invoke-Docker @("compose", "build", "--pull"))) { Fail "la construcción falló; la versión anterior sigue funcionando. $recovery" }

# --- 5. Migraciones explícitas ------------------------------------------------------------------------------------
Info "4/7 Aplicando migraciones de base de datos…"
Invoke-Docker @("compose", "stop", "web", "worker", "backend") | Out-Null   # solo servicios de este proyecto
Invoke-Docker @("compose", "up", "-d", "db", "redis") | Out-Null
if (-not (Invoke-Docker @("compose", "run", "--rm", "--no-deps", "backend", "python", "manage.py", "migrate", "--noinput"))) {
  Warn "las migraciones fallaron. No se borró ningún dato."
  Fail $recovery
}
Ok "migraciones aplicadas"

# --- 6. Reinicio solo de LabStock ---------------------------------------------------------------------------------
Info "5/7 Iniciando los servicios de LabStock…"
# «up -d» recrea solo los contenedores de este proyecto con las imágenes nuevas. Nunca se usa «down --volumes».
if (-not (Invoke-Docker @("compose", "up", "-d"))) { Fail "no fue posible iniciar los servicios. $recovery" }
Info "6/7 Esperando al backend…"
if (-not (Wait-Backend 300)) {
  & docker compose logs --tail 30 backend
  Fail "actualización fallida. $recovery"
}

# --- 7. Verificación ----------------------------------------------------------------------------------------------
Info "7/7 Verificación…"
if (Invoke-Docker @("compose", "exec", "-T", "backend", "python", "manage.py", "migrate", "--check") -Quiet) { Ok "sin migraciones pendientes" } else { Warn "hay migraciones pendientes" }
& "$PSScriptRoot\healthcheck.ps1"
Info "Actualización completada. Versión instalada: $(Get-InstalledVersion). Registro: logs\update-$stamp.log"
try { Stop-Transcript | Out-Null } catch { }

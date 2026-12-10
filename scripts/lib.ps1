# Funciones comunes de los scripts de LabStock para Windows (se cargan con ". .\scripts\lib.ps1").
# Compatibles con Windows PowerShell 5.1 y PowerShell 7. Registro en logs\scripts.log.
# "Continue": en Windows PowerShell 5.1, con "Stop" los mensajes normales que docker escribe en stderr
# se convierten en errores. Los fallos se detectan con $LASTEXITCODE.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
New-Item -ItemType Directory -Force -Path (Join-Path $Root "logs") | Out-Null
$LogFile = Join-Path $Root "logs\scripts.log"
$ScriptName = Split-Path -Leaf $MyInvocation.PSCommandPath
if (-not $ScriptName) { $ScriptName = "script" }

function Write-Log([string]$msg) {
  $line = "{0} [{1}] {2}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $ScriptName, $msg
  Add-Content -Path $LogFile -Value $line -Encoding UTF8
}
function Info([string]$msg) { Write-Host $msg; Write-Log "INFO $msg" }
function Ok([string]$msg) { Write-Host "  [OK] $msg" -ForegroundColor Green; Write-Log "OK $msg" }
function Warn([string]$msg) { Write-Host "  [ADVERTENCIA] $msg" -ForegroundColor Yellow; Write-Log "ADVERTENCIA $msg" }
function Fail([string]$msg) { Write-Host "ERROR: $msg" -ForegroundColor Red; Write-Log "ERROR $msg"; exit 1 }

# Ejecuta docker con argumentos y devuelve $true si terminó bien (sin lanzar excepción).
function Invoke-Docker([string[]]$DockerArgs, [switch]$Quiet) {
  if ($Quiet) { & docker @DockerArgs *> $null } else { & docker @DockerArgs }
  return ($LASTEXITCODE -eq 0)
}

function Get-EnvValue([string]$name) {
  $envFile = Join-Path $Root ".env"
  if (-not (Test-Path $envFile)) { return "" }
  $line = Get-Content $envFile | Where-Object { $_ -match "^$name=" } | Select-Object -Last 1
  if ($line) { return $line.Substring($name.Length + 1) } else { return "" }
}

function Assert-Docker {
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail "Docker no está instalado. Instale Docker Desktop (vea docs\02_INSTALACION_WINDOWS.md)." }
  if (-not (Invoke-Docker @("compose", "version") -Quiet)) { Fail "falta Docker Compose v2 (viene incluido en Docker Desktop)." }
  if (-not (Invoke-Docker @("info") -Quiet)) { Fail "Docker Desktop no está en ejecución. Ábralo, espere a que indique 'Engine running' y reintente." }
  Use-ComposeProject | Out-Null
}

# ---------------------------------------------------------------------------------------------------------------
# Proyecto de Docker Compose (1.5.0). Todos los comandos «docker compose» de estos scripts actúan SOLO sobre el
# proyecto de esta carpeta. Se detecta el nombre que ya usa la instalación para no crear una segunda instancia ni
# una base de datos nueva, y nunca se tocan contenedores, volúmenes o redes de otras aplicaciones (p. ej. InvenTree).
function ConvertTo-ProjectName([string]$name) {
  $n = ($name.ToLower() -replace "[^a-z0-9_-]", "")
  return $n.TrimStart("_", "-")
}

function Find-ComposeProject {
  # 1) Variable de entorno o .env  2) contenedores existentes creados desde ESTA carpeta  3) nombre de la carpeta
  if ($env:COMPOSE_PROJECT_NAME) { return @{ Name = $env:COMPOSE_PROJECT_NAME; Source = "variable de entorno" } }
  $fromEnv = Get-EnvValue "COMPOSE_PROJECT_NAME"
  if ($fromEnv) { return @{ Name = $fromEnv.Trim(); Source = ".env" } }
  $rootNorm = [System.IO.Path]::GetFullPath($Root).TrimEnd("\").ToLower()
  $rows = & docker ps -a --filter "label=com.docker.compose.service=backend" --format '{{.Label "com.docker.compose.project"}}|{{.Label "com.docker.compose.project.working_dir"}}' 2>$null
  foreach ($r in $rows) {
    $parts = "$r" -split "\|", 2
    if ($parts.Count -eq 2 -and $parts[1]) {
      try { $wd = [System.IO.Path]::GetFullPath($parts[1]).TrimEnd("\").ToLower() } catch { $wd = $parts[1].ToLower() }
      if ($wd -eq $rootNorm) { return @{ Name = $parts[0]; Source = "contenedores existentes de esta carpeta" } }
    }
  }
  return @{ Name = (ConvertTo-ProjectName (Split-Path -Leaf $Root)); Source = "nombre de la carpeta" }
}

function Use-ComposeProject {
  if ($script:ComposeProject) { return $script:ComposeProject }
  $p = Find-ComposeProject
  if (-not $p.Name) { Fail "no fue posible determinar el nombre del proyecto Docker de LabStock." }
  $env:COMPOSE_PROJECT_NAME = $p.Name
  $script:ComposeProject = $p.Name
  Write-Log "Proyecto Docker Compose: $($p.Name) (origen: $($p.Source))"
  # Si otra carpeta ya usa este nombre de proyecto, se detiene: actuar mezclaría dos instalaciones.
  $rootNorm = [System.IO.Path]::GetFullPath($Root).TrimEnd("\").ToLower()
  $dirs = & docker ps -a --filter "label=com.docker.compose.project=$($p.Name)" --format '{{.Label "com.docker.compose.project.working_dir"}}' 2>$null | Sort-Object -Unique
  foreach ($d in $dirs) {
    if (-not $d) { continue }
    try { $dn = [System.IO.Path]::GetFullPath($d).TrimEnd("\").ToLower() } catch { $dn = "$d".ToLower() }
    if ($dn -ne $rootNorm) { Fail "el proyecto Docker '$($p.Name)' pertenece a otra carpeta ($d). Defina COMPOSE_PROJECT_NAME en .env con el nombre correcto." }
  }
  return $p.Name
}

# Fija el nombre detectado en .env (solo agrega la línea si no existe; no cambia el comportamiento actual).
function Set-ComposeProjectPin {
  $name = Use-ComposeProject
  $envFile = Join-Path $Root ".env"
  if ((Test-Path $envFile) -and -not (Get-EnvValue "COMPOSE_PROJECT_NAME")) {
    Add-Content -Path $envFile -Value "`r`n# Proyecto Docker de esta instalación (detectado por los scripts 1.5.0; no lo cambie)`r`nCOMPOSE_PROJECT_NAME=$name" -Encoding UTF8
    Write-Log "COMPOSE_PROJECT_NAME=$name fijado en .env"
  }
  return $name
}

function Test-DataVolume {
  $name = Use-ComposeProject
  & docker volume inspect "$($name)_db_data" *> $null
  return ($LASTEXITCODE -eq 0)
}

function Assert-EnvFile {
  if (-not (Test-Path (Join-Path $Root ".env"))) { Fail "no existe el archivo .env. Ejecute primero .\scripts\install.ps1" }
  foreach ($v in @("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD")) {
    if (-not (Get-EnvValue $v)) { Fail "la variable $v está vacía en .env." }
  }
}

function Confirm-Word([string]$text, [string]$word) {
  if ($env:LABSTOCK_ASSUME_YES -eq $word) { return $true }
  $answer = Read-Host "$text Escriba $word para continuar"
  return ($answer -ceq $word)
}

function Test-PortBusy([int]$port) {
  $client = New-Object System.Net.Sockets.TcpClient
  try { $client.Connect("127.0.0.1", $port); return $true } catch { return $false } finally { $client.Close() }
}

function Wait-Backend([int]$seconds = 240) {
  $deadline = (Get-Date).AddSeconds($seconds)
  while ((Get-Date) -lt $deadline) {
    $id = (& docker compose ps -q backend 2>$null)
    if ($id) {
      $state = (& docker inspect --format "{{.State.Health.Status}}" $id 2>$null)
      if ($state -eq "healthy") { return $true }
    }
    Start-Sleep -Seconds 3
  }
  return $false
}

function Get-InstalledVersion {
  $v = (& docker compose exec -T backend python -c "import urllib.request,json;print(json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/public-info/'))['version'])" 2>$null)
  if ($LASTEXITCODE -eq 0 -and $v) { return "$v".Trim() } else { return "desconocida" }
}

function Get-LatestBackup {
  return Get-ChildItem -Path (Join-Path $Root "backups") -Filter "*.dump" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
}

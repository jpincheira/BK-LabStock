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

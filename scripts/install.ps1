# Instalación inicial en Windows 11 con Docker Desktop (WSL2). Puede ejecutarse varias veces:
# no sobrescribe .env ni borra datos.
#   Desde la carpeta del programa (p. ej. C:\BKLab\LabStock), en PowerShell:
#   powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
. "$PSScriptRoot\lib.ps1"
Info "== Verificando requisitos"
if ([Environment]::OSVersion.Platform -ne "Win32NT") { Warn "este script es para Windows; en Linux use ./scripts/install.sh" }
Assert-Docker
Ok "Docker en ejecución"

function New-Secret([int]$length) {
  $chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789".ToCharArray()
  $bytes = New-Object byte[] ($length * 2)
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $out = ""
  for ($i = 0; $out.Length -lt $length; $i++) { if ($bytes[$i] -lt 248) { $out += $chars[$bytes[$i] % 62] } }
  return $out
}

$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile)) {
  $content = [IO.File]::ReadAllText((Join-Path $Root ".env.example"))
  $content = $content -replace "(?m)^DJANGO_SECRET_KEY=.*$", ("DJANGO_SECRET_KEY=" + (New-Secret 60))
  $content = $content -replace "(?m)^POSTGRES_PASSWORD=.*$", ("POSTGRES_PASSWORD=" + (New-Secret 32))
  $content = $content -replace "`r`n", "`n"
  # UTF-8 sin BOM y con saltos de línea LF: así lo espera Docker Compose.
  [IO.File]::WriteAllText($envFile, $content, (New-Object System.Text.UTF8Encoding($false)))
  # Solo el usuario actual y los administradores pueden leer .env.
  & icacls $envFile /inheritance:r /grant:r "${env:USERNAME}:(M)" /grant:r "*S-1-5-32-544:(F)" | Out-Null
  Ok "se creó .env con claves aleatorias. Revise DJANGO_ALLOWED_HOSTS si accederá desde otros computadores."
} else {
  Ok "se conserva el archivo .env existente"
}
Assert-EnvFile

$port = Get-EnvValue "LABSTOCK_PORT"; if (-not $port) { $port = "8080" }
$httpsPort = Get-EnvValue "LABSTOCK_HTTPS_PORT"; if (-not $httpsPort) { $httpsPort = "8443" }
$running = (& docker compose ps --status running --services 2>$null) -contains "web"
if (-not $running) {
  foreach ($p in @($port, $httpsPort)) {
    if (Test-PortBusy ([int]$p)) { Fail "el puerto $p está ocupado. Cambie LABSTOCK_PORT o LABSTOCK_HTTPS_PORT en .env y vuelva a ejecutar." }
  }
}
foreach ($d in @("backups", "certs", "logs")) { New-Item -ItemType Directory -Force -Path (Join-Path $Root $d) | Out-Null }

Info "== Construyendo e iniciando los servicios (la primera vez tarda varios minutos)…"
if (-not (Invoke-Docker @("compose", "up", "-d", "--build"))) { Fail "no fue posible construir o iniciar los servicios. Revise el mensaje anterior." }
Info "Esperando a que la aplicación responda…"
if (-not (Wait-Backend 300)) { Fail "la aplicación no respondió. Revise los registros: docker compose logs backend web" }

$tls = Get-EnvValue "LABSTOCK_TLS"
if ($tls -eq "internal" -or $tls -eq "files") {
  $site = ((Get-EnvValue "LABSTOCK_SITE") -split ",")[0].Trim()
  if ($httpsPort -ne "443") { $site = "${site}:$httpsPort" }
  Info "LabStock Manager está disponible en $site"
  if ($tls -eq "internal") { Info "Instale en cada computador cliente el certificado raíz: .\scripts\export-ca.ps1 (vea docs\05_CONFIGURACION_RED.md)." }
} else {
  Info "LabStock Manager está disponible en http://localhost:$port"
}
Info "Abra esa dirección para crear la cuenta del administrador (no existen credenciales predeterminadas)."

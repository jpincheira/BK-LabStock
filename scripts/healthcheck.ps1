# Diagnóstico de LabStock en Windows: Docker, configuración, contenedores, acceso web, disco y respaldos.
# No modifica nada. Termina con código 0 si todo está bien y 1 si hay problemas.
#   powershell -ExecutionPolicy Bypass -File .\scripts\healthcheck.ps1
. "$PSScriptRoot\lib.ps1"
$script:Problems = 0
function Bad([string]$msg) { Write-Host "  [FALLA] $msg" -ForegroundColor Red; Write-Log "FALLA $msg"; $script:Problems++ }

Info "== Docker"
Assert-Docker
Ok ("Docker " + (& docker version --format "{{.Server.Version}}") + " y Compose " + (& docker compose version --short))

Info "== Configuración (.env)"
Assert-EnvFile
Ok ".env presente con claves definidas"
$site = Get-EnvValue "LABSTOCK_SITE"; if (-not $site) { $site = ":80" }
$tls = Get-EnvValue "LABSTOCK_TLS"; if (-not $tls) { $tls = "off" }
$port = Get-EnvValue "LABSTOCK_PORT"; if (-not $port) { $port = "8080" }
$httpsPort = Get-EnvValue "LABSTOCK_HTTPS_PORT"; if (-not $httpsPort) { $httpsPort = "8443" }
switch ($tls) {
  "off" { if ((Get-EnvValue "USE_HTTPS") -eq "true") { Bad "USE_HTTPS=true pero LABSTOCK_TLS=off: el navegador no guardará la sesión por HTTP." } }
  { $_ -in "internal", "files" } {
    if (-not $site.StartsWith("https://")) { Bad "LABSTOCK_TLS=$tls requiere LABSTOCK_SITE=https://<nombre>" }
    if ($tls -eq "files" -and -not ((Test-Path "certs\cert.pem") -and (Test-Path "certs\key.pem"))) { Bad "faltan certs\cert.pem o certs\key.pem" }
    $origins = Get-EnvValue "DJANGO_CSRF_TRUSTED_ORIGINS"
    foreach ($h in ($site -split ",")) {
      $o = $h.Trim(); if ($httpsPort -ne "443") { $o = "${o}:$httpsPort" }
      if (-not $origins.Contains($o)) { Bad "agregue $o a DJANGO_CSRF_TRUSTED_ORIGINS en .env" }
    }
  }
  default { Bad "LABSTOCK_TLS debe ser off, internal o files (valor actual: $tls)" }
}
Ok "modo de acceso: $site (certificados: $tls)"

Info "== Contenedores"
foreach ($svc in @("db", "redis", "backend", "worker", "web")) {
  $id = (& docker compose ps -q $svc 2>$null)
  if (-not $id) { Bad "$svc no existe (ejecute .\scripts\start.ps1)"; continue }
  $st = (& docker inspect --format "{{.State.Status}}" $id)
  $hl = (& docker inspect --format "{{if .State.Health}}{{.State.Health.Status}}{{else}}sin chequeo{{end}}" $id)
  $rs = (& docker inspect --format "{{.RestartCount}}" $id)
  if ($st -ne "running" -or $hl -eq "unhealthy") { Bad "${svc}: $st / $hl (revise: docker compose logs --tail 50 $svc)" } else { Ok "${svc}: $st / $hl, reinicios: $rs" }
}

Info "== Aplicación"
$version = Get-InstalledVersion
if ($version -ne "desconocida") { Ok "backend responde, versión $version" } else { Bad "el backend no responde (docker compose logs --tail 50 backend)" }
if ($tls -eq "off") {
  try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 "http://127.0.0.1:$port/api/public-info/" | Out-Null; Ok "acceso web http://<servidor>:$port" }
  catch { Bad "no responde http://127.0.0.1:$port" }
} else {
  $hostName = (($site -split ",")[0].Trim() -replace "^https://", "") -replace "/.*$", ""
  try {
    Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 "https://${hostName}:$httpsPort/api/public-info/" | Out-Null
    Ok "acceso web https://${hostName}:$httpsPort con certificado válido (confiado por este equipo)"
  } catch {
    Bad "no responde https://${hostName}:$httpsPort con un certificado confiable. ¿Resuelve el nombre (archivo hosts o DNS) y está instalado el certificado raíz (export-ca.ps1)?"
  }
}

Info "== Base de datos"
$size = (& docker compose exec -T db sh -c 'psql -U $POSTGRES_USER -d $POSTGRES_DB -tAc ''select pg_size_pretty(pg_database_size(current_database()))''' 2>$null)
if ($LASTEXITCODE -eq 0 -and $size) { Ok "tamaño de la base de datos: $("$size".Trim())" } else { Bad "no fue posible consultar PostgreSQL" }

Info "== Disco y respaldos"
$drive = (Get-Item $Root).PSDrive
$freeGB = [math]::Round($drive.Free / 1GB, 1)
if ($freeGB -lt 2) { Bad "queda poco espacio en el disco ${drive}: $freeGB GB" } else { Ok "espacio libre en ${drive}: $freeGB GB" }
$last = Get-LatestBackup
if (-not $last) { Warn "no hay respaldos en .\backups" } else {
  $age = [int]((Get-Date) - $last.LastWriteTime).TotalHours
  if ($age -le 26) { Ok "último respaldo: $($last.Name) (hace $age h)" } else { Bad "el último respaldo tiene $age horas: $($last.Name)" }
}

Write-Host ""
if ($script:Problems -eq 0) { Info "Diagnóstico: sin problemas." } else { Info "Diagnóstico: $($script:Problems) problema(s). Vea docs\16_RESOLUCION_DE_PROBLEMAS.md"; exit 1 }

# Restaura un respaldo de la base de datos (y de los adjuntos, si existe el archivo correspondiente).
# REEMPLAZA TODOS LOS DATOS ACTUALES. Antes de restaurar se genera un respaldo de seguridad.
#   powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 backups\labstock-AAAAMMDD-HHMMSS-N.dump
# El archivo debe estar en la carpeta backups (cópielo ahí si viene de un disco externo).
param([string]$File)
. "$PSScriptRoot\lib.ps1"
Assert-Docker
Assert-EnvFile

if (-not $File -or -not (Test-Path $File)) {
  Info "Uso: .\scripts\restore.ps1 backups\<archivo>.dump"
  Info "Respaldos disponibles:"
  Get-ChildItem (Join-Path $Root "backups") -Filter "*.dump" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | ForEach-Object { Info ("  backups\" + $_.Name) }
  exit 1
}
$item = Get-Item $File
if ((Split-Path -Leaf $item.DirectoryName) -ne "backups" -or $item.Directory.Parent.FullName -ne $Root) {
  Fail "copie el respaldo a la carpeta $Root\backups y vuelva a ejecutar (el contenedor solo ve esa carpeta)."
}
$name = $item.Name
$shaFile = "$($item.FullName).sha256"
if (Test-Path $shaFile) {
  $expected = ((Get-Content $shaFile -TotalCount 1) -split " ")[0].ToLower()
  $actual = (Get-FileHash -Algorithm SHA256 $item.FullName).Hash.ToLower()
  if ($expected -ne $actual) { Fail "la huella SHA-256 no coincide; el archivo está dañado o fue modificado. No se restaura." }
  Ok "integridad verificada (SHA-256)"
} else {
  Warn "no existe $name.sha256; no es posible verificar la integridad del archivo."
}

# (Sin comillas dobles dentro de los argumentos: Windows PowerShell 5.1 las altera al llamar a docker.)
# Herramientas de PostgreSQL de la imagen del backend, con la carpeta backups montada en /backups.
$run = @("compose", "run", "--rm", "--no-deps", "-T", "-e", "PGPASSWORD=$(Get-EnvValue 'POSTGRES_PASSWORD')", "backend")
if (-not (Invoke-Docker ($run + @("pg_restore", "--list", "/backups/$name")) -Quiet)) { Fail "el archivo no es un respaldo válido." }

Write-Host ""
Info "Se reemplazarán TODOS los datos actuales por el contenido de: backups\$name"
if (-not (Confirm-Word "" "RESTAURAR")) { Info "Operación cancelada. No se modificó nada."; exit 1 }

Info "1/5 Respaldo de seguridad del estado actual…"
& "$PSScriptRoot\backup.ps1"
if ($LASTEXITCODE -ne 0) { Fail "no se pudo crear el respaldo de seguridad; no se restaura." }

Info "2/5 Deteniendo la aplicación (la base de datos sigue en ejecución)…"
Invoke-Docker @("compose", "stop", "web", "worker", "backend") | Out-Null

Info "3/5 Restaurando la base de datos…"
$ok = Invoke-Docker @("compose", "exec", "-T", "db", "sh", "-c", 'dropdb --force --if-exists -U $POSTGRES_USER $POSTGRES_DB && createdb -U $POSTGRES_USER $POSTGRES_DB')
if ($ok) {
  $ok = Invoke-Docker ($run + @("sh", "-c", "pg_restore --no-owner --exit-on-error -h db -U `$POSTGRES_USER -d `$POSTGRES_DB /backups/$name"))
}
if (-not $ok) {
  Invoke-Docker @("compose", "up", "-d") | Out-Null
  Fail "la restauración falló. Restaure el respaldo de seguridad recién creado (el más reciente en backups)."
}

$media = $name -replace "\.dump$", "-adjuntos.tar.gz"
if (Test-Path (Join-Path $Root "backups\$media")) {
  Info "4/5 Restaurando archivos adjuntos…"
  Invoke-Docker @("compose", "run", "--rm", "--no-deps", "-T", "--user", "root", "--entrypoint", "sh", "backend", "-c",
    "find /app/media -mindepth 1 -delete && tar -xzf /backups/$media -C /app && chown -R labstock /app/media") | Out-Null
} else {
  Info "4/5 Este respaldo no incluye archivos adjuntos; se conservan los actuales."
}

Info "5/5 Iniciando la aplicación…"
Invoke-Docker @("compose", "up", "-d") | Out-Null
Info "Restauración finalizada. Verifique el acceso y revise el inventario antes de retomar la operación."

# Copia el certificado raíz de la autoridad interna (modo LABSTOCK_TLS=internal) a certs\labstock-ca.crt
# e indica cómo instalarlo en los computadores clientes. El certificado raíz es público.
#   powershell -ExecutionPolicy Bypass -File .\scripts\export-ca.ps1
. "$PSScriptRoot\lib.ps1"
Assert-Docker
if ((Get-EnvValue "LABSTOCK_TLS") -ne "internal") { Fail "solo aplica con LABSTOCK_TLS=internal en .env." }
New-Item -ItemType Directory -Force -Path (Join-Path $Root "certs") | Out-Null
$id = (& docker compose ps -q web)
if (-not $id) { Fail "el servicio web no está en ejecución." }
if (-not (Invoke-Docker @("cp", "${id}:/data/caddy/pki/authorities/local/root.crt", "certs/labstock-ca.crt"))) {
  Fail "aún no existe la autoridad interna. Abra una vez la dirección https del sistema y reintente."
}
$cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 (Join-Path $Root "certs\labstock-ca.crt")
Info "Certificado raíz guardado en certs\labstock-ca.crt"
Info ("  Emisor: {0}`n  Vence: {1}`n  Huella SHA-1: {2}" -f $cert.Subject, $cert.NotAfter, $cert.Thumbprint)
Info "Para instalarlo en un computador cliente (PowerShell como administrador):"
Info '  Import-Certificate -FilePath .\labstock-ca.crt -CertStoreLocation Cert:\LocalMachine\Root'

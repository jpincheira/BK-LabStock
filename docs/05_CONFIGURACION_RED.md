# 05. Acceso desde otros computadores y HTTPS

Valores de ejemplo usados en esta guía (adáptelos a su red):

| Dato | Ejemplo |
|---|---|
| IP del servidor | `192.168.1.100` |
| Nombre interno | `inventario.bklab.test` |
| Dirección final | `https://inventario.bklab.test` |

PostgreSQL y Redis nunca quedan expuestos: el único servicio con puertos publicados es `web`.
No publique LabStock en Internet.

## 5.1 Identificar la IP del servidor

- Linux: `ip -4 addr show | grep inet`
- Windows (PowerShell): `Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress, InterfaceAlias`

Asigne una **IP fija** al servidor, o mejor una **reserva DHCP** en el router (por la dirección MAC del
servidor), para que la dirección no cambie.

## 5.2 Acceso por HTTP en la red local (rápido, para comenzar)

1. Edite `.env` en la carpeta del programa (Linux: `nano .env`; Windows: Bloc de notas o VS Code):

   ```
   DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.1.100
   DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:8080,http://192.168.1.100:8080
   ```

2. Aplique: `./scripts/start.sh` (Linux) o `.\scripts\start.ps1` (Windows).
3. Abra el firewall (siguiente sección) y pruebe desde otro computador: `http://192.168.1.100:8080`.

## 5.3 Firewall

**Linux (ufw)**, en la terminal del servidor:

```bash
sudo ufw allow from 192.168.1.0/24 to any port 8080 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 443 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 80 proto tcp
sudo ufw status
```

> Docker publica los puertos por sus propias reglas de iptables, que pueden saltarse ufw. Si el servidor
> está en una red no confiable, restrinja el acceso en el firewall de la red o publique el puerto solo en
> la IP interna (en `docker-compose.yml`: `"192.168.1.100:8443:443"`).

**Windows**, PowerShell (administrador):

```powershell
New-NetFirewallRule -DisplayName "LabStock HTTP" -Direction Inbound -Protocol TCP -LocalPort 8080 -RemoteAddress LocalSubnet -Action Allow
New-NetFirewallRule -DisplayName "LabStock HTTPS" -Direction Inbound -Protocol TCP -LocalPort 443 -RemoteAddress LocalSubnet -Action Allow
```

**Verificar** desde otro computador (PowerShell): `Test-NetConnection 192.168.1.100 -Port 8080`
→ `TcpTestSucceeded : True`.

## 5.4 Nombre interno (DNS)

Opción A, recomendada: en el servidor DNS de la red (router, Active Directory o Pi-hole) cree un
registro **A** `inventario.bklab.test → 192.168.1.100`.

Opción B, sin DNS: agregue en cada computador cliente una línea al archivo *hosts*:

- Windows (Bloc de notas como administrador): `C:\Windows\System32\drivers\etc\hosts`
- Linux/macOS: `/etc/hosts`

```
192.168.1.100   inventario.bklab.test
```

**Verificar:** `ping inventario.bklab.test` debe responder desde `192.168.1.100`.

Use dominios `.test` o el dominio interno de su institución; no invente dominios públicos reales.

## 5.5 Activar HTTPS

El proxy **Caddy** incluido gestiona HTTPS. Hay dos modos.

### Modo A: autoridad certificadora interna (sin comprar certificados)

Caddy crea una autoridad certificadora propia (válida 10 años) y emite y renueva solo el certificado del
sitio. Cada computador cliente debe confiar una vez en el certificado raíz.

1. Edite `.env`:

   ```
   LABSTOCK_SITE=https://inventario.bklab.test, https://192.168.1.100
   LABSTOCK_TLS=internal
   LABSTOCK_DEFAULT_SNI=192.168.1.100
   LABSTOCK_HTTPS_PORT=443
   LABSTOCK_PORT=80
   USE_HTTPS=true
   DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,inventario.bklab.test,192.168.1.100
   DJANGO_CSRF_TRUSTED_ORIGINS=https://inventario.bklab.test,https://192.168.1.100
   ```

   - Incluir la IP en `LABSTOCK_SITE` y en `LABSTOCK_DEFAULT_SNI` permite entrar también por `https://192.168.1.100`.
   - Con `LABSTOCK_HTTPS_PORT=443` la dirección no lleva puerto y `http://inventario.bklab.test`
     redirige solo a HTTPS. Si 443 está ocupado use `8443` y agregue `:8443` a los orígenes de
     `DJANGO_CSRF_TRUSTED_ORIGINS` (p. ej. `https://inventario.bklab.test:8443`).

2. Aplique: `./scripts/install.sh` (o `.\scripts\install.ps1`). Es seguro repetirlo.
3. Exporte el certificado raíz: `./scripts/export-ca.sh` (o `.\scripts\export-ca.ps1`). Queda en
   `certs/labstock-ca.crt`. Este archivo es público (no contiene claves privadas).
4. Instálelo en cada computador cliente:

   - **Windows** (PowerShell como administrador, en la carpeta donde copió el archivo):
     ```powershell
     Import-Certificate -FilePath .\labstock-ca.crt -CertStoreLocation Cert:\LocalMachine\Root
     ```
     O con doble clic → *Instalar certificado* → *Equipo local* → *Colocar en el almacén:
     Entidades de certificación raíz de confianza*. En un dominio de Active Directory puede distribuirse
     por GPO (*Configuración del equipo → Directivas → Configuración de Windows → Configuración de
     seguridad → Directivas de clave pública*).
   - **Ubuntu/Debian**:
     ```bash
     sudo cp labstock-ca.crt /usr/local/share/ca-certificates/labstock-ca.crt && sudo update-ca-certificates
     ```
   - **Firefox** usa su propio almacén: *Ajustes → Privacidad y seguridad → Certificados → Ver
     certificados → Autoridades → Importar*, marcando «Confiar en esta CA para identificar sitios web».

5. Cierre y abra el navegador y entre a `https://inventario.bklab.test`. Debe verse el candado sin advertencias.

### Modo B: certificados de la institución

Si su institución entrega un certificado para `inventario.bklab.test`:

1. Copie el certificado (con la cadena intermedia) como `certs/cert.pem` y la clave privada como
   `certs/key.pem`. Proteja la clave: `chmod 600 certs/key.pem` (Linux).
2. En `.env`: `LABSTOCK_SITE=https://inventario.bklab.test`, `LABSTOCK_TLS=files`, más `USE_HTTPS`,
   `DJANGO_ALLOWED_HOSTS` y `DJANGO_CSRF_TRUSTED_ORIGINS` como en el modo A.
3. Aplique con `install.sh`/`install.ps1`. Renueve los archivos antes de su vencimiento y ejecute
   `docker compose restart web`. `healthcheck.sh` avisa 30 días antes.

### Verificar

```bash
./scripts/healthcheck.sh
```

Debe mostrar `[OK] acceso web https://… con certificado válido`. Desde un cliente Windows:
`Invoke-WebRequest https://inventario.bklab.test/api/public-info/ -UseBasicParsing` debe responder sin error de certificado.

## 5.6 Problemas frecuentes de acceso

| Síntoma | Causa probable | Solución |
|---|---|---|
| Otro PC no carga la página | Firewall o IP equivocada | 5.3; `Test-NetConnection` |
| «Bad Request (400)» | El nombre o IP no está en `DJANGO_ALLOWED_HOSTS` | Agréguelo y ejecute `start` |
| Inicia sesión pero vuelve a pedir usuario / error CSRF 403 | El origen no está en `DJANGO_CSRF_TRUSTED_ORIGINS`, o `USE_HTTPS=true` usando HTTP | Corrija `.env` (incluya el puerto si no es 443) |
| «La conexión no es privada» | El cliente no confía en la autoridad interna | Instale `labstock-ca.crt` (5.5) |
| `ERR_SSL_PROTOCOL_ERROR` al entrar por IP | Falta la IP en `LABSTOCK_SITE` o en `LABSTOCK_DEFAULT_SNI` | Agréguela y reinicie `web` |
| El nombre no resuelve | Falta DNS u hosts | 5.4 |

Más casos en [16_RESOLUCION_DE_PROBLEMAS.md](16_RESOLUCION_DE_PROBLEMAS.md).

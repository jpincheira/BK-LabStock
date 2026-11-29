# 20. Seguridad

## 20.1 Controles implementados

| Control | Cómo |
|---|---|
| Contraseñas | Hash PBKDF2-SHA256 de Django con sal; largo mínimo configurable (10); rechazo de contraseñas comunes, numéricas o parecidas al usuario |
| Verificación en dos pasos | TOTP (RFC 6238) opcional u obligatoria; anti-repetición de códigos; 10 códigos de recuperación de un solo uso guardados como huella SHA-256; restablecimiento solo por administradores y auditado |
| Fuerza bruta | Bloqueo temporal tras `LOGIN_MAX_ATTEMPTS` intentos fallidos (contraseña o código) por usuario e IP |
| Sesiones | Cookie HttpOnly, SameSite=Lax, `Secure` con HTTPS; cierre por inactividad; nueva sesión al ingresar |
| CSRF | Token obligatorio en toda operación de escritura y orígenes confiables explícitos |
| XSS | React escapa todo el contenido; cabeceras `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy` |
| Inyección SQL | Solo consultas parametrizadas del ORM |
| Control de acceso | Roles con permisos granulares; validación en el backend en cada endpoint (lo no declarado se deniega); restricción por sección; protección contra escalada de privilegios |
| Tokens de API | Alcance limitado; solo se guarda la huella; revocables; con vencimiento; sin acceso a administración |
| HTTPS | Caddy con autoridad interna o certificados propios; HSTS con `USE_HTTPS=true` |
| Secretos | `.env` con claves aleatorias generadas al instalar, permisos 600; nunca en el repositorio ni en los registros; sin credenciales predeterminadas |
| Red | Solo el proxy publica puertos; PostgreSQL y Redis en la red interna de Docker |
| Contenedores | El backend se ejecuta como usuario sin privilegios (uid 10001) |
| Auditoría | Accesos, fallos, bloqueos, 2FA, cambios de datos con valor anterior y nuevo, permisos, configuración, exportaciones; inmutable en la aplicación y en PostgreSQL (disparadores) |
| Integridad | Transacciones atómicas, bloqueo de filas, stock nunca negativo (también por restricción de base de datos), idempotencia, libro de movimientos inmutable |
| Respaldos | Diarios, verificados, con huella SHA-256 y permisos 600 |
| Datos de pacientes | No se almacenan datos clínicos identificables de pacientes |

## 20.2 Responsabilidades de la institución

- Mantener el servidor actualizado (sistema operativo y Docker) y con acceso físico restringido.
- Limitar quién puede entrar al servidor: quien ejecuta comandos ahí tiene control total de la aplicación.
- Usar HTTPS en producción y distribuir el certificado raíz solo a equipos del laboratorio.
- No exponer LabStock a Internet. Para acceso remoto use la VPN institucional.
- Proteger `.env`, `certs/key.pem` y los respaldos; cifrar las copias que salen del edificio.
- Exigir verificación en dos pasos al menos a administradores y supervisores.
- Revisar la auditoría y desactivar cuentas de quienes dejan el laboratorio.

## 20.3 Pruebas de seguridad realizadas

Pruebas automáticas del backend (71) que cubren, entre otras: CSRF obligatorio, bloqueo por intentos,
rechazo anónimo de todos los endpoints, permisos por rol y por sección, escalada de privilegios, alcance
de tokens, inmutabilidad de auditoría y movimientos (también por SQL), consumo concurrente sin stock
negativo, verificación en dos pasos (vectores RFC 6238, anti-repetición, códigos de recuperación de un uso,
bloqueo, obligatoriedad, restablecimiento). El recorrido en navegador (53 verificaciones) se ejecuta por
HTTP y por HTTPS. No se ha realizado una prueba de penetración externa: se recomienda antes de un uso a gran escala.

## 20.4 Reporte de incidentes

Ante una sospecha (accesos extraños en auditoría, pérdida de un respaldo, equipo robado):

1. Cambie las contraseñas afectadas y restablezca su verificación en dos pasos.
2. Revoque los tokens de API.
3. Si se comprometió el servidor o `.env`: cambie `DJANGO_SECRET_KEY` (cierra todas las sesiones) y la
   contraseña de PostgreSQL (dentro de la base y en `.env`).
4. Conserve los registros (`docker compose logs > incidente.log`, `logs/scripts.log`) y la auditoría exportada.

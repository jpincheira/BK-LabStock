# 04. Configuración inicial

## 4.1 Asistente de primer inicio

Al abrir la dirección del sistema por primera vez aparece **Configuración inicial**. Complete:

| Campo | Ejemplo | Nota |
|---|---|---|
| Nombre del laboratorio | Laboratorio Clínico BK | Aparece en el encabezado y en los informes |
| Nombre del software | LabStock Manager | Puede cambiarse después |
| Nombre y apellido | Jorge Pérez | Del administrador principal |
| Usuario administrador | jperez | No use «admin» |
| Correo electrónico | jperez@bklab.cl | |
| Contraseña y repetición | (mínimo 10 caracteres) | No puede ser una contraseña común |

Pulse **Crear administrador y comenzar**. El asistente se ejecuta **una sola vez**: después queda desactivado y nadie
puede usarlo para crear otro administrador. No existen usuarios ni contraseñas predeterminados.

### Asistente de puesta en marcha

Al entrar por primera vez como administrador se abre el **asistente de puesta en marcha**, con seis pasos
que pueden omitirse y retomarse después desde los menús:

1. **Institución:** nombre del laboratorio y del software, logotipo, color, idioma (español), moneda
   principal y zona horaria.
2. **Secciones:** las áreas con inventario propio (al menos una).
3. **Correo:** servidor SMTP y envío de prueba (detalle en `10_CONFIGURACION_EMAIL`).
4. **Respaldos:** estado del cifrado y de la copia externa, y un respaldo de prueba.
5. **Datos iniciales:** enlace a la importación masiva o carga de **datos de demostración** (prefijo DEMO-).
6. **Listo:** opción de iniciar el recorrido guiado.

Ubicaciones, categorías, unidades y reglas de inventario se configuran como se describe abajo.
Cada pantalla ofrece un **recorrido guiado** (botón de brújula de la barra superior).

## 4.2 Proteger la cuenta del administrador

1. Pulse el icono de **escudo** junto a su nombre (arriba a la derecha) → **Configurar**.
2. Escanee el código QR con una aplicación de autenticación (Google Authenticator, Microsoft
   Authenticator, FreeOTP, Aegis) e ingrese el código de 6 dígitos.
3. Guarde los 10 **códigos de recuperación** (descárguelos o imprímalos) y pulse **Ya los guardé**.

Detalle en [06_USUARIOS_Y_PERMISOS.md](06_USUARIOS_Y_PERMISOS.md#verificación-en-dos-pasos).

## 4.3 Configuración institucional

Menú **Administración → Configuración**:

| Grupo | Parámetro | Valor inicial | Recomendación |
|---|---|---|---|
| Institución | Nombre del laboratorio y del software, color institucional | El del asistente | Color en formato `#0f766e` |
| Reglas de inventario | Estrategia de rotación | FEFO | FEFO (sale primero lo que vence antes) |
| | Anticipación de alerta de vencimiento | 30 días | Entre 30 y 60 |
| | Ventana anti-duplicados de escaneo | 3 segundos | 3; 0 la desactiva |
| | Descontar automáticamente al escanear | Activo | Desactívelo si prefiere confirmar cada lectura |
| | Retención de respaldos | 30 días | 30 o más; 0 conserva todos |
| Seguridad | Exigir verificación en dos pasos | No | Actívelo cuando todos tengan teléfono; antes active la suya |

Más abajo están **Respaldos** (crear uno ahora, historial) y **Tokens de API** (integraciones).

## 4.4 Orden sugerido para dejar el sistema operativo

1. **Secciones** (Catálogo → Secciones): Hematología, Bioquímica, Microbiología…
2. **Ubicaciones** (Catálogo → Ubicaciones): bodegas, refrigeradores, congeladores, con rango de temperatura.
3. **Categorías, unidades y listas** (Catálogo → Categorías y listas), incluidos los motivos de egreso.
4. **Proveedores** (Abastecimiento → Proveedores).
5. **Productos** (Catálogo → Catálogo de reactivos) o importación masiva.
6. **Usuarios y roles** (Administración → Usuarios y permisos).
7. **Inventario inicial**: ingreso manual o importación del stock.

Cada paso se explica en [07_CONFIGURACION_INVENTARIO.md](07_CONFIGURACION_INVENTARIO.md) y
[06_USUARIOS_Y_PERMISOS.md](06_USUARIOS_Y_PERMISOS.md).

## 4.5 Datos de demostración (solo para pruebas)

Para conocer el sistema con datos de ejemplo **en una instalación de pruebas**, después del asistente:

Terminal de Linux o PowerShell, desde la carpeta del programa:

```bash
docker compose exec backend python manage.py seed_demo
```

Crea secciones, ubicaciones, 7 productos con lotes (uno vencido y uno sin liberar) y movimientos. El
usuario `operador.demo` queda inactivo y sin contraseña. **No cargue datos de demostración en la
instalación de producción**: se mezclarían con los datos reales.

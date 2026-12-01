# 08. Lectores de códigos de barras

## 8.1 Cómo funciona

LabStock no necesita controladores: el lector USB funciona como **teclado** (modo *USB HID Keyboard*).
Al leer, «escribe» el código en el campo activo y envía **Enter**. La pantalla **Operación → Consumos**
mantiene el cursor en el campo de lectura.

Códigos reconocidos, en este orden:

1. **Identificador interno del lote** (el de las etiquetas de LabStock, con QR y Code 128).
2. **GS1-128 o GS1 DataMatrix** del fabricante: GTIN (01), lote (10), vencimiento (17) y serie (21). Con
   GTIN y lote identifica el lote exacto.
3. **Código del producto** (GTIN/EAN del fabricante o código interno): si hay varios lotes, el sistema
   muestra los candidatos ordenados según FEFO/FIFO para elegir.

En **Ingresos → Registrar ingreso** el lector se usa para recibir productos: se reconocen además
EAN-8/13, UPC-A/E, ITF-14, Code 39, códigos con prefijo de simbología (`]C1`, `]d2`, `]Q3`) y formatos
propietarios configurables. Vea [21_RECEPCION_POR_ESCANEO.md](21_RECEPCION_POR_ESCANEO.md).

## 8.2 Configurar el lector

Use el manual del fabricante para leer los códigos de configuración. Lo necesario:

| Ajuste | Valor |
|---|---|
| Interfaz | USB HID Keyboard (a veces «USB KBW» o «Keyboard Emulation») |
| Sufijo | **CR / Enter** |
| Idioma del teclado | El mismo del sistema operativo (p. ej. *Spanish – Latin America*); si no coincide, los guiones y paréntesis salen cambiados |
| Simbologías | Code 128, GS1-128, QR, DataMatrix, EAN-13 |
| GS1 | Transmitir el separador FNC1 como carácter GS (ASCII 29) o, si no es posible, el formato con paréntesis |

- **Honeywell** (Voyager, Xenon, Granit): por defecto ya es USB HID con sufijo CR en la mayoría de los
  modelos. Para DataMatrix necesita un modelo 2D. En el manual: «Keyboard Country» y «Add CR Suffix».
- **Zebra** (DS2208, DS4608, DS8108): use el código «USB HID Keyboard» y «Add Enter Key (Carriage Return/Line Feed)» de la guía rápida; «Country Keyboard Type» para el idioma.
- **Otros**: busque en el manual «HID keyboard», «Terminator / Suffix: CR» y «Keyboard language».

**Lectores serie (puerto COM / RS-232 o USB-serial):** el navegador no puede leer puertos COM. Configure
el lector en modo teclado si lo permite; si no, use un programa de «wedge» de teclado del fabricante
(p. ej. Honeywell/Zebra lo incluyen) que convierta la lectura serie en pulsaciones de teclado. LabStock no
incluye un servicio local para puertos serie.

## 8.3 Verificar la lectura

1. Abra el Bloc de notas y lea un código: debe aparecer completo y saltar de línea.
2. En LabStock → **Consumos**, lea la etiqueta de un lote: aparece la confirmación verde y un sonido.

## 8.4 Opciones de la pantalla de consumo

En **Configuración → Reglas de inventario**:

- **Descontar automáticamente al escanear**: si el código identifica un solo lote, se descuenta 1 unidad
  de inmediato. Desactívelo para revisar antes de confirmar. También puede cambiarse en la misma
  pantalla de Consumos para la sesión.
- **Ventana anti-duplicados (segundos)**: si el mismo código se lee dos veces dentro de ese lapso, se pide
  confirmación antes de descontar de nuevo. 0 la desactiva.
- **Estrategia de rotación (FEFO/FIFO)**: si existe otro lote que debería usarse antes, se muestra una
  advertencia. Solo quien tiene `consumption.fefo_override` puede continuar, con justificación.

Sonidos: un tono agudo confirma; uno grave indica error o advertencia. El navegador debe tener el sonido
permitido para el sitio. Los errores se muestran además en rojo, con texto.

Bloqueos automáticos: lotes vencidos (según vencimiento efectivo tras apertura), en cuarentena, rechazados
o retirados, y stock insuficiente. El stock nunca queda negativo.

## 8.5 Códigos internos y etiquetas

Cada lote recibe un identificador interno al ingresar. Imprima su etiqueta desde **Lotes y vencimientos**
(vea [09_IMPRESION_ETIQUETAS.md](09_IMPRESION_ETIQUETAS.md)) y péguela en el envase: así cada lectura
identifica el lote exacto aunque el fabricante no use GS1.

## 8.6 Prueba de consumo recomendada

1. Ingrese un lote de prueba con 3 unidades.
2. En Consumos, lea su etiqueta: queda en 2, aparece en la lista de la sesión y en Movimientos.
3. Léala dos veces seguidas: debe pedir confirmación de duplicado.
4. Revierta los movimientos de prueba desde **Movimientos** (con justificación).

# 09. Impresión de etiquetas

LabStock genera las etiquetas como **PDF** (con QR y Code 128 del identificador del lote o de la
ubicación, nombre del producto, lote y vencimiento). Cualquier impresora que imprima PDF sirve: no se
necesitan controladores especiales.

## 9.1 Generar etiquetas

- **De lotes:** Operación → Lotes y vencimientos → marque los lotes → **Etiquetas (n)**.
- **De ubicaciones:** aún no hay botón en la interfaz; se obtienen con la dirección
  `/api/labels/?locations=<id1>,<id2>&width=50&height=25` estando con sesión iniciada.

Opciones del diálogo:

| Opción | Rango | Uso |
|---|---|---|
| Ancho × alto (mm) | 20–150 × 12–150 | Tamaño de la etiqueta. Típicos: 50×25, 40×30, 60×40 |
| Copias por etiqueta | 1–50 | Una por envase |
| Hoja A4 | sí/no | No: una etiqueta por página (impresoras térmicas). Sí: varias por hoja A4 (impresoras de oficina con hojas de etiquetas) |

Máximo 500 etiquetas por PDF. Cada impresión queda en auditoría.

## 9.2 Impresora térmica (Zebra, Brother QL, TSC, Godex…)

1. Instale el controlador del fabricante en el computador que imprime (Windows: el instalador del
   fabricante; Zebra: «ZDesigner»).
2. En las preferencias de la impresora defina el **tamaño de papel** igual al de la etiqueta (p. ej.
   50 × 25 mm), la orientación y el tipo de medio (etiqueta con separación / gap).
3. En LabStock genere el PDF con el mismo tamaño y sin hoja A4.
4. Ábralo e imprima con **Tamaño real / 100 %** (no «Ajustar a la página»).

Impresoras USB o de red funcionan igual: lo que cambia es cómo se instalan en el sistema operativo
(para red, agréguela por su IP desde *Configuración → Impresoras*).

Resolución: 203 dpi es suficiente para los QR de LabStock; con etiquetas menores de 30 mm de alto
prefiera 300 dpi.

## 9.3 Impresora convencional (hojas A4 de etiquetas)

Genere con **Hoja A4** marcado e imprima al 100 %, sin márgenes adicionales del navegador.

## 9.4 Impresión de prueba y alineación

1. Genere una sola etiqueta de prueba.
2. Imprima y verifique: el QR completo dentro de la etiqueta y legible con el lector (lea el QR en
   **Consumos** con el descuento automático desactivado para no consumir).
3. Si sale desplazada: revise el tamaño de papel del controlador, la calibración de la impresora
   térmica (Zebra: mantener presionado *Feed* hasta dos parpadeos) y que la escala sea 100 %.
4. Si salen dos etiquetas por cada una o una en blanco: el tamaño de papel del controlador no coincide
   con la etiqueta, o falta calibrar el sensor de separación.

## 9.5 Plantillas de etiqueta

Catálogo → Categorías y listas → **Plantillas de etiqueta**: tamaño en milímetros, hoja A4 o rollo
térmico, QR y/o código de barras lineal, tamaño de letra, texto superior (p. ej. el nombre del
laboratorio) y los datos impresos, en el orden elegido. Además de los datos del lote (vencimiento,
referencia, proveedor, estado…) pueden imprimirse los **campos personalizados** marcados «En etiquetas»
(11.2). La plantilla predeterminada se propone al imprimir; puede elegirse otra en el diálogo.

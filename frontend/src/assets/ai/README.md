# Iconos de asistentes de IA para «Acerca de»

Esta carpeta está vacía a propósito. Los logotipos de ChatGPT y Claude son marcas registradas de OpenAI y
Anthropic; el repositorio no los incluye y la ventana «Acerca de» muestra los nombres como texto.

Para mostrar los iconos, copie aquí un SVG **que tenga autorización para usar**, con el nombre del asistente en
minúsculas:

- `chatgpt.svg`
- `claude.svg`

Se incrustan al compilar el frontend (`npm run build`), sin depender de servicios externos, y se dibujan a 22 px
junto al nombre. Un SVG con `fill="currentColor"` toma el color del texto y se adapta a los modos claro y oscuro;
un SVG con color propio (por ejemplo, el de Claude) lo conserva.

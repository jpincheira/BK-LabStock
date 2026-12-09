"""BK-LabStock Manager — Server Tray: aplicación residente en la bandeja de Windows (1.5.0).

Administra exclusivamente el proyecto Docker Compose de BK-LabStock. Nunca detiene Docker Desktop, ni toca
contenedores, imágenes, volúmenes o redes de otras aplicaciones (p. ej. InvenTree), ni ejecuta limpiezas
globales de Docker. La lógica sin interfaz está en `core` (probada sin Docker); la interfaz Qt en `app`."""

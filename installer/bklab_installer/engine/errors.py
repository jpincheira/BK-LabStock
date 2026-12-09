"""Errores con código, componente, causa probable y solución recomendada (sección 24)."""


class EngineError(Exception):
    def __init__(self, code, message, *, component="", cause="", solution="", detail="", safe_to_continue=False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.component = component
        self.cause = cause
        self.solution = solution
        self.detail = detail
        self.safe_to_continue = safe_to_continue

    def as_dict(self):
        return {"code": self.code, "message": self.message, "component": self.component, "cause": self.cause,
                "solution": self.solution, "detail": self.detail[-4000:], "safe_to_continue": self.safe_to_continue}


class Cancelled(EngineError):
    def __init__(self, message="Operación cancelada por el usuario."):
        super().__init__("BKL-000", message, component="Instalador")


# Catálogo de códigos (se documenta en docs/instalador/02_MANUAL_TECNICO.md).
CATALOG = {
    "BKL-000": "Operación cancelada.",
    "BKL-100": "Sistema operativo no compatible.",
    "BKL-101": "Faltan permisos de administrador.",
    "BKL-102": "Memoria o disco insuficientes.",
    "BKL-103": "Virtualización deshabilitada (Windows).",
    "BKL-110": "Docker no está instalado o no responde.",
    "BKL-111": "Docker Compose v2 ausente o muy antiguo.",
    "BKL-112": "No se pudo instalar una dependencia.",
    "BKL-113": "Se requiere reiniciar el equipo.",
    "BKL-120": "Puerto ocupado.",
    "BKL-121": "Sin conexión a Internet para descargar componentes.",
    "BKL-130": "Ruta de instalación no válida.",
    "BKL-131": "Datos de configuración no válidos.",
    "BKL-200": "Falló la construcción o carga de imágenes.",
    "BKL-201": "Los servicios no iniciaron.",
    "BKL-202": "El backend no respondió a tiempo.",
    "BKL-203": "Migraciones pendientes o fallidas.",
    "BKL-204": "No se pudo crear el administrador.",
    "BKL-210": "La verificación posterior encontró fallas.",
    "BKL-300": "Falló el respaldo.",
    "BKL-301": "El respaldo no superó la verificación de integridad.",
    "BKL-302": "Falló la restauración.",
    "BKL-310": "No se pudo descargar la actualización.",
    "BKL-311": "La actualización no superó la verificación de integridad u origen.",
    "BKL-312": "La actualización falló y se revirtió.",
    "BKL-313": "La actualización falló y la reversión también; ver registro.",
    "BKL-320": "Reseteo rechazado (dependencias, política o autenticación).",
    "BKL-330": "Instancia no encontrada.",
    "BKL-340": "Falló la desinstalación.",
    "BKL-900": "Error inesperado.",
}

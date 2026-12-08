"""Progreso basado en tareas realmente ejecutadas (nunca en tiempo simulado).

Cada operación declara su lista de pasos; la barra avanza solo cuando un paso termina. Los eventos se
envían a un receptor (la interfaz gráfica o la salida JSON de la línea de comandos)."""
import json
import sys
import time

from . import log


class Progress:
    def __init__(self, title, steps, sink=None):
        self.title = title
        self.steps = list(steps)  # [(clave, descripción)]
        self.sink = sink or (lambda event: None)
        self.done = 0
        self.current = None
        self.started = time.time()
        self.emit("start", title=title, steps=[{"key": k, "label": l} for k, l in self.steps])

    def emit(self, kind, **data):
        event = {"event": kind, **data}
        try:
            self.sink(event)
        except Exception:
            pass

    def step(self, key):
        labels = dict(self.steps)
        self.current = key
        index = [k for k, _ in self.steps].index(key)
        log.info(f"== [{index + 1}/{len(self.steps)}] {labels[key]}")
        self.emit("step", key=key, label=labels[key], index=index, total=len(self.steps),
                  percent=round(100 * self.done / max(1, len(self.steps))))

    def step_done(self, key, detail=""):
        self.done += 1
        log.info(f"   listo: {dict(self.steps)[key]} {detail}".rstrip())
        self.emit("step_done", key=key, detail=detail, percent=round(100 * self.done / max(1, len(self.steps))))

    def skip(self, key, reason):
        self.done += 1
        log.info(f"   omitido: {dict(self.steps)[key]} ({reason})")
        self.emit("step_skipped", key=key, detail=reason, percent=round(100 * self.done / max(1, len(self.steps))))

    def line(self, text):
        self.emit("log", line=text)

    def message(self, text, level="info"):
        getattr(log, "warn" if level == "warning" else "info")(text)
        self.emit("message", text=text, level=level)

    def finish(self, ok=True, result=None):
        self.emit("finish", ok=ok, result=result or {}, seconds=round(time.time() - self.started))


def json_sink(event):
    # Solo ASCII (los acentos van como \uXXXX): así la interfaz lee bien los eventos aunque la consola de
    # Windows use otra codificación (cp1252/cp850).
    sys.stdout.write(json.dumps(event, ensure_ascii=True, default=str) + "\n")
    sys.stdout.flush()


class Journal:
    """Diario de una operación en curso: permite reanudar tras una interrupción o un reinicio."""

    def __init__(self, inst, operation):
        self.inst = inst
        self.operation = operation

    @property
    def path(self):
        return self.inst.config_dir / "operation.json"

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if data.get("operation") == self.operation else {}
        except (OSError, ValueError):
            return {}

    def begin(self, **context):
        from .instance import now_iso, write_json

        data = self.load()
        if data.get("status") != "running":
            data = {"operation": self.operation, "started": now_iso(), "done": [], **context}
        data["status"] = "running"
        write_json(self.path, data)
        return data

    def mark(self, key):
        from .instance import write_json

        data = self.load()
        if key not in data.setdefault("done", []):
            data["done"].append(key)
        write_json(self.path, data)

    def is_done(self, key):
        return key in self.load().get("done", [])

    def update(self, **fields):
        from .instance import write_json

        data = self.load()
        data.update(fields)
        write_json(self.path, data)

    def end(self, status):
        from .instance import now_iso, write_json

        data = self.load()
        data.update(status=status, finished=now_iso())
        write_json(self.path, data)

    @staticmethod
    def pending(inst):
        try:
            data = json.loads((inst.config_dir / "operation.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if data.get("status") in ("running", "failed") else None

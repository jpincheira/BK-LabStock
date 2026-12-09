"""Registro técnico de operaciones. Nunca escribe contraseñas: todo pasa por redact()."""
import datetime
import os
import re
import threading

_lock = threading.Lock()
_files = []
_secrets = set()
_listeners = []

SECRET_KEYS = re.compile(r"(SECRET|PASSWORD|PASSPHRASE|TOKEN|_KEY)\b", re.I)


def add_secret(value):
    if value and len(str(value)) >= 6:
        _secrets.add(str(value))


def redact(text):
    text = str(text)
    for s in sorted(_secrets, key=len, reverse=True):
        text = text.replace(s, "********")
    # Asignaciones del estilo CLAVE=valor con nombres sensibles.
    text = re.sub(r"(\b[A-Z0-9_]*(?:SECRET|PASSWORD|PASSPHRASE|TOKEN)[A-Z0-9_]*\s*[=:]\s*)(\S+)", r"\1********", text)
    text = re.sub(r'("(?:password|passphrase|token|secret)"\s*:\s*)"[^"]*"', r'\1"********"', text, flags=re.I)
    return text


def open_file(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with _lock:
        if path not in _files:
            _files.append(path)


def add_listener(fn):
    _listeners.append(fn)


def _write(level, msg):
    msg = redact(msg)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"{stamp} [{level}] {msg}\n"
    with _lock:
        for path in _files:
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(line)
            except OSError:
                pass
    for fn in _listeners:
        try:
            fn(level, msg)
        except Exception:
            pass


def debug(msg):
    _write("DEBUG", msg)


def info(msg):
    _write("INFO", msg)


def warn(msg):
    _write("ADVERTENCIA", msg)


def error(msg):
    _write("ERROR", msg)

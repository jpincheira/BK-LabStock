"""Ejecución de comandos con registro técnico y ocultamiento de secretos."""
import os
import subprocess
import sys
import threading

from . import log
from .errors import Cancelled, EngineError

_cancel = threading.Event()


def request_cancel():
    _cancel.set()


def reset_cancel():
    _cancel.clear()


def check_cancel():
    if _cancel.is_set():
        raise Cancelled()


def decode_console(raw):
    """Texto de un programa de consola. En Windows puede venir en UTF-16 (wsl.exe), UTF-8 o en la página
    de códigos OEM (dism, schtasks); se detecta por el contenido."""
    if not raw:
        return ""
    if raw.count(b"\x00") > len(raw) // 4:
        return raw.decode("utf-16-le", errors="replace").lstrip("\ufeff")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        if sys.platform == "win32":
            try:
                import ctypes

                return raw.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", errors="replace")
            except (LookupError, OSError, AttributeError):
                pass
        return raw.decode("utf-8", errors="replace")


def _creationflags():
    if sys.platform == "win32":
        return 0x08000000  # CREATE_NO_WINDOW: sin ventanas de consola emergentes
    return 0


def run(cmd, *, cwd=None, env=None, input=None, timeout=None, check=True, on_line=None, code="BKL-900",
        component="", message=None, solution=""):
    """Ejecuta `cmd` (lista). Si `on_line` se indica, transmite la salida línea a línea (progreso real).

    Devuelve (código, salida combinada). Lanza EngineError si check=True y el código no es 0."""
    check_cancel()
    shown = " ".join(str(c) for c in cmd)
    log.debug(f"$ {shown}" + (f"   (en {cwd})" if cwd else ""))
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    try:
        proc = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=full_env,
                                stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=_creationflags())
    except FileNotFoundError as exc:
        if not check:
            return 127, str(exc)
        raise EngineError(code, message or f"No se encontró el programa «{cmd[0]}».", component=component,
                          cause="El componente no está instalado o no está en la ruta del sistema.",
                          solution=solution or "Ejecute «Reparar instalación» o reinstale el componente.")
    if input is not None:
        try:
            proc.stdin.write(input if isinstance(input, bytes) else input.encode("utf-8"))
            proc.stdin.close()
        except BrokenPipeError:
            pass
    lines = []
    reader_done = threading.Event()

    def reader():
        for raw in iter(proc.stdout.readline, b""):
            line = decode_console(raw).rstrip("\r\n")
            lines.append(line)
            log.debug("  " + log.redact(line))
            if on_line:
                on_line(log.redact(line))
        reader_done.set()

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        while True:
            try:
                proc.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if _cancel.is_set():
                    proc.terminate()
                    raise Cancelled()
                if timeout is not None:
                    timeout -= 0.5
                    if timeout <= 0:
                        proc.kill()
                        raise EngineError(code, message or f"El comando tardó demasiado: {cmd[0]}", component=component,
                                          cause="El proceso no terminó en el tiempo previsto.",
                                          solution=solution or "Reintente; si persiste, revise el registro técnico.")
    finally:
        reader_done.wait(5)
    out = "\n".join(lines)
    if check and proc.returncode != 0:
        raise EngineError(code, message or f"Falló el comando {cmd[0]} (código {proc.returncode}).",
                          component=component, cause="El comando terminó con error.", solution=solution,
                          detail=log.redact(out))
    return proc.returncode, out


def output(cmd, **kw):
    """Salida estándar de un comando breve, o '' si falla (para detecciones)."""
    kw.setdefault("check", False)
    kw.setdefault("timeout", 30)
    try:
        rc, out = run(cmd, **kw)
    except EngineError:
        return ""
    return out.strip() if rc == 0 else ""


def powershell(script, **kw):
    """Ejecuta un fragmento de PowerShell (solo Windows) sin perfil y sin cambiar la política del sistema."""
    return run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script], **kw)


def run_binary(cmd, *, stdout_path=None, stdin_path=None, timeout=7200, code="BKL-900", component="", message=None):
    """Ejecuta un comando con entrada/salida binaria desde/hacia archivos (volcados, tar)."""
    check_cancel()
    log.debug("$ " + " ".join(str(c) for c in cmd) + (f" > {stdout_path}" if stdout_path else "") +
              (f" < {stdin_path}" if stdin_path else ""))
    fin = open(stdin_path, "rb") if stdin_path else subprocess.DEVNULL
    fout = open(stdout_path, "wb") if stdout_path else subprocess.PIPE
    try:
        p = subprocess.run([str(c) for c in cmd], stdin=fin, stdout=fout, stderr=subprocess.PIPE, timeout=timeout,
                           creationflags=_creationflags())
    except subprocess.TimeoutExpired:
        raise EngineError(code, message or "La operación tardó demasiado.", component=component)
    finally:
        if stdin_path:
            fin.close()
        if stdout_path:
            fout.close()
    err = p.stderr.decode("utf-8", errors="replace")
    if err.strip():
        log.debug("  " + log.redact(err.strip()[-2000:]))
    if p.returncode != 0:
        raise EngineError(code, message or f"Falló {cmd[0]} (código {p.returncode}).", component=component,
                          detail=log.redact(err))
    return p.stdout if not stdout_path else b""

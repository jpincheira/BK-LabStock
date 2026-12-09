"""Ejecuta el motor como proceso aparte y entrega sus eventos JSON a la interfaz.

En Linux, las operaciones que modifican el sistema se ejecutan con pkexec (ventana de autenticación del
sistema; con la política de BK-LabStock la autorización se recuerda unos minutos). En Windows el Manager
ya se ejecuta como administrador (manifiesto del ejecutable)."""
import json
import os
import shutil
import sys

from PySide6.QtCore import QObject, QProcess, Signal

from ..engine import system
from ..engine.paths import IS_LINUX, frozen

READ_ONLY = {"detect", "list", "backups", "update-check", "verify-backup"}


def engine_command(args, privileged):
    if frozen():
        exe_dir = os.path.dirname(sys.executable)
        name = "bk-labstock-engine.exe" if sys.platform == "win32" else "bk-labstock-engine"
        base = [os.path.join(exe_dir, name)]
    else:
        base = [sys.executable, "-m", "bklab_installer", "engine"]
    if privileged and IS_LINUX and not system.is_admin() and shutil.which("pkexec"):
        return ["pkexec"] + base + list(args)
    return base + list(args)


class EngineRunner(QObject):
    event = Signal(dict)
    finished = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self._buf = b""
        self._result = None

    def start(self, args, params=None, privileged=None):
        if privileged is None:
            privileged = args[0] not in READ_ONLY
        cmd = engine_command(["--json"] + (["--stdin"] if params is not None else []) + list(args), privileged)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        if not frozen():
            env = self.proc.processEnvironment()
            from PySide6.QtCore import QProcessEnvironment

            env = QProcessEnvironment.systemEnvironment()
            pkg_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            env.insert("PYTHONPATH", pkg_root)
            self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._done)
        self._buf, self._result = b"", None
        self.proc.start(cmd[0], cmd[1:])
        if params is not None:
            self.proc.write(json.dumps(params).encode("utf-8"))
        self.proc.closeWriteChannel()

    def _read(self):
        self._buf += bytes(self.proc.readAllStandardOutput())
        while b"\n" in self._buf:
            line, self._buf = self._buf.split(b"\n", 1)
            try:
                ev = json.loads(line.decode("utf-8"))
            except ValueError:
                continue
            if ev.get("event") == "result":
                self._result = ev
            else:
                self.event.emit(ev)

    def _done(self, code, _status):
        self._read()
        if self._result is None:
            err = bytes(self.proc.readAllStandardError()).decode("utf-8", errors="replace")
            msg = "Se canceló la solicitud de permisos de administrador." if code in (126, 127) and "pkexec" in \
                (self.proc.program() or "") else "El motor terminó sin entregar un resultado."
            self._result = {"ok": False, "error": {"code": "BKL-101" if code in (126, 127) else "BKL-900",
                                                   "message": msg, "component": "Motor", "cause": "",
                                                   "solution": "Reintente.", "detail": err[-3000:]}}
        self.finished.emit(self._result)

    def cancel(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.proc.terminate()
            if not self.proc.waitForFinished(5000):
                self.proc.kill()

    def running(self):
        return self.proc is not None and self.proc.state() != QProcess.NotRunning

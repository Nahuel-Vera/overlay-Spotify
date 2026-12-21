"""probar.py <OverlayApps.exe>: comprueba que abra y cierre bien antes de publicarlo.

Usa una configuración vacía, aparte de la real. No puede haber otra copia abierta.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from ventana import (  # noqa: E402
    CLASE_MENSAJES, WM_CLOSE, FindWindowEx, PostMessage, esta_en_marcha,
)


def probar(exe):
    if FindWindowEx(None, None, CLASE_MENSAJES, None):
        return "ya hay una copia abierta"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as datos:
        proceso = subprocess.Popen([exe], env=dict(os.environ, LOCALAPPDATA=datos))
        try:
            limite = time.monotonic() + 60
            while not esta_en_marcha():
                if proceso.poll() is not None:
                    return f"se cerró solo, con código {proceso.returncode}"
                if time.monotonic() > limite:
                    return "no terminó de arrancar"
                time.sleep(0.1)
            time.sleep(5)  # para que llegue a buscar música y a dibujarla
            PostMessage(FindWindowEx(None, None, CLASE_MENSAJES, None), WM_CLOSE, 0, 0)
            codigo = proceso.wait(20)
            if codigo:
                return f"cerró con código {codigo}"
        except subprocess.TimeoutExpired:
            return "no se cerró"
        finally:
            if proceso.poll() is None:
                subprocess.run(["taskkill", "/PID", str(proceso.pid), "/T", "/F"])
        errores = Path(datos, "OverlayApps", "errores.log")
        return errores.read_text("utf-8") if errores.exists() else None


if __name__ == "__main__":
    problema = probar(sys.argv[1])
    if problema:
        sys.exit(f"Falló: {problema}")
    print("Abre y cierra bien.")

"""Iniciar con Spotify: el programa se abre oculto al entrar a Windows y espera a Spotify.

Sin permisos de administrador, Windows no avisa cuándo se abre otro programa: por
eso queda andando oculto desde que empieza la sesión. Es una app de inicio más, así
que se activa o desactiva igual desde el menú o desde el Administrador de tareas, y
cada lado ve lo que se cambió en el otro.
"""

import struct
import subprocess
import sys
import time
import winreg
from pathlib import Path

from ventana import anotar_error

ARGUMENTO = "--con-spotify"  # arranca oculto: lo muestra la llegada de Spotify
NOMBRE = "Overlay Apps"
CLAVE = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Lo que se desactiva desde el Administrador de tareas: 12 bytes por app. El primero
# es 2 si está activada o 3 si no; después, desde cuándo, como FILETIME.
APROBADAS = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
ACTIVADA = bytes([2]) + bytes(11)


def _desactivada():
    # FILETIME: centenas de nanosegundos desde 1601.
    return struct.pack("<IQ", 3, int((time.time() + 11644473600) * 10**7))


def _comando():
    if getattr(sys, "frozen", False):  # el .exe
        programa = [sys.executable]
    else:  # desde el código: con pythonw, para que no aparezca una consola
        python = Path(sys.executable).with_name("pythonw.exe")
        programa = [str(python if python.exists() else sys.executable),
                    str(Path(__file__).with_name("main.py"))]
    return subprocess.list2cmdline([*programa, ARGUMENTO])


def _programa(comando):
    """El .exe de un comando como los que arma _comando()."""
    if comando.startswith('"'):
        return comando[1:].partition('"')[0]
    return comando.partition(" ")[0]


def _leer(clave, nombre):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, clave) as abierta:
            return winreg.QueryValueEx(abierta, nombre)[0]
    except OSError:
        return None


def _escribir(clave, nombre, tipo, valor):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, clave) as abierta:
        winreg.SetValueEx(abierta, nombre, 0, tipo, valor)


def activado():
    if not _leer(CLAVE, NOMBRE):
        return False
    aprobada = _leer(APROBADAS, NOMBRE)
    return not (isinstance(aprobada, bytes) and aprobada and aprobada[0] & 1)


def activar(activo):
    """Lo activa o lo desactiva como lo haría el Administrador de tareas. Devuelve cómo quedó."""
    try:
        if activo:
            _escribir(CLAVE, NOMBRE, winreg.REG_SZ, _comando())
            _escribir(APROBADAS, NOMBRE, winreg.REG_BINARY, ACTIVADA)
        elif _leer(CLAVE, NOMBRE):
            # Desactivada y no borrada: así sigue en la lista y se puede volver a activar ahí.
            _escribir(APROBADAS, NOMBRE, winreg.REG_BINARY, _desactivada())
    except OSError:
        anotar_error(*sys.exc_info())
    return activado()


def renovar():
    """Si el .exe cambió de carpeta, que Windows lo busque ahí. No lo activa ni desactiva.

    Solo si el anotado ya no existe: abrir otra copia, como una de prueba, no le cambia
    a Windows cuál abre al empezar.
    """
    anotado = _leer(CLAVE, NOMBRE)
    if getattr(sys, "frozen", False) and anotado and not Path(_programa(anotado)).exists():
        try:
            _escribir(CLAVE, NOMBRE, winreg.REG_SZ, _comando())
        except OSError:
            anotar_error(*sys.exc_info())

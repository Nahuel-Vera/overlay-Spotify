"""Volumen propio de Spotify, el de su deslizador.

Es otro que el del mezclador de Windows: los dos se multiplican, y mover uno no
mueve el otro. Se maneja con `spotify_cli`, la herramienta que Spotify instala
junto con el programa. Tiene las mismas funciones que el módulo `volumen`.
"""

import json
import os
import shutil
import subprocess

import volumen as mezclador

HERRAMIENTA = shutil.which("spotify_cli") or shutil.which(
    "spotify_cli", path=os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps;%APPDATA%\Spotify")
)
ESPERA_MAXIMA = 5  # segundos
VOLUMEN_AL_VOLVER = 0.5  # si estaba en cero y no se sabe cuánto tenía antes

_antes_de_silenciar = None


def controla(app):
    return bool(HERRAMIENTA) and "spotify" in app.lower()


def _pedir(*argumentos):
    """Devuelve lo que contesta la herramienta, o None si no pudo."""
    # Sin esto el puntero del mouse mostraría la ruedita de espera en cada consulta.
    inicio = subprocess.STARTUPINFO(dwFlags=0x80)  # STARTF_FORCEOFFFEEDBACK
    try:
        resultado = subprocess.run(
            [HERRAMIENTA, *argumentos],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
            timeout=ESPERA_MAXIMA, startupinfo=inicio, creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return resultado.stdout if resultado.returncode == 0 else None


def leer(app):
    """Devuelve (volumen de 0 a 1, está silenciada), o None si Spotify no contesta."""
    try:
        equipos = json.loads(_pedir("devices", "list", "--format", "json") or "")["devices"]
        # El que está sonando, que puede ser un parlante o el celular. Si no, esta PC.
        equipo = next((e for e in equipos if e["is_active"]), None) or next(
            e for e in equipos if e["is_self"]
        )
        nivel = equipo["volume"] / 100
    except (ValueError, KeyError, TypeError, StopIteration):
        return None
    return nivel, nivel == 0


def fijar(app, volumen):
    porcentaje = round(max(0.0, min(1.0, volumen)) * 100)
    # Spotify redondea para abajo: con 0.42 queda en 41 %. El medio punto lo evita.
    ajuste = 0.5 if 0 < porcentaje < 100 else 0
    _pedir("volume", f"{(porcentaje + ajuste) / 100:.3f}")
    # El mezclador queda al máximo para que mande un solo volumen: si no, Spotify
    # sonaría más bajo de lo que muestra, sin que se note por qué.
    mezclador.fijar(app, 1.0)


def silenciar(app, silencio):
    """Como el parlante de Spotify: baja a cero y después vuelve a donde estaba."""
    global _antes_de_silenciar
    if silencio:
        actual = leer(app)
        if actual and actual[0] > 0:
            _antes_de_silenciar = actual[0]
        fijar(app, 0.0)
    else:
        fijar(app, _antes_de_silenciar or VOLUMEN_AL_VOLVER)

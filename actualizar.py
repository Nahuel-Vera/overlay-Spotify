"""Actualizaciones: baja la última versión publicada en GitHub y la instala.

Al abrirse, el programa la busca en segundo plano y la deja lista al lado del .exe.
Se instala la próxima vez que se lo abre: con el programa andando no se puede, porque
sigue leyendo su propio .exe. Si la nueva no llega a arrancar, vuelve la anterior y
esa versión no se intenta más.

Solo pasa en los .exe que arma .github/workflows/publicar.yml, los únicos que traen
publicacion.json. Desde el código, o compilado a mano, acá no se hace nada.
"""

import glob
import hashlib
import http.client
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from ventana import CARPETA_DATOS, anotar_error, esta_en_marcha

NOMBRE_PUBLICADO = "OverlayApps.exe"
ESPERA_DE_ARRANQUE = 60  # segundos: la primera vez el antivirus lo puede demorar bastante
SIN_CONEXION = (
    urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError,
)

ACTUAL = Path(sys.executable)
ANTERIOR = ACTUAL.with_name(f"{ACTUAL.stem}_anterior.exe")
DESCARTADA = CARPETA_DATOS / "version_descartada.txt"


def _leer_publicacion():
    """{"numero": el de esta versión, "novedades": dónde preguntar por la última}."""
    try:
        return json.loads(Path(__file__).with_name("publicacion.json").read_text("utf-8"))
    except FileNotFoundError:
        return None


PUBLICACION = _leer_publicacion()
# Lo que se le muestra a la gente. Por dentro sigue siendo el número solo: es el que se
# compara con el de la última publicada.
VERSION = f"v1.0.{PUBLICACION['numero']}" if PUBLICACION else None
TITULO = f"Overlay Apps {VERSION}" if PUBLICACION else "Overlay Apps"


def _ruta_de(numero):
    return ACTUAL.with_name(f"{ACTUAL.stem}_v{numero}.exe")


def _descartada():
    try:
        return int(DESCARTADA.read_text("utf-8"))
    except (OSError, ValueError):
        return None


# --- Instalar la que ya se bajó ---------------------------------------------


def instalar():
    """Pasa a la versión descargada, si hay. True si quedó abierta y esta ya puede cerrarse."""
    if not PUBLICACION:
        return False
    try:
        numero = _elegir_descargada()
        return numero is not None and _reemplazar(numero)
    except Exception:
        anotar_error(*sys.exc_info())
        return False


def _elegir_descargada():
    """El número de la más nueva. Las que ya no sirven las borra."""
    elegida = None
    for ruta in ACTUAL.parent.glob(glob.escape(ACTUAL.stem) + "_v*.exe"):
        numero = ruta.stem.rpartition("_v")[2]
        if not numero.isdecimal():
            continue
        numero = int(numero)
        if numero <= PUBLICACION["numero"] or numero == _descartada():
            _borrar(ruta)
        else:
            elegida = max(numero, elegida or 0)
    return elegida


def _reemplazar(numero):
    # Windows no deja pisar un .exe abierto, pero sí cambiarle el nombre.
    nueva = _ruta_de(numero)
    _renombrar(ACTUAL, ANTERIOR)
    try:
        _renombrar(nueva, ACTUAL)
        if _arranca(ACTUAL):
            return True
        _renombrar(ACTUAL, nueva)
        CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
        DESCARTADA.write_text(str(numero), "utf-8")
        _borrar(nueva)
    finally:
        if not ACTUAL.exists():
            _renombrar(ANTERIOR, ACTUAL)
    return False


def _arranca(exe):
    """Lo abre y espera a que esté andando. Si no lo logra, lo cierra."""
    # Sin esa variable, el .exe nuevo creería que es parte de este y usaría sus archivos.
    entorno = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    try:
        # Con los mismos argumentos: si arrancó oculto, esperando a Spotify, la nueva también.
        proceso = subprocess.Popen([exe, *sys.argv[1:]], env=entorno)
    except OSError:  # por ejemplo, si lo bloqueó el antivirus
        return False
    limite = time.monotonic() + ESPERA_DE_ARRANQUE
    while proceso.poll() is None and time.monotonic() < limite:
        if esta_en_marcha():
            return True
        time.sleep(0.1)
    subprocess.run(  # con /T, porque el programa corre en un proceso hijo del .exe
        ["taskkill", "/PID", str(proceso.pid), "/T", "/F"],
        creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True,
    )
    return False


def _renombrar(origen, destino):
    """Insiste un rato, porque el antivirus traba los archivos mientras los revisa."""
    for _ in range(50):
        try:
            return os.replace(origen, destino)
        except PermissionError:
            time.sleep(0.1)
    os.replace(origen, destino)


def _borrar(ruta):
    try:
        ruta.unlink(missing_ok=True)
    except OSError:
        pass  # Todavía está en uso: se borra la próxima vez.


# --- Buscar una nueva -------------------------------------------------------


def buscar():
    """Baja la última versión en segundo plano, si es más nueva que esta."""
    if PUBLICACION:
        threading.Thread(target=_buscar, daemon=True).start()


def _buscar():
    try:
        ultima = json.loads(_bajar(PUBLICACION["novedades"]))
        numero = int(ultima["tag_name"].removeprefix("v"))
        if numero <= PUBLICACION["numero"] or numero == _descartada():
            return
        if not _ruta_de(numero).exists():
            archivo = next(a for a in ultima["assets"] if a["name"] == NOMBRE_PUBLICADO)
            _guardar(_bajar(archivo["browser_download_url"]), archivo["digest"], _ruta_de(numero))
    except SIN_CONEXION:
        pass  # Se prueba de nuevo la próxima vez que se abra.
    except Exception:
        anotar_error(*sys.exc_info())


def _bajar(direccion):
    pedido = urllib.request.Request(direccion, headers={"User-Agent": "OverlayApps"})
    with urllib.request.urlopen(pedido, timeout=30) as respuesta:
        return respuesta.read()


def _guardar(datos, huella, destino):
    if huella != "sha256:" + hashlib.sha256(datos).hexdigest():
        raise ValueError(f"{destino.name} llegó distinto de como se publicó")
    # Con el nombre definitivo recién cuando está entero, por si se corta la luz.
    parcial = ACTUAL.with_name(f"{ACTUAL.stem}_descarga.tmp")
    parcial.write_bytes(datos)
    _renombrar(parcial, destino)

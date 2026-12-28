"""Actualizaciones: baja la última versión publicada en GitHub y la instala.

Al abrirse, el programa la busca en segundo plano. Si hay una nueva, pregunta si
actualizar. Con un sí, la baja al lado del .exe, se cierra y abre la nueva en su
lugar: las dos juntas no pueden estar, porque usan los mismos atajos y el mismo ícono.
Si la nueva no llega a arrancar, vuelve la anterior y esa versión no se intenta más.
Si se cierra a mitad de camino, se instala la próxima vez que se abre.

Solo pasa en los .exe que traen publicacion.json, como los que arma
.github/workflows/publicar.yml. Desde el código, o compilado a mano, acá no se hace nada.
"""

import ctypes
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
MB_SI_NO, MB_PREGUNTA, MB_ARRIBA, MB_AL_FRENTE = 0x4, 0x20, 0x40000, 0x10000
IDYES = 6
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
def _version(numero):
    return f"v1.0.{numero}"


VERSION = _version(PUBLICACION["numero"]) if PUBLICACION else None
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


def _abrir(exe):
    # Sin esa variable, el .exe nuevo creería que es parte de este y usaría sus archivos.
    entorno = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    # Con los mismos argumentos: si arrancó oculto, esperando a Spotify, la nueva también.
    return subprocess.Popen([exe, *sys.argv[1:]], env=entorno)


def _arranca(exe):
    """Lo abre y espera a que esté andando. Si no lo logra, lo cierra."""
    try:
        proceso = _abrir(exe)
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


def buscar(avisar, al_bajarla):
    """Busca en segundo plano una versión más nueva que esta y, si hay, la baja.

    Desde ese hilo llama a avisar(texto) con lo que va haciendo, y a avisar(None)
    si termina sin nada nuevo. Si la bajó, llama a al_bajarla(): falta cerrar el
    programa y después llamar a pasar_a_la_nueva().
    """
    if PUBLICACION:
        threading.Thread(target=_buscar, args=(avisar, al_bajarla), daemon=True).start()


def pasar_a_la_nueva():
    """Con el programa ya cerrado, abre la versión que se bajó. Si no arranca, reabre esta."""
    if not instalar():
        try:
            _abrir(ACTUAL)
        except OSError:
            anotar_error(*sys.exc_info())


def _buscar(avisar, al_bajarla):
    avisar("Buscando actualizaciones…")
    try:
        ultima = json.loads(_bajar(PUBLICACION["novedades"]))
        numero = int(ultima["tag_name"].removeprefix("v"))
        nombre = _version(numero)
        if numero > PUBLICACION["numero"] and numero != _descartada():
            avisar(f"Hay una nueva: {nombre}")
            if _quiere_actualizar(nombre):
                if not _ruta_de(numero).exists():
                    archivo = next(a for a in ultima["assets"] if a["name"] == NOMBRE_PUBLICADO)
                    datos = _bajar(
                        archivo["browser_download_url"],
                        lambda porcentaje: avisar(f"Bajando {nombre}… {porcentaje} %"),
                    )
                    _guardar(datos, archivo["digest"], _ruta_de(numero))
                avisar(f"Abriendo la {nombre}…")
                al_bajarla()
                return
    except SIN_CONEXION:
        pass  # Se prueba de nuevo la próxima vez que se abra.
    except Exception:
        anotar_error(*sys.exc_info())
    avisar(None)
    _borrar_la_anterior()


def _quiere_actualizar(nombre):
    """Si no, sigue con esta y vuelve a preguntar la próxima vez que se abra."""
    # El cartel de Windows y no uno de tkinter: se puede mostrar desde este hilo.
    respuesta = ctypes.windll.user32.MessageBoxW(
        None,
        f"Hay una versión nueva de Overlay Apps: {nombre}.\nTenés la {VERSION}.\n\n"
        "¿Actualizar ahora? Se cierra y se vuelve a abrir solo.",
        "Overlay Apps", MB_SI_NO | MB_PREGUNTA | MB_ARRIBA | MB_AL_FRENTE,
    )
    return respuesta == IDYES


def _borrar_la_anterior():
    """La que dejó la última actualización ya no hace falta, y así nadie la abre por error."""
    for _ in range(100):  # recién se está cerrando: puede tardar unos segundos en soltarla
        try:
            return ANTERIOR.unlink(missing_ok=True)
        except PermissionError:
            time.sleep(0.1)
        except OSError:
            return  # se intenta de nuevo la próxima vez


def _bajar(direccion, al_avanzar=None):
    """Con al_avanzar(porcentaje), avisa cada vez que sube un punto."""
    pedido = urllib.request.Request(direccion, headers={"User-Agent": "OverlayApps"})
    with urllib.request.urlopen(pedido, timeout=30) as respuesta:
        total = int(respuesta.headers.get("Content-Length") or 0)
        datos = bytearray()
        avisado = None
        while parte := respuesta.read(64 * 1024):
            datos += parte
            if al_avanzar and total and len(datos) * 100 // total != avisado:
                avisado = len(datos) * 100 // total
                al_avanzar(avisado)
        return bytes(datos)


def _guardar(datos, huella, destino):
    if huella != "sha256:" + hashlib.sha256(datos).hexdigest():
        raise ValueError(f"{destino.name} llegó distinto de como se publicó")
    # Con el nombre definitivo recién cuando está entero, por si se corta la luz.
    parcial = ACTUAL.with_name(f"{ACTUAL.stem}_descarga.tmp")
    parcial.write_bytes(datos)
    _renombrar(parcial, destino)

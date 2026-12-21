"""Volumen de una sola app, el mismo que se ve en el mezclador de Windows.

Habla con Core Audio por ctypes para no sumar librerías. Todas las funciones
reciben el identificador de app que informa la sesión multimedia, por ejemplo
"SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify".
"""

import ctypes
from ctypes import wintypes as wt
from pathlib import Path

ole32 = ctypes.OleDLL("ole32")  # OleDLL convierte los errores de COM en OSError
kernel32 = ctypes.WinDLL("kernel32")
user32 = ctypes.WinDLL("user32")
user32.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
kernel32.CloseHandle.argtypes = (wt.HANDLE,)
kernel32.QueryFullProcessImageNameW.argtypes = (
    wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)
)

PUNTERO = ctypes.c_void_p
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CLSCTX_ALL = 23
E_RENDER, DEVICE_STATE_ACTIVE = 0, 1


class GUID(ctypes.Structure):
    _fields_ = [("a", wt.DWORD), ("b", wt.WORD), ("c", wt.WORD), ("d", wt.BYTE * 8)]

    def __init__(self, texto):
        ole32.CLSIDFromString(ctypes.c_wchar_p(texto), ctypes.byref(self))


CLSID_ENUMERADOR = GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
IID_ENUMERADOR = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
IID_ADMINISTRADOR = GUID("{77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F}")  # IAudioSessionManager2
IID_CONTROL = GUID("{BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D}")  # IAudioSessionControl2
IID_VOLUMEN = GUID("{87CE5498-68D6-44E5-9215-6DA47EF883D8}")  # ISimpleAudioVolume


class Interfaz:
    """Objeto COM: llama a sus métodos por número de orden y se libera solo."""

    QUERY_INTERFACE, RELEASE = 0, 2

    def __init__(self, puntero):
        self._puntero = puntero

    def __del__(self):
        self._metodo(self.RELEASE, wt.ULONG)(self._puntero)

    def _metodo(self, numero, resultado, *tipos):
        tabla = ctypes.cast(self._puntero, ctypes.POINTER(ctypes.POINTER(PUNTERO)))[0]
        return ctypes.WINFUNCTYPE(resultado, PUNTERO, *tipos)(tabla[numero])

    def llamar(self, numero, *argumentos):
        """`argumentos` son valores ctypes. Lanza OSError si el método falla."""
        tipos = [type(a) if isinstance(a, ctypes._SimpleCData) else PUNTERO for a in argumentos]
        self._metodo(numero, ctypes.HRESULT, *tipos)(self._puntero, *argumentos)

    def leer(self, numero, tipo):
        """Para métodos que solo devuelven un valor."""
        valor = tipo()
        self.llamar(numero, ctypes.byref(valor))
        return valor.value

    def obtener(self, numero, *argumentos):
        """Para métodos que devuelven otro objeto en el último parámetro."""
        salida = PUNTERO()
        self.llamar(numero, *argumentos, ctypes.byref(salida))
        return Interfaz(salida)

    def como(self, iid):
        return self.obtener(self.QUERY_INTERFACE, ctypes.byref(iid))


def iniciar_hilo():
    """Hay que llamarla una vez en el hilo que vaya a usar las demás funciones."""
    ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED


def _programa(pid):
    proceso = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not proceso:
        return ""
    largo = wt.DWORD(1024)
    ruta = ctypes.create_unicode_buffer(largo.value)
    leido = kernel32.QueryFullProcessImageNameW(proceso, 0, ruta, ctypes.byref(largo))
    kernel32.CloseHandle(proceso)
    return Path(ruta.value).stem.lower() if leido else ""


def programa_de(ventana):
    """Nombre del programa dueño de la ventana, en minúsculas y sin ".exe"."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(ventana, ctypes.byref(pid))
    return _programa(pid.value)


def _controles(app):
    """Un control de volumen por cada salida de audio que la app tenga abierta."""
    puntero = PUNTERO()
    ole32.CoCreateInstance(
        ctypes.byref(CLSID_ENUMERADOR), None, CLSCTX_ALL,
        ctypes.byref(IID_ENUMERADOR), ctypes.byref(puntero),
    )
    dispositivos = Interfaz(puntero).obtener(
        3, ctypes.c_int(E_RENDER), wt.DWORD(DEVICE_STATE_ACTIVE)
    )
    encontrados = []
    # Se miran todas las salidas, no solo la predeterminada: Windows permite
    # mandar cada app a un parlante o auricular distinto.
    for i in range(dispositivos.leer(3, wt.UINT)):
        dispositivo = dispositivos.obtener(4, wt.UINT(i))
        administrador = dispositivo.obtener(
            3, ctypes.byref(IID_ADMINISTRADOR), wt.DWORD(CLSCTX_ALL), PUNTERO()
        )
        sesiones = administrador.obtener(5)
        for j in range(sesiones.leer(3, ctypes.c_int)):
            sesion = sesiones.obtener(4, ctypes.c_int(j))
            programa = _programa(sesion.como(IID_CONTROL).leer(14, wt.DWORD))
            if programa and programa in app.lower():
                encontrados.append(sesion.como(IID_VOLUMEN))
    return encontrados


def leer(app):
    """Devuelve (volumen de 0 a 1, está silenciada), o None si la app no abrió audio."""
    controles = _controles(app)
    if not controles:
        return None
    return (
        max(c.leer(4, ctypes.c_float) for c in controles),
        all(c.leer(6, wt.BOOL) for c in controles),
    )


def fijar(app, volumen):
    """Cambia el volumen y, si estaba silenciada, la vuelve a escuchar."""
    for control in _controles(app):
        control.llamar(3, ctypes.c_float(max(0.0, min(1.0, volumen))), PUNTERO())
        control.llamar(5, wt.BOOL(False), PUNTERO())


def silenciar(app, silencio):
    for control in _controles(app):
        control.llamar(5, wt.BOOL(silencio), PUNTERO())

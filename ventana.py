"""Base común de los minis: ventanita flotante, atajo global y bucle principal.

No hay sondeo: el proceso duerme hasta que Windows le avisa algo.
"""

import ctypes
import json
import os
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback
from collections import deque
from ctypes import wintypes as wt
from pathlib import Path

CARPETA_DATOS = Path(os.environ["LOCALAPPDATA"]) / "OverlayApps"
ICONO = Path(__file__).with_name("icono.ico")

# --------------------------------------------------------------------------
# API de Windows
# --------------------------------------------------------------------------

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
gdi32 = ctypes.WinDLL("gdi32")
shell32 = ctypes.WinDLL("shell32")

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD
)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wt.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wt.HINSTANCE),
        ("hIcon", wt.HICON),
        ("hCursor", wt.HANDLE),
        ("hbrBackground", wt.HBRUSH),
        ("lpszMenuName", wt.LPCWSTR),
        ("lpszClassName", wt.LPCWSTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wt.POINT),
        ("mouseData", wt.DWORD),
        ("flags", wt.DWORD),
        ("time", wt.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("rcMonitor", wt.RECT),
        ("rcWork", wt.RECT),
        ("dwFlags", wt.DWORD),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("hWnd", wt.HWND),
        ("uID", wt.UINT),
        ("uFlags", wt.UINT),
        ("uCallbackMessage", wt.UINT),
        ("hIcon", wt.HICON),
        ("szTip", wt.WCHAR * 128),
        ("dwState", wt.DWORD),
        ("dwStateMask", wt.DWORD),
        ("szInfo", wt.WCHAR * 256),
        ("uVersion", wt.UINT),
        ("szInfoTitle", wt.WCHAR * 64),
        ("dwInfoFlags", wt.DWORD),
        ("guidItem", wt.BYTE * 16),
        ("hBalloonIcon", wt.HICON),
    ]


def _declarar(dll, nombre, restype, *argtypes):
    funcion = getattr(dll, nombre)
    funcion.restype = restype
    funcion.argtypes = argtypes
    return funcion


_int = ctypes.c_int
GetWindowLongPtr = _declarar(user32, "GetWindowLongPtrW", LRESULT, wt.HWND, _int)
SetWindowLongPtr = _declarar(user32, "SetWindowLongPtrW", LRESULT, wt.HWND, _int, LRESULT)
SetWindowPos = _declarar(
    user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, _int, _int, _int, _int, wt.UINT
)
ShowWindow = _declarar(user32, "ShowWindow", wt.BOOL, wt.HWND, _int)
GetForegroundWindow = _declarar(user32, "GetForegroundWindow", wt.HWND)
SetForegroundWindow = _declarar(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
GetAncestor = _declarar(user32, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
GetClassName = _declarar(user32, "GetClassNameW", _int, wt.HWND, wt.LPWSTR, _int)
MonitorFromPoint = _declarar(user32, "MonitorFromPoint", wt.HMONITOR, wt.POINT, wt.DWORD)
GetMonitorInfo = _declarar(
    user32, "GetMonitorInfoW", wt.BOOL, wt.HMONITOR, ctypes.POINTER(MONITORINFO)
)
GetWindowThreadProcessId = _declarar(
    user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND, ctypes.POINTER(wt.DWORD)
)
GetDoubleClickTime = _declarar(user32, "GetDoubleClickTime", wt.UINT)
SetLayeredWindowAttributes = _declarar(
    user32, "SetLayeredWindowAttributes", wt.BOOL, wt.HWND, wt.COLORREF, wt.BYTE, wt.DWORD
)
SetWindowRgn = _declarar(user32, "SetWindowRgn", _int, wt.HWND, wt.HRGN, wt.BOOL)
CreateRectRgn = _declarar(gdi32, "CreateRectRgn", wt.HRGN, _int, _int, _int, _int)
CombineRgn = _declarar(gdi32, "CombineRgn", _int, wt.HRGN, wt.HRGN, wt.HRGN, _int)
DeleteObject = _declarar(gdi32, "DeleteObject", wt.BOOL, wt.HANDLE)
RegisterHotKey = _declarar(user32, "RegisterHotKey", wt.BOOL, wt.HWND, _int, wt.UINT, wt.UINT)
RegisterClass = _declarar(user32, "RegisterClassW", wt.ATOM, ctypes.POINTER(WNDCLASSW))
CreateWindowEx = _declarar(
    user32, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
    _int, _int, _int, _int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID,
)
DestroyWindow = _declarar(user32, "DestroyWindow", wt.BOOL, wt.HWND)
DefWindowProc = _declarar(
    user32, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM
)
FindWindowEx = _declarar(
    user32, "FindWindowExW", wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR
)
PostMessage = _declarar(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
SendMessageTimeout = _declarar(
    user32, "SendMessageTimeoutW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
    wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t),
)
SetWinEventHook = _declarar(
    user32, "SetWinEventHook", wt.HANDLE, wt.DWORD, wt.DWORD, wt.HMODULE,
    WINEVENTPROC, wt.DWORD, wt.DWORD, wt.DWORD,
)
UnhookWinEvent = _declarar(user32, "UnhookWinEvent", wt.BOOL, wt.HANDLE)
SetWindowsHookEx = _declarar(
    user32, "SetWindowsHookExW", wt.HANDLE, _int, HOOKPROC, wt.HINSTANCE, wt.DWORD
)
CallNextHookEx = _declarar(user32, "CallNextHookEx", LRESULT, wt.HANDLE, _int, wt.WPARAM, wt.LPARAM)
UnhookWindowsHookEx = _declarar(user32, "UnhookWindowsHookEx", wt.BOOL, wt.HANDLE)
WindowFromPoint = _declarar(user32, "WindowFromPoint", wt.HWND, wt.POINT)
RegisterWindowMessage = _declarar(user32, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)
GetSystemMetrics = _declarar(user32, "GetSystemMetrics", _int, _int)
LoadImage = _declarar(
    user32, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, _int, _int, wt.UINT
)
Shell_NotifyIcon = _declarar(
    shell32, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)
)
GetModuleHandle = _declarar(kernel32, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
DwmSetWindowAttribute = _declarar(
    dwmapi, "DwmSetWindowAttribute", ctypes.c_long, wt.HWND, wt.DWORD, wt.LPVOID, wt.DWORD
)

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 2
HWND_TOPMOST = wt.HWND(-1)
SWP_SIN_MOVER = 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
SWP_MOSTRAR = 0x0010 | 0x0040  # NOACTIVATE | SHOWWINDOW
RGN_OR = 2
GA_ROOT = 2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
MONITOR_DEFAULTTONULL, MONITOR_DEFAULTTOPRIMARY, MONITOR_DEFAULTTONEAREST = 0, 1, 2
DWMWA_ESQUINAS, ESQUINAS_REDONDAS = 33, 2
DWMWA_COLOR_BORDE = 34

WM_NULL = 0x0000
WM_CLOSE = 0x0010
WM_CONTEXTMENU = 0x007B
WM_DISPLAYCHANGE = 0x007E
WM_MOUSEWHEEL = 0x020A
WM_HOTKEY = 0x0312
WH_MOUSE_LL = 14
WM_MOSTRAR = 0x8000 + 1  # WM_APP + 1
WM_BANDEJA = 0x8000 + 2
# No cambiar este número ni CLASE_MENSAJES: las versiones ya instaladas se lo preguntan
# a la nueva, y si no contesta creen que no arrancó y vuelven atrás.
WM_EN_MARCHA = 0x8000 + 3
NIN_SELECT, NIN_KEYSELECT = 0x0400, 0x0401  # clic izquierdo o Enter en el ícono
NIM_ADD, NIM_DELETE, NIM_SETVERSION = 0, 2, 4
NIF_MENSAJE_ICONO_TEXTO = 0x01 | 0x02 | 0x04 | 0x80
NOTIFYICON_VERSION_4 = 4
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
SM_CXSMICON, SM_CYSMICON = 49, 50
EVENT_SYSTEM_FOREGROUND = 0x0003
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
OBJID_WINDOW = 0
MODIFICADORES = {"ALT": 0x1, "CTRL": 0x2, "SHIFT": 0x4, "WIN": 0x8}

CLASE_MENSAJES = "OverlayAppsMinis"
BARRA_PRINCIPAL, BARRA_SECUNDARIA = "Shell_TrayWnd", "Shell_SecondaryTrayWnd"
CLASES_DE_LA_BARRA = {BARRA_PRINCIPAL, BARRA_SECUNDARIA}


def mostrar_si_ya_esta_abierta():
    existente = FindWindowEx(None, None, CLASE_MENSAJES, None)
    return bool(existente and PostMessage(existente, WM_MOSTRAR, 0, 0))


def esta_en_marcha():
    """True si hay una copia del programa abierta que ya terminó de arrancar."""
    existente = FindWindowEx(None, None, CLASE_MENSAJES, None)
    respuesta = ctypes.c_size_t()
    return bool(
        existente
        and SendMessageTimeout(existente, WM_EN_MARCHA, 0, 0, 0, 1000, ctypes.byref(respuesta))
        and respuesta.value
    )


def anotar_error(tipo, valor, traza):
    # Con pythonw no hay consola: queda en un archivo.
    CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
    with open(CARPETA_DATOS / "errores.log", "a", encoding="utf-8") as archivo:
        traceback.print_exception(tipo, valor, traza, file=archivo)
    if sys.stderr:
        traceback.print_exception(tipo, valor, traza)


def info_del_monitor(monitor):
    """`rcMonitor` es la pantalla entera y `rcWork` lo que deja libre la barra de tareas."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    return info if GetMonitorInfo(monitor, ctypes.byref(info)) else None


def sin_foco(ventana):
    """Termina de crear la ventana, hace que no tome el foco y devuelve su hwnd."""
    ventana.update()
    hwnd = GetAncestor(ventana.winfo_id(), GA_ROOT)
    ex = GetWindowLongPtr(hwnd, GWL_EXSTYLE)
    SetWindowLongPtr(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
    return hwnd


def redondear(hwnd):
    """Esquinas redondeadas y un borde gris."""
    # En Windows 10 estos dos atributos no existen y simplemente no hacen nada.
    for atributo, valor in ((DWMWA_ESQUINAS, ESQUINAS_REDONDAS), (DWMWA_COLOR_BORDE, 0x3A3A3A)):
        DwmSetWindowAttribute(hwnd, atributo, ctypes.byref(wt.DWORD(valor)), 4)


def _clase_de(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    GetClassName(hwnd, buf, 256)
    return buf.value


# --------------------------------------------------------------------------
# Aplicación
# --------------------------------------------------------------------------


class Aplicacion:
    def __init__(self, atajo_mostrar, atajo_clics, titulo="Overlay Apps", oculta=False):
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)  # Texto nítido en pantallas escaladas
        self.minis = []
        self.al_salir = []  # funciones que cada mini registra para cerrarse bien
        self.visible = not oculta  # oculta: los minis nacen sin verse
        self._abierta = True
        self._titulo = titulo  # lo que dice el ícono al pasarle el mouse
        self._en_marcha = False
        self._pendientes = deque()
        self._revision = None
        self._atajos = {}
        self._gancho_rueda = None
        self._gancho_barra = None
        self.menu_abierto = None  # el MenuFlotante que se está viendo

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.report_callback_exception = anotar_error
        self.escala = self.root.winfo_fpixels("1i") / 96
        self.config = self._leer_config()
        self._conectar_con_windows()

        # Texto que se muestra en el menú para saber cómo volver atrás.
        self.volver_a_mostrar = self._registrar_atajo(atajo_mostrar, self.alternar)
        self.volver_a_los_clics = self._registrar_atajo(atajo_clics, self.alternar_clics)
        self._preparar_bandeja()

    def _registrar_atajo(self, atajo, accion):
        *mods, tecla = atajo.upper().split("+")
        numero = len(self._atajos) + 1
        if not RegisterHotKey(
            self._hwnd, numero, sum(MODIFICADORES[m] for m in mods), ord(tecla)
        ):
            return "ícono junto al reloj"  # Otro programa ya usa ese atajo.
        self._atajos[numero] = accion
        return atajo

    def ejecutar(self):
        """Bucle principal, en lugar de root.mainloop().

        Los avisos de Windows llegan mientras tkinter despacha un mensaje, y
        llamar a tkinter en ese momento cierra Python de golpe. Por eso solo se
        anotan con encolar() y se ejecutan acá, afuera. dooneevent(0) duerme
        hasta que haya un mensaje y vuelve tras procesarlo.
        """
        self._en_marcha = True
        while self._abierta:
            self.root.tk.dooneevent(0)
            while self._abierta and self._pendientes:
                accion = self._pendientes.popleft()
                try:
                    accion()
                except Exception:
                    anotar_error(*sys.exc_info())

    def encolar(self, accion):
        """Ejecuta `accion` en el hilo de la interfaz. Se puede llamar desde cualquier hilo."""
        self._pendientes.append(accion)
        PostMessage(self._hwnd, WM_NULL, 0, 0)  # despierta a dooneevent()

    def alternar(self):
        if self.visible:
            self.ocultar()
        else:
            self.mostrar()

    def mostrar(self):
        self.visible = True
        for mini in self.minis:
            mini.mostrar()

    def ocultar(self):
        self.visible = False
        if self.menu_abierto:
            self.menu_abierto.cerrar()
        for mini in self.minis:
            mini.ocultar()

    def alternar_clics(self):
        reciben = not all(mini.recibe_clics for mini in self.minis)
        for mini in self.minis:
            mini.recibir_clics(reciben)

    def _al_abrirse_de_nuevo(self):
        """Se ejecutó otra vez Iniciar.bat: el mini vuelve a verse y a recibir clics."""
        self.mostrar()
        for mini in self.minis:
            mini.recibir_clics(True)

    def salir(self):
        self._abierta = False
        for cerrar in self.al_salir:
            cerrar()
        UnhookWinEvent(self._gancho)
        UnhookWinEvent(self._gancho_barra)
        self.escuchar_rueda(False)
        Shell_NotifyIcon(NIM_DELETE, ctypes.byref(self._icono))
        DestroyWindow(self._hwnd)  # también libera los atajos
        self.root.destroy()

    # --- Ícono junto al reloj ---------------------------------------------

    def _preparar_bandeja(self):
        self._menu = MenuFlotante(self)
        self._menu.add_command(command=self.alternar)
        self._menu.add_command(command=self.alternar_clics)
        self._menu.add_separator()
        self._menu.add_command(label="Cerrar", command=lambda: self.encolar(self.salir))
        self._ultimo_clic = 0.0
        self._icono = NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(NOTIFYICONDATAW),
            hWnd=self._hwnd,
            uID=1,
            uFlags=NIF_MENSAJE_ICONO_TEXTO,
            uCallbackMessage=WM_BANDEJA,
            hIcon=LoadImage(
                None, str(ICONO), IMAGE_ICON,
                GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), LR_LOADFROMFILE,
            ),
            szTip=self._titulo,
            uVersion=NOTIFYICON_VERSION_4,
        )
        self._poner_icono()

    def _poner_icono(self):
        # Si la barra de tareas todavía no está lista falla, pero al aparecer avisa
        # con "TaskbarCreated" y se vuelve a intentar.
        if Shell_NotifyIcon(NIM_ADD, ctypes.byref(self._icono)):
            Shell_NotifyIcon(NIM_SETVERSION, ctypes.byref(self._icono))

    def _al_tocar_icono(self):
        # Un doble clic llega como dos clics: sin esto se mostraría y ocultaría.
        ahora = time.monotonic()
        if ahora - self._ultimo_clic > 0.5:
            self.alternar()
        self._ultimo_clic = ahora

    def _abrir_menu_del_icono(self, x, y):
        con_clics = all(mini.recibe_clics for mini in self.minis)
        self._menu.entryconfigure(0, label="Ocultar" if self.visible else "Mostrar")
        self._menu.entryconfigure(1, label="Desactivar clics" if con_clics else "Activar clics")
        self._menu.abrir(x, y)

    # --- Configuración ----------------------------------------------------

    @staticmethod
    def _leer_config():
        try:
            datos = json.loads((CARPETA_DATOS / "config.json").read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return datos if isinstance(datos, dict) else {}

    def guardar_config(self):
        CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
        (CARPETA_DATOS / "config.json").write_text(json.dumps(self.config, indent=2), "utf-8")

    # --- Avisos de Windows ------------------------------------------------

    def _conectar_con_windows(self):
        # Los callbacks se guardan en self porque Windows los llama mientras viva el programa.
        instancia = GetModuleHandle(None)
        self._barra_reiniciada = RegisterWindowMessage("TaskbarCreated")
        self._wndproc = WNDPROC(self._recibir_mensaje)
        clase = WNDCLASSW(
            lpfnWndProc=self._wndproc, hInstance=instancia, lpszClassName=CLASE_MENSAJES
        )
        RegisterClass(ctypes.byref(clase))
        self._hwnd = CreateWindowEx(
            0, CLASE_MENSAJES, None, 0, 0, 0, 0, 0, None, None, instancia, None
        )
        # Es una ventana común que nunca se muestra, para recibir también los avisos
        # generales de Windows, como el de que la barra de tareas se reinició.
        if not self._hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self._winevent = WINEVENTPROC(lambda *_: self.encolar(self._al_cambiar_ventana_activa))
        self._gancho = SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, self._winevent, 0, 0, 0
        )

        self._winevent_barra = WINEVENTPROC(self._mirar_barra)
        self._escuchar_barra()

        self._hookproc = HOOKPROC(self._mirar_mouse)

    def _escuchar_barra(self):
        """Avisa cuando la barra de tareas se mueve, para que no tape a los minis.

        Si se oculta sola, al aparecer se pone arriba de todo sin pasar a ser la
        ventana activa, así que el otro aviso no alcanza.
        """
        if self._gancho_barra:
            UnhookWinEvent(self._gancho_barra)
            self._gancho_barra = None
        barra = FindWindowEx(None, None, BARRA_PRINCIPAL, None)
        if barra:  # Si todavía no está, al aparecer avisa con "TaskbarCreated".
            self._gancho_barra = SetWinEventHook(
                EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE, None,
                self._winevent_barra, 0, GetWindowThreadProcessId(barra, None), 0,
            )

    def _mirar_barra(self, _gancho, _evento, hwnd, objeto, *_):
        if objeto == OBJID_WINDOW and hwnd and _clase_de(hwnd) in CLASES_DE_LA_BARRA:
            self.encolar(self._al_moverse_la_barra)

    def escuchar_rueda(self, escuchar):
        """Windows puede mandar la rueda solo a la app con foco, y los minis nunca lo tienen.

        Por eso se la intercepta, pero únicamente mientras el mouse está sobre un mini.
        """
        if escuchar and not self._gancho_rueda:
            self._gancho_rueda = SetWindowsHookEx(
                WH_MOUSE_LL, self._hookproc, GetModuleHandle(None), 0
            )
        elif not escuchar and self._gancho_rueda:
            UnhookWindowsHookEx(self._gancho_rueda)
            self._gancho_rueda = None

    def _mirar_mouse(self, codigo, wparam, lparam):
        if codigo == 0 and wparam == WM_MOUSEWHEEL:
            datos = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            ventana = GetAncestor(WindowFromPoint(datos.pt), GA_ROOT)
            if any(mini.es_suya(ventana) for mini in self.minis):
                pasos = ctypes.c_short(datos.mouseData >> 16).value / 120
                self.encolar(lambda: self._girar_la_rueda(ventana, pasos))
                return 1  # que no le llegue también a la app de abajo
        return CallNextHookEx(None, codigo, wparam, lparam)

    def _girar_la_rueda(self, ventana, pasos):
        for mini in self.minis:
            if mini.es_suya(ventana):
                mini.al_girar_la_rueda(pasos)

    def _recibir_mensaje(self, hwnd, mensaje, wparam, lparam):
        # Con encolar() y no directo a la cola: varios de estos avisos llegan sin pasar
        # por ella, y entonces nada despertaría al bucle principal.
        if mensaje == WM_HOTKEY:
            self.encolar(self._atajos[wparam])
            return 0
        if mensaje == WM_MOSTRAR:
            self.encolar(self._al_abrirse_de_nuevo)
            return 0
        if mensaje == WM_EN_MARCHA:
            return int(self._en_marcha)
        if mensaje == WM_BANDEJA:
            evento = lparam & 0xFFFF
            if evento in (NIN_SELECT, NIN_KEYSELECT):
                self.encolar(self._al_tocar_icono)
            elif evento == WM_CONTEXTMENU:
                x, y = ctypes.c_short(wparam).value, ctypes.c_short(wparam >> 16).value
                self.encolar(lambda: self._abrir_menu_del_icono(x, y))
            return 0
        if mensaje == self._barra_reiniciada:
            self.encolar(self._poner_icono)
            self.encolar(self._escuchar_barra)
            return 0
        if mensaje == WM_DISPLAYCHANGE:
            # Pudo cambiar la resolución o desconectarse un monitor.
            self.encolar(self._acomodar_minis)
        if mensaje == WM_CLOSE:
            self.encolar(self.salir)
            return 0
        return DefWindowProc(hwnd, mensaje, wparam, lparam)

    def _acomodar_minis(self):
        for mini in self.minis:
            mini.acomodar()

    def _al_cambiar_ventana_activa(self):
        # Como los de Windows, el menú se cierra al pasar a otra ventana.
        if self.menu_abierto and GetForegroundWindow() not in self.menu_abierto.ventanas():
            self.menu_abierto.cerrar()
        for mini in self.minis:
            mini.al_cambiar_ventana_activa()
        self._revisar_dos_veces(self._quedar_arriba)

    def _al_moverse_la_barra(self):
        self._revisar_dos_veces(self._subir_minis)

    def _revisar_dos_veces(self, revisar):
        if not self.visible:
            return
        revisar()
        # Una única segunda revisión: hay juegos que se ponen "siempre visibles"
        # un instante después de activarse.
        if self._revision:
            self.root.after_cancel(self._revision)
        self._revision = self.root.after(300, revisar)

    def _quedar_arriba(self):
        """Una app "siempre visible" tapa a los minis al activarse: se vuelven a subir."""
        activa = GetForegroundWindow()
        if activa and GetWindowLongPtr(activa, GWL_EXSTYLE) & WS_EX_TOPMOST:
            self._subir_minis()

    def _subir_minis(self):
        if self.visible:
            for mini in self.minis:
                mini.subir()
        if self.menu_abierto:  # siempre por encima de los minis
            self.menu_abierto.subir()


# --------------------------------------------------------------------------
# Mini
# --------------------------------------------------------------------------


class MiniVentana:
    """Ventanita sin bordes que se arrastra desde cualquier parte y no roba el foco.

    Cada mini dibuja en `self.lienzo`, define en `self.zonas` qué partes se
    pueden tocar {nombre: (x0, y0, x1, y1)} y responde en al_tocar(nombre).
    Las zonas que además estén en `self.deslizables` no mueven la ventana:
    avisan con al_deslizar(nombre, x) mientras se arrastra sobre ellas.

    Fijo, no se mueve y solo reciben clics las `zonas`. Con los clics
    desactivados, solo las `zonas_fijas`. En los dos casos el resto pasa de largo
    a la app de abajo. Windows no permite eso en solo una parte de una ventana,
    así que los atiende el guante: otra ventana encima, invisible y recortada a
    la forma de las zonas que siguen vivas.
    """

    FONDO = "#181818"
    MARGEN = 16
    OPACIDADES = (100, 90, 75, 60, 45)

    def __init__(self, app, nombre, ancho, alto):
        activa = GetForegroundWindow()
        self.app = app
        self.zonas = {}
        self.deslizables = set()
        self.deslizando = None  # zona deslizable que se está arrastrando
        self.zonas_fijas = set()
        # Las únicas que reciben clics; None si es todo el mini.
        self._zonas_vivas = None  # ahora
        self._zonas_libres = None  # cuando los clics no están desactivados
        self.ancho, self.alto = self.px(ancho), self.px(alto)
        self._preferencias = app.config.setdefault(nombre, {})
        self._opacidad = tk.IntVar(app.root, self._preferencias.get("opacidad", 90))
        self._zona_resaltada = None
        self._agarre = None
        self._movida = False

        x, y = self._posicion_inicial()
        self.guante = self._crear_ventana(f"{nombre} (clics)", x, y)
        self.guante.configure(cursor="hand2")
        self.top = self._crear_ventana(nombre, x, y)
        self.lienzo = tk.Canvas(
            self.top, width=self.ancho, height=self.alto, bg=self.FONDO, highlightthickness=0
        )
        self.lienzo.pack()

        self._hwnd_guante = sin_foco(self.guante)
        ShowWindow(self._hwnd_guante, SW_HIDE)
        self.hwnd = sin_foco(self.top)
        if not app.visible:  # antes de darle opacidad, para que no se vea ni un instante
            ShowWindow(self.hwnd, SW_HIDE)
        self._poner_opacidad(self._opacidad.get())
        redondear(self.hwnd)
        self._devolver_foco(activa)  # tkinter activa la ventana al crearla

        self.menu = MenuFlotante(app)
        self.armar_menu(self.menu)
        opacidades = MenuFlotante(app)
        for valor in self.OPACIDADES:
            opacidades.add_radiobutton(
                label=f"{valor} %", variable=self._opacidad, value=valor,
                command=self._cambiar_opacidad,
            )
        self.menu.add_cascade(label="Opacidad", menu=opacidades)
        self.menu.add_separator()
        self.menu.add_command(
            label=f"Desactivar clics (para volver: {app.volver_a_los_clics})",
            command=lambda: self.recibir_clics(False),
        )
        self.menu.add_command(
            label=f"Minimizar (para volver: {app.volver_a_mostrar})", command=app.ocultar
        )
        self.menu.add_command(label="Cerrar", command=lambda: app.encolar(self.cerrar))

        self.lienzo.bind("<ButtonPress-1>", self._apretar)
        self.lienzo.bind("<B1-Motion>", self._arrastrar)
        self.lienzo.bind("<ButtonRelease-1>", self._soltar)
        self.lienzo.bind("<ButtonRelease-3>", self._abrir_menu)
        self.lienzo.bind("<Motion>", lambda e: self._resaltar(self._zona_en(e.x, e.y)))
        self.lienzo.bind("<Enter>", self._al_entrar_el_mouse)
        self.lienzo.bind("<Leave>", self._al_irse_el_mouse)
        self.guante.bind("<ButtonPress-1>", self._apretar)
        self.guante.bind("<B1-Motion>", self._deslizar)
        self.guante.bind("<ButtonRelease-1>", self._soltar)
        self.guante.bind("<Motion>", lambda e: self._resaltar(self._zona_en(e.x, e.y)))
        self.guante.bind("<Enter>", self._al_entrar_el_mouse)
        self.guante.bind("<Leave>", self._al_irse_el_mouse)
        app.minis.append(self)

    # --- Lo que cada mini puede redefinir -----------------------------------

    def armar_menu(self, menu):
        """Agrega opciones propias al menú del clic derecho."""

    def al_abrir_menu(self):
        """Justo antes de mostrar el menú del clic derecho."""

    def al_tocar(self, zona):
        """Se tocó una de las `zonas`."""

    def al_deslizar(self, zona, x):
        """Se apretó o arrastró sobre una zona de `deslizables`."""

    def al_girar_la_rueda(self, pasos):
        """Rueda del mouse sobre el mini: positivo hacia arriba."""

    def al_entrar(self):
        """El mouse entró al mini."""

    def al_resaltar(self, zona, resaltada):
        """El mouse entró o salió de una de las `zonas`."""

    def al_cambiar_los_clics(self):
        """Cambiaron las zonas que reciben clics."""

    def al_cambiar_ventana_activa(self):
        """El usuario pasó a otra ventana."""

    def cerrar(self):
        """Se eligió Cerrar en el menú del clic derecho."""
        self.app.salir()

    def mostrar(self):
        # Sin pasar por tkinter, que al mostrarla le sacaría el foco al juego.
        ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        self.subir()
        self._ubicar_guante(self.top.winfo_x(), self.top.winfo_y())

    def ocultar(self):
        ShowWindow(self.hwnd, SW_HIDE)
        ShowWindow(self._hwnd_guante, SW_HIDE)
        self._al_irse_el_mouse()

    def subir(self):
        """Lo pone encima de las otras ventanas "siempre visibles"."""
        for hwnd in (self.hwnd, self._hwnd_guante):
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_SIN_MOVER)

    def es_suya(self, hwnd):
        return hwnd in (self.hwnd, self._hwnd_guante)

    @property
    def fijo(self):
        return self._zonas_libres is not None

    @property
    def recibe_clics(self):
        return self._zonas_vivas == self._zonas_libres

    def zona_viva(self, zona):
        return self._zonas_vivas is None or zona in self._zonas_vivas

    def fijar(self, fijo):
        """Lo deja quieto donde está, o lo vuelve a soltar. Se recuerda para la próxima vez."""
        self._zonas_libres = frozenset(self.zonas) if fijo else None
        self._preferencias["fijo"] = fijo
        self.app.guardar_config()
        self.recibir_clics(True)

    def recibir_clics(self, recibir):
        """Con False, solo quedan vivas las `zonas_fijas`."""
        self.limitar_clics(self._zonas_libres if recibir else self.zonas_fijas)

    def limitar_clics(self, zonas):
        """Fuera de `zonas` los clics pasan a la app que está debajo. None: todo los recibe."""
        self._zonas_vivas = zonas
        ex = GetWindowLongPtr(self.hwnd, GWL_EXSTYLE)
        ex = ex & ~WS_EX_TRANSPARENT if zonas is None else ex | WS_EX_TRANSPARENT
        SetWindowLongPtr(self.hwnd, GWL_EXSTYLE, ex)
        if zonas:
            forma = CreateRectRgn(0, 0, 0, 0)
            for zona in zonas:
                parte = CreateRectRgn(*self.zonas[zona])
                CombineRgn(forma, forma, parte, RGN_OR)
                DeleteObject(parte)
            SetWindowRgn(self._hwnd_guante, forma, False)  # Windows se queda con `forma`
        self._ubicar_guante(self.top.winfo_x(), self.top.winfo_y())
        # A partir de acá Windows no avisa que el mouse salió.
        self._al_irse_el_mouse()
        self.al_cambiar_los_clics()

    # --- Interno ------------------------------------------------------------

    def px(self, valor):
        return round(valor * self.app.escala)

    def _crear_ventana(self, titulo, x, y):
        """Nace casi invisible. Del todo no, porque Windows le pasaría los clics a la de abajo.

        Después no hay que volver a usar attributes(): tkinter reescribe los estilos
        de la ventana y borra los que se agregan por afuera, como el de no tomar el foco.
        """
        ventana = tk.Toplevel(self.app.root, bg=self.FONDO)
        ventana.title(titulo)
        ventana.overrideredirect(True)
        ventana.attributes("-topmost", True, "-alpha", 0.01)
        ventana.geometry(f"{self.ancho}x{self.alto}+{x}+{y}")
        # Si no, un Alt+F4 destruye la ventana y deja el programa abierto sin nada a la vista.
        ventana.protocol("WM_DELETE_WINDOW", lambda: self.app.encolar(self.app.salir))
        return ventana

    def _poner_opacidad(self, porcentaje):
        SetLayeredWindowAttributes(self.hwnd, 0, round(porcentaje * 255 / 100), LWA_ALPHA)

    def _ubicar_guante(self, x, y):
        if self._zonas_vivas and self.app.visible:
            SetWindowPos(
                self._hwnd_guante, HWND_TOPMOST, x, y, self.ancho, self.alto, SWP_MOSTRAR
            )
        else:
            ShowWindow(self._hwnd_guante, SW_HIDE)

    def acomodar(self):
        """Si quedó fuera de la pantalla, lo corre."""
        x, y = self.top.winfo_x(), self.top.winfo_y()
        nueva = self._dentro_de_la_pantalla(x, y, x + self.ancho // 2, y + self.alto // 2)
        if nueva != (x, y):
            self.top.geometry("+%d+%d" % nueva)
            self._ubicar_guante(*nueva)

    def _dentro_de_la_pantalla(self, x, y, punto_x, punto_y):
        """Limita (x, y) al monitor donde está el punto. Puede quedar sobre la barra de tareas."""
        monitor = MonitorFromPoint(wt.POINT(punto_x, punto_y), MONITOR_DEFAULTTONEAREST)
        info = info_del_monitor(monitor)
        if not info:
            return x, y
        area = info.rcMonitor
        return (
            max(area.left, min(x, area.right - self.ancho)),
            max(area.top, min(y, area.bottom - self.alto)),
        )

    def _posicion_inicial(self):
        x, y = self._preferencias.get("x"), self._preferencias.get("y")
        if isinstance(x, int) and isinstance(y, int):
            centro = wt.POINT(x + self.ancho // 2, y + self.alto // 2)
            # Nulo si ese monitor ya no está conectado.
            if MonitorFromPoint(centro, MONITOR_DEFAULTTONULL):
                return self._dentro_de_la_pantalla(x, y, centro.x, centro.y)
        area = info_del_monitor(MonitorFromPoint(wt.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)).rcWork
        margen = self.px(self.MARGEN)
        return area.right - self.ancho - margen, area.bottom - self.alto - margen

    def _cambiar_opacidad(self):
        self._preferencias["opacidad"] = self._opacidad.get()
        self._poner_opacidad(self._opacidad.get())
        self.app.guardar_config()

    def _devolver_foco(self, activa):
        if GetForegroundWindow() in (self.hwnd, None):
            SetForegroundWindow(activa)

    def _abrir_menu(self, evento):
        self.al_abrir_menu()
        self.menu.abrir(evento.x_root, evento.y_root)

    def _al_entrar_el_mouse(self, _):
        if not self.recibe_clics:
            return
        self._poner_opacidad(100)
        self.app.escuchar_rueda(True)
        self.al_entrar()

    def _al_irse_el_mouse(self, _=None):
        self.app.escuchar_rueda(False)
        self._resaltar(None)
        self._poner_opacidad(self._opacidad.get())

    def _zona_en(self, x, y):
        for nombre, (x0, y0, x1, y1) in self.zonas.items():
            if x0 <= x < x1 and y0 <= y < y1:
                return nombre
        return None

    def _resaltar(self, zona):
        if zona != self._zona_resaltada:
            anterior, self._zona_resaltada = self._zona_resaltada, zona
            if anterior:
                self.al_resaltar(anterior, False)
            if zona:
                self.al_resaltar(zona, True)
            self.lienzo.configure(cursor="hand2" if zona else "")

    def _apretar(self, evento):
        # El mini no toma el foco, así que el menú no se entera solo de este clic.
        # Como en los de Windows, el clic que cierra el menú no hace nada más.
        if self.app.menu_abierto:
            self.app.menu_abierto.cerrar()
            return
        zona = self._zona_en(evento.x, evento.y)
        if zona in self.deslizables:
            self.deslizando = zona
            self.al_deslizar(zona, evento.x)
            return
        self._agarre = (evento.x, evento.y)
        self._movida = False

    def _deslizar(self, evento):
        if self.deslizando:
            self.al_deslizar(self.deslizando, evento.x)

    def _arrastrar(self, evento):
        self._deslizar(evento)
        if not self._agarre:
            return
        dx, dy = evento.x - self._agarre[0], evento.y - self._agarre[1]
        # Unos píxeles de tolerancia para no confundir un clic con un arrastre.
        if self._movida or max(abs(dx), abs(dy)) > self.px(4):
            self._movida = True
            # El monitor se elige por el mouse, para poder pasarlo de una pantalla a otra.
            self.top.geometry("+%d+%d" % self._dentro_de_la_pantalla(
                evento.x_root - self._agarre[0], evento.y_root - self._agarre[1],
                evento.x_root, evento.y_root,
            ))

    def _soltar(self, evento):
        self.deslizando = None
        if not self._agarre:
            return
        apretada = self._zona_en(*self._agarre)
        self._agarre = None
        if self._movida:
            self._preferencias.update(x=self.top.winfo_x(), y=self.top.winfo_y())
            self.app.guardar_config()
        elif apretada and apretada == self._zona_en(evento.x, evento.y):
            self.al_tocar(apretada)


# --------------------------------------------------------------------------
# Menú del clic derecho
# --------------------------------------------------------------------------


class MenuFlotante:
    """Menú del clic derecho, del mismo color que los minis y siempre encima de ellos.

    El de Windows no se puede pintar igual, y los minis se le podían poner encima.
    Se arma como un tk.Menu: add_command, add_checkbutton, add_radiobutton,
    add_cascade y add_separator. Se cierra al elegir algo, con Esc, al tocar un
    mini o al pasar a otra ventana.
    """

    FONDO = MiniVentana.FONDO
    TEXTO, FLECHA = "#ffffff", "#b3b3b3"
    RESALTADO = "#2e2e2e"
    LINEA = "#3a3a3a"  # el mismo gris del borde
    TILDE = "#1ed760"
    ALTO_FILA, ALTO_SEPARADOR, MARGEN = 28, 9, 4
    ICONO_TILDE, ICONO_FLECHA = "\ue73e", "\ue76c"
    _iconos = None  # la fuente de los íconos, la primera vez que se abre uno

    def __init__(self, app):
        self.app = app
        self._entradas = []
        self._top = self._hwnd = None
        self._filas = []  # (y0, y1, entrada, fondo resaltado) de las que se pueden elegir
        self._fila = None  # la resaltada
        self._submenu = None  # el que está abierto
        self._padre = None
        self._activa = None  # la ventana que tenía el foco antes de abrirlo

    # --- Para armarlo, como un tk.Menu ----------------------------------------

    def add_command(self, label="", command=None):
        self._entradas.append({"tipo": "comando", "label": label, "command": command})

    def add_checkbutton(self, label, variable, command=None):
        self._entradas.append(
            {"tipo": "tilde", "label": label, "variable": variable, "command": command}
        )

    def add_radiobutton(self, label, variable, value, command=None):
        self._entradas.append({
            "tipo": "opcion", "label": label, "variable": variable, "value": value,
            "command": command,
        })

    def add_cascade(self, label, menu):
        self._entradas.append({"tipo": "submenu", "label": label, "menu": menu})

    def add_separator(self):
        self._entradas.append({"tipo": "separador"})

    def entryconfigure(self, indice, **opciones):
        self._entradas[indice].update(opciones)

    # --- Uso ------------------------------------------------------------------

    def abrir(self, x, y):
        """Lo abre con la esquina de arriba a la izquierda en (x, y) de la pantalla."""
        if self.app.menu_abierto:
            self.app.menu_abierto.cerrar()
        self._activa = GetForegroundWindow()
        self._padre = None
        self._mostrar(x, y, x, y)
        self.app.menu_abierto = self
        # Con el foco, Esc lo cierra, y si se pasa a otra ventana Windows avisa.
        SetForegroundWindow(self._hwnd)
        self._top.focus_force()

    def cerrar(self):
        """Lo cierra con sus submenús. Si tenía el foco, vuelve a la ventana de antes."""
        if not self._top:
            return
        tenia_el_foco = GetForegroundWindow() in self.ventanas()
        self._cerrar_submenu()
        self._top.destroy()
        self._top = self._hwnd = self._fila = None
        self._filas = []
        if self._padre:
            return
        if self.app.menu_abierto is self:
            self.app.menu_abierto = None
        if tenia_el_foco and self._activa:
            SetForegroundWindow(self._activa)

    def ventanas(self):
        """Las suyas mientras está abierto: la propia y las de los submenús."""
        if not self._top:
            return []
        return [self._hwnd, *(self._submenu.ventanas() if self._submenu else [])]

    def subir(self):
        """Lo pone encima de todo, también de los minis."""
        for hwnd in self.ventanas():  # los submenús al final, para que queden arriba
            SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_SIN_MOVER)

    # --- Interno ------------------------------------------------------------

    def _px(self, valor):
        return round(valor * self.app.escala)

    def _mostrar(self, x, y, borde_derecho, borde_inferior):
        """Si no entra en la pantalla hacia la derecha, termina en `borde_derecho`.

        Lo mismo hacia abajo con `borde_inferior`.
        """
        px = self._px
        top = self._top = tk.Toplevel(self.app.root, bg=self.FONDO)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        if not MenuFlotante._iconos:
            familias = tkfont.families(top)
            MenuFlotante._iconos = (
                "Segoe Fluent Icons" if "Segoe Fluent Icons" in familias else "Segoe MDL2 Assets"
            )
        self._fuente = tkfont.Font(root=top, family="Segoe UI", size=-px(12))

        margen = px(self.MARGEN)
        alto_fila, alto_separador = px(self.ALTO_FILA), px(self.ALTO_SEPARADOR)
        izquierda = px(32)  # donde empieza el texto; antes va la tilde
        con_flecha = any(e["tipo"] == "submenu" for e in self._entradas)
        ancho = max(px(160), izquierda + px(32 if con_flecha else 20) + max(
            self._fuente.measure(e["label"]) for e in self._entradas if e["tipo"] != "separador"
        ))
        alto = 2 * margen + sum(
            alto_separador if e["tipo"] == "separador" else alto_fila for e in self._entradas
        )
        lienzo = tk.Canvas(top, width=ancho, height=alto, bg=self.FONDO, highlightthickness=0)
        lienzo.pack()
        self._lienzo = lienzo
        self._filas = []
        y_fila = margen
        for entrada in self._entradas:
            if entrada["tipo"] == "separador":
                medio = y_fila + alto_separador // 2
                lienzo.create_line(px(12), medio, ancho - px(12), medio, fill=self.LINEA)
                y_fila += alto_separador
                continue
            fondo = _rectangulo_redondeado(
                lienzo, margen, y_fila, ancho - margen, y_fila + alto_fila, px(4),
                fill=self.RESALTADO, state="hidden",
            )
            medio = y_fila + alto_fila // 2
            lienzo.create_text(
                izquierda, medio, text=entrada["label"], anchor="w", font=self._fuente,
                fill=self.TEXTO,
            )
            if self._tildada(entrada):
                lienzo.create_text(
                    px(18), medio, text=self.ICONO_TILDE, font=(self._iconos, -px(12)),
                    fill=self.TILDE,
                )
            if entrada["tipo"] == "submenu":
                lienzo.create_text(
                    ancho - px(16), medio, text=self.ICONO_FLECHA, font=(self._iconos, -px(10)),
                    fill=self.FLECHA,
                )
            self._filas.append((y_fila, y_fila + alto_fila, entrada, fondo))
            y_fila += alto_fila

        monitor = MonitorFromPoint(wt.POINT(x, y), MONITOR_DEFAULTTONEAREST)
        info = info_del_monitor(monitor)
        if info:
            area = info.rcWork
            if x + ancho > area.right:
                x = borde_derecho - ancho
            if y + alto > area.bottom:
                y = borde_inferior - alto
            x = max(area.left, min(x, area.right - ancho))
            y = max(area.top, min(y, area.bottom - alto))
        top.geometry(f"{ancho}x{alto}+{x}+{y}")
        top.update_idletasks()
        self._hwnd = GetAncestor(top.winfo_id(), GA_ROOT)
        redondear(self._hwnd)

        lienzo.bind("<Motion>", lambda e: self._resaltar(self._fila_en(e.y)))
        lienzo.bind("<Leave>", lambda e: self._resaltar(None))
        # Como en los de Windows, se elige al soltar, con cualquiera de los dos botones.
        lienzo.bind("<ButtonRelease-1>", lambda e: self._elegir(self._fila_en(e.y)))
        lienzo.bind("<ButtonRelease-3>", lambda e: self._elegir(self._fila_en(e.y)))
        top.bind("<Escape>", lambda e: self._raiz().cerrar())

    @staticmethod
    def _tildada(entrada):
        if entrada["tipo"] == "tilde":
            return bool(entrada["variable"].get())
        return entrada["tipo"] == "opcion" and entrada["variable"].get() == entrada["value"]

    def _fila_en(self, y):
        return next((fila for fila in self._filas if fila[0] <= y < fila[1]), None)

    def _resaltar(self, fila):
        if fila is self._fila or (fila is None and self._submenu):
            return  # con un submenú abierto, sigue marcado de dónde sale
        if self._fila:
            self._lienzo.itemconfigure(self._fila[3], state="hidden")
        self._fila = fila
        if not fila:
            return
        self._lienzo.itemconfigure(fila[3], state="normal")
        # Pasar por encima de un submenú lo abre; por otra fila, lo cierra.
        if fila[2]["tipo"] == "submenu":
            self._abrir_submenu(fila)
        else:
            self._cerrar_submenu()

    def _abrir_submenu(self, fila):
        submenu = fila[2]["menu"]
        if self._submenu is submenu:
            return
        self._cerrar_submenu()
        px = self._px
        x0, y0 = self._top.winfo_rootx(), self._top.winfo_rooty()
        submenu._padre = self
        submenu._mostrar(
            x0 + self._top.winfo_width() - px(2), y0 + fila[0] - px(self.MARGEN),
            x0 + px(2), y0 + fila[1] + px(self.MARGEN),
        )
        self._submenu = submenu
        # tkinter le da el foco al crearlo: vuelve al menú de arriba, que es el que
        # atiende el Esc, pero con el submenú por encima.
        SetForegroundWindow(self._raiz()._hwnd)
        self._raiz().subir()

    def _cerrar_submenu(self):
        if not self._submenu:
            return
        # Si Windows le pasara el foco a otra app, el menú entero se cerraría.
        if GetForegroundWindow() in self._submenu.ventanas():
            SetForegroundWindow(self._hwnd)
        self._submenu.cerrar()
        self._submenu = None

    def _raiz(self):
        menu = self
        while menu._padre:
            menu = menu._padre
        return menu

    def _elegir(self, fila):
        if not fila:
            return
        entrada = fila[2]
        if entrada["tipo"] == "submenu":
            self._abrir_submenu(fila)
            return
        self._raiz().cerrar()
        if entrada["tipo"] == "tilde":
            entrada["variable"].set(not entrada["variable"].get())
        elif entrada["tipo"] == "opcion":
            entrada["variable"].set(entrada["value"])
        if entrada["command"]:
            entrada["command"]()


def _rectangulo_redondeado(lienzo, x0, y0, x1, y1, radio, **opciones):
    puntos = (
        x0 + radio, y0, x1 - radio, y0, x1, y0, x1, y0 + radio, x1, y1 - radio, x1, y1,
        x1 - radio, y1, x0 + radio, y1, x0, y1, x0, y1 - radio, x0, y0 + radio, x0, y0,
    )
    return lienzo.create_polygon(puntos, smooth=True, **opciones)

"""Achica la imagen de lo que suena, como la tapa del disco, al tamaño del mini.

Con GDI+ de Windows, por ctypes, para no sumar librerías: lee PNG, JPEG y los demás
formatos comunes, y achica con buena calidad. tkinter solo sabe saltear píxeles, y
una tapa de 300 achicada así queda llena de serrucho.
"""

import ctypes
from ctypes import wintypes as wt

gdiplus = ctypes.WinDLL("gdiplus")
shlwapi = ctypes.WinDLL("shlwapi")
shlwapi.SHCreateMemStream.restype = ctypes.c_void_p
shlwapi.SHCreateMemStream.argtypes = (ctypes.c_char_p, wt.UINT)

PUNTERO = ctypes.c_void_p
RGB_24 = 0x00021808  # PixelFormat24bppRGB: en memoria va azul, verde, rojo
BICUBICA_FINA = 7  # InterpolationModeHighQualityBicubic
MEDIO_PIXEL = 2  # PixelOffsetModeHighQuality
EN_PIXELES = 2  # UnitPixel
ESPEJAR = 3  # WrapModeTileFlipXY: sin esto, los bordes salen oscuros
SOLO_LEER = 1  # ImageLockModeRead


class _Inicio(ctypes.Structure):  # GdiplusStartupInput
    _fields_ = [
        ("version", ctypes.c_uint32),
        ("depurar", PUNTERO),
        ("sin_hilo_propio", wt.BOOL),
        ("sin_codecs_externos", wt.BOOL),
    ]


class _Pixeles(ctypes.Structure):  # BitmapData
    _fields_ = [
        ("ancho", wt.UINT),
        ("alto", wt.UINT),
        ("paso", ctypes.c_int),  # bytes por renglón, con relleno
        ("formato", ctypes.c_int),
        ("datos", PUNTERO),
        ("reservado", ctypes.c_size_t),
    ]


class _Rectangulo(ctypes.Structure):  # GpRect
    _fields_ = [
        ("x", ctypes.c_int), ("y", ctypes.c_int), ("ancho", ctypes.c_int), ("alto", ctypes.c_int),
    ]


_ficha = ctypes.c_size_t()  # de GdiplusStartup; se inicia una vez y queda hasta el final


def _llamar(nombre, *argumentos):
    estado = getattr(gdiplus, nombre)(*argumentos)
    if estado:
        raise OSError(f"GDI+ {nombre} devolvió {estado}")


def _soltar(objeto_com):
    tabla = ctypes.cast(objeto_com, ctypes.POINTER(ctypes.POINTER(PUNTERO)))[0]
    ctypes.WINFUNCTYPE(wt.ULONG, PUNTERO)(tabla[2])(objeto_com)  # IUnknown::Release


def achicar(datos, lado):
    """El cuadrado del centro de la imagen, de `lado` píxeles, en PPM: lo que tkinter muestra.

    Lanza OSError si GDI+ no entiende el formato.
    """
    if not _ficha.value:
        _llamar("GdiplusStartup", ctypes.byref(_ficha), ctypes.byref(_Inicio(1)), None)
    flujo = shlwapi.SHCreateMemStream(datos, len(datos))
    if not flujo:
        raise OSError("SHCreateMemStream no pudo")
    original, chica, lienzo, ajustes = PUNTERO(), PUNTERO(), PUNTERO(), PUNTERO()
    try:
        _llamar("GdipCreateBitmapFromStream", PUNTERO(flujo), ctypes.byref(original))
        ancho, alto = wt.UINT(), wt.UINT()
        _llamar("GdipGetImageWidth", original, ctypes.byref(ancho))
        _llamar("GdipGetImageHeight", original, ctypes.byref(alto))
        # El cuadrado del centro: una de 16:9, como las de YouTube, pierde los costados.
        corte = min(ancho.value, alto.value)
        _llamar("GdipCreateBitmapFromScan0", lado, lado, 0, RGB_24, None, ctypes.byref(chica))
        _llamar("GdipGetImageGraphicsContext", chica, ctypes.byref(lienzo))
        _llamar("GdipSetInterpolationMode", lienzo, BICUBICA_FINA)
        _llamar("GdipSetPixelOffsetMode", lienzo, MEDIO_PIXEL)
        _llamar("GdipCreateImageAttributes", ctypes.byref(ajustes))
        _llamar("GdipSetImageAttributesWrapMode", ajustes, ESPEJAR, 0, False)
        _llamar(
            "GdipDrawImageRectRectI", lienzo, original, 0, 0, lado, lado,
            (ancho.value - corte) // 2, (alto.value - corte) // 2, corte, corte,
            EN_PIXELES, ajustes, None, None,
        )
        pixeles = _Pixeles()
        _llamar(
            "GdipBitmapLockBits", chica, ctypes.byref(_Rectangulo(0, 0, lado, lado)),
            SOLO_LEER, RGB_24, ctypes.byref(pixeles),
        )
        try:
            crudo = ctypes.string_at(pixeles.datos, pixeles.paso * lado)
        finally:
            _llamar("GdipBitmapUnlockBits", chica, ctypes.byref(pixeles))
    finally:
        if ajustes.value:
            gdiplus.GdipDisposeImageAttributes(ajustes)
        if lienzo.value:
            gdiplus.GdipDeleteGraphics(lienzo)
        for imagen in (chica, original):
            if imagen.value:
                gdiplus.GdipDisposeImage(imagen)
        _soltar(flujo)

    salida = bytearray(f"P6 {lado} {lado} 255\n".encode())
    for y in range(lado):
        renglon = bytearray(crudo[y * pixeles.paso : y * pixeles.paso + lado * 3])
        renglon[0::3], renglon[2::3] = renglon[2::3], renglon[0::3]  # de azul-verde-rojo a RGB
        salida += renglon
    return bytes(salida)

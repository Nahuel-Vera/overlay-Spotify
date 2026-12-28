"""Overlay Apps: versiones mínimas de tus programas, siempre a la vista."""

import sys

import actualizar
import inicio
from ventana import Aplicacion, mostrar_si_ya_esta_abierta

ATAJO_MOSTRAR = "Ctrl+Alt+M"  # ocultar o mostrar
ATAJO_CLICS = "Ctrl+Alt+T"  # activar o desactivar los clics


def main():
    if mostrar_si_ya_esta_abierta() or actualizar.instalar():
        return
    try:
        from musica import MiniMusica
    except ModuleNotFoundError as error:
        sys.exit(f"Falta la librería {error.name}. Abrí el programa con Iniciar.bat, que la instala.")

    inicio.renovar()
    app = Aplicacion(
        ATAJO_MOSTRAR, ATAJO_CLICS, actualizar.TITULO, oculta=inicio.ARGUMENTO in sys.argv
    )
    MiniMusica(app, actualizar.VERSION)
    actualizar.buscar()
    app.ejecutar()


if __name__ == "__main__":
    main()

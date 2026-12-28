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
    mini = MiniMusica(app, actualizar.VERSION)
    se_bajo_una_nueva = False

    def cerrar_para_actualizar():
        nonlocal se_bajo_una_nueva
        se_bajo_una_nueva = True
        app.salir()

    actualizar.buscar(
        lambda texto: app.encolar(lambda: mini.avisar_actualizacion(texto)),
        # Con una pausa, para que se llegue a leer el aviso.
        lambda: app.encolar(lambda: app.root.after(1500, app.encolar, cerrar_para_actualizar)),
    )
    app.ejecutar()
    if se_bajo_una_nueva:
        actualizar.pasar_a_la_nueva()


if __name__ == "__main__":
    main()

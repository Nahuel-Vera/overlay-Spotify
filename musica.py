"""Mini reproductor: título, artista, aleatorio, anterior / reproducir / siguiente y volumen.

Lee y controla la música con el mismo servicio de Windows que usan las teclas
multimedia, así que no necesita cuenta, contraseña ni la API de Spotify.
"""

import math
import os
import queue
import threading
import time
import tkinter as tk
from ctypes import wintypes as wt
from dataclasses import dataclass, replace
from tkinter import font as tkfont

import winrt.windows.foundation  # noqa: F401  (tipos que usa el módulo de abajo)
import winrt.windows.foundation.collections  # noqa: F401
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as GestorDeSesiones,
)
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as EstadoDeReproduccion,
)
from winrt.windows.storage.streams import DataReader

import inicio
import spotify
import volumen
from ventana import (
    CARPETA_DATOS, MONITOR_DEFAULTTONEAREST, GetDoubleClickTime, GetForegroundWindow,
    MiniVentana, MonitorFromPoint, SetForegroundWindow, info_del_monitor, redondear, sin_foco,
)

# Si esta app está abierta, el mini siempre la muestra. Si no, muestra lo que
# esté sonando en otro lado (YouTube en el navegador, VLC, etc.).
PREFERIDA = "spotify"

CADA_CUANTO_MIRAR_EL_VOLUMEN = 1  # segundos, solo con la ventana de PREFERIDA al frente


@dataclass(frozen=True)
class Cancion:
    app: str
    titulo: str = ""
    artista: str = ""
    sonando: bool = False
    puede_anterior: bool = False
    puede_siguiente: bool = False
    puede_aleatorio: bool = False
    aleatorio: bool = False
    posicion: float = 0.0  # segundos, en el instante `medida`
    medida: float = 0.0
    duracion: float = 0.0
    volumen: float | None = None  # de 0 a 1; None si la app todavía no abrió audio
    silenciada: bool = False

    def avance(self):
        """Fracción reproducida, de 0 a 1."""
        if self.duracion <= 0:
            return 0.0
        segundos = self.posicion + (time.time() - self.medida if self.sonando else 0)
        return max(0.0, min(1.0, segundos / self.duracion))


class Medios:
    """Sigue la sesión multimedia en un hilo propio, que duerme hasta que algo cambia.

    Llama a `al_cambiar(cancion)` desde ese hilo, con None si no hay nada abierto.
    """

    ACCIONES = {
        "anterior": "try_skip_previous_async",
        "reproducir": "try_toggle_play_pause_async",
        "siguiente": "try_skip_next_async",
    }

    def __init__(self, al_cambiar):
        self._al_cambiar = al_cambiar
        self._pedidos = queue.SimpleQueue()
        self._sesion = None
        self._suscripciones = []
        self._cancion = None
        self._vigilando = False
        self._al_cambiar_imagen = None
        self._hilo = threading.Thread(target=self._trabajar, daemon=True)
        self._hilo.start()

    def pedir(self, accion):
        """Una de ACCIONES, "volumen" para releerlo, o lo que arman los métodos de abajo."""
        self._pedidos.put(accion)

    def mezclar(self, aleatorio):
        self._pedidos.put(("aleatorio", aleatorio))

    def fijar_volumen(self, valor):
        self._pedidos.put(("fijar", valor))

    def silenciar(self, silencio):
        self._pedidos.put(("silenciar", silencio))

    def vigilar_volumen(self, vigilar):
        """Lo relee cada un rato, porque nadie avisa si se lo cambia desde la propia app."""
        self._pedidos.put(("vigilar", vigilar))

    def seguir_imagen(self, al_cambiar):
        """Llama ya a al_cambiar(bytes), y otra vez cada vez que cambia la imagen de lo que suena.

        Con bytes vacíos si la app no manda imagen. Con None, deja de hacerlo.
        """
        self._pedidos.put(("imagen", al_cambiar))

    def cerrar(self):
        self._pedidos.put("cerrar")
        self._hilo.join(2)

    def _avisar(self, pedido):
        return lambda *_: self._pedidos.put(pedido)

    def _trabajar(self):
        volumen.iniciar_hilo()
        gestor = GestorDeSesiones.request_async().get()
        ficha_sesiones = gestor.add_sessions_changed(self._avisar("sesion"))
        ficha_actual = gestor.add_current_session_changed(self._avisar("sesion"))
        pedidos = ["sesion"]
        while "cerrar" not in pedidos:
            reintento = None
            try:
                self._atender(gestor, pedidos)
            except OSError:
                # La app se cerró a mitad de una consulta. Se vuelve a buscar en un rato.
                self._soltar_sesion()
                self._publicar(None)
                reintento = 2
            pedidos = self._proximos_pedidos(reintento)
        self._soltar_sesion()
        gestor.remove_sessions_changed(ficha_sesiones)
        gestor.remove_current_session_changed(ficha_actual)

    def _proximos_pedidos(self, reintento):
        espera = reintento or (CADA_CUANTO_MIRAR_EL_VOLUMEN if self._vigilando else None)
        try:
            pedidos = [self._pedidos.get(timeout=espera)]
        except queue.Empty:
            return ["sesion" if reintento else "volumen"]
        # Los cambios llegan en ráfaga: se juntan para consultar una sola vez.
        while not self._pedidos.empty():
            pedidos.append(self._pedidos.get())
        return pedidos

    def _atender(self, gestor, pedidos):
        cancion = self._cancion
        # Al arrastrar llegan muchos volúmenes juntos: solo importa el último.
        ajustes = dict(p for p in pedidos if isinstance(p, tuple))
        self._vigilando = ajustes.get("vigilar", self._vigilando)
        if "imagen" in ajustes:
            self._al_cambiar_imagen = ajustes.pop("imagen")
            if self._al_cambiar_imagen:
                pedidos = [*pedidos, "cancion"]  # para mandarla ya
        if "sesion" in pedidos and self._elegir_sesion(gestor):
            pedidos = ["cancion", "estado", "tiempo"]
            ajustes = {}
            cancion = None
        if not self._sesion:
            self._publicar(None)
            return
        for pedido in pedidos:
            if pedido in self.ACCIONES:
                getattr(self._sesion, self.ACCIONES[pedido])().get()
        if "aleatorio" in ajustes:
            self._sesion.try_change_shuffle_active_async(ajustes["aleatorio"]).get()
        app = self._sesion.source_app_user_model_id
        control = spotify if spotify.controla(app) else volumen
        if "fijar" in ajustes:
            control.fijar(app, ajustes["fijar"])
        if "silenciar" in ajustes:
            control.silenciar(app, ajustes["silenciar"])

        cancion = cancion or Cancion(app=app)
        if "cancion" in pedidos:
            datos = self._sesion.try_get_media_properties_async().get()
            cancion = replace(cancion, titulo=datos.title, artista=datos.artist)
            if self._al_cambiar_imagen:
                self._al_cambiar_imagen(self._leer(datos.thumbnail))
        if "estado" in pedidos:
            info = self._sesion.get_playback_info()
            cancion = replace(
                cancion,
                sonando=info.playback_status == EstadoDeReproduccion.PLAYING,
                puede_anterior=info.controls.is_previous_enabled,
                puede_siguiente=info.controls.is_next_enabled,
                puede_aleatorio=info.controls.is_shuffle_enabled,
                aleatorio=bool(info.is_shuffle_active),  # None si la app no lo informa
            )
        if "estado" in pedidos or "tiempo" in pedidos:
            linea = self._sesion.get_timeline_properties()
            # Hay apps que no informan cuándo midieron y Windows devuelve el año 1601.
            medida = linea.last_updated_time
            cancion = replace(
                cancion,
                posicion=linea.position.total_seconds(),
                medida=medida.timestamp() if medida.year > 2000 else time.time(),
                duracion=linea.end_time.total_seconds(),
            )
        self._publicar(cancion)  # el volumen de Spotify tarda un poco más en llegar
        if ajustes or "volumen" in pedidos or "estado" in pedidos:
            if "fijar" in ajustes and not self._pedidos.empty():
                self._pedidos.put("volumen")  # se sigue arrastrando: se lee al terminar
                return
            nivel, silenciada = control.leer(app) or (None, False)
            self._publicar(replace(cancion, volumen=nivel, silenciada=silenciada))

    @staticmethod
    def _leer(imagen):
        if not imagen:
            return b""
        flujo = imagen.open_read_async().get()
        lector = DataReader(flujo)
        datos = bytearray(lector.load_async(flujo.size).get())
        lector.read_bytes(datos)
        return bytes(datos)

    def _publicar(self, cancion):
        if cancion != self._cancion:
            self._cancion = cancion
            self._al_cambiar(cancion)

    def _elegir_sesion(self, gestor):
        """Devuelve True si pasó a seguir una sesión distinta."""
        elegida = next(
            (s for s in gestor.get_sessions() if PREFERIDA in s.source_app_user_model_id.lower()),
            None,
        ) or gestor.get_current_session()
        if elegida == self._sesion:
            return False
        self._soltar_sesion()
        if not elegida:
            return False
        self._sesion = elegida
        self._suscripciones = [
            (elegida.remove_media_properties_changed,
             elegida.add_media_properties_changed(self._avisar("cancion"))),
            (elegida.remove_playback_info_changed,
             elegida.add_playback_info_changed(self._avisar("estado"))),
            (elegida.remove_timeline_properties_changed,
             elegida.add_timeline_properties_changed(self._avisar("tiempo"))),
        ]
        return True

    def _soltar_sesion(self):
        for desuscribir, ficha in self._suscripciones:
            try:
                desuscribir(ficha)
            except OSError:
                pass  # La app ya no existe.
        self._suscripciones = []
        self._sesion = None


class MiniMusica(MiniVentana):
    ANCHO, ALTO = 244, 68
    BLANCO, GRIS, APAGADO, VERDE = "#ffffff", "#b3b3b3", "#5a5a5a", "#1ed760"
    ICONOS = {
        "anterior": "\ue892",
        "reproducir": "\uf5b0",
        "pausa": "\uf8ae",
        "siguiente": "\ue893",
        "silencio": "\ue74f",
        "aleatorio": "\ue8b1",
        "candado": "\ue72e",
        "candado_abierto": "\ue785",
        "chinche": "\ue718",
        "chinche_puesta": "\ue840",
    }
    # Estos quedan verdes mientras están activados, no al pasarles el mouse.
    INTERRUPTORES = {"aleatorio", "candado", "chinche"}
    SOLO_PISTAS = frozenset({"candado", "anterior", "siguiente"})
    PARLANTES = "\ue992\ue993\ue994\ue995"  # de sin sonido a volumen alto
    PASO_RUEDA = 0.05

    def __init__(self, app, version=None):
        # Antes que el resto: el menú se arma dentro de super().__init__.
        self._con_spotify = tk.BooleanVar(app.root)
        self._spotify_abierto = False
        self._imagen = None  # la ventanita con la imagen, mientras se ve
        super().__init__(app, "musica", self.ANCHO, self.ALTO)
        self.cancion = None
        self._reloj = None
        self._volumen = None  # lo que muestra el deslizador
        self._aviso = None  # reloj del "Volumen 80 %" que tapa un momento al artista
        self._ultimo_candado = 0.0
        self.zonas_fijas = {"candado"}
        self._version = version or ""  # desde el código no hay número
        self._dibujar()
        if self._preferencias.get("fijo"):
            self.fijar(True)
        self.actualizar(None)
        self.medios = Medios(lambda c: app.encolar(lambda: self.actualizar(c)))
        self.al_cambiar_ventana_activa()
        app.al_salir.append(self.medios.cerrar)

    def _dibujar(self):
        px, lienzo = self.px, self.lienzo
        self._fuente_titulo = tkfont.Font(family="Segoe UI Semibold", size=-px(13))
        self._fuente_artista = tkfont.Font(family="Segoe UI", size=-px(12))
        familias = tkfont.families(self.top)
        iconos = "Segoe Fluent Icons" if "Segoe Fluent Icons" in familias else "Segoe MDL2 Assets"

        margen = px(12)
        self._ancho_artista = self.ancho - 2 * margen
        self._ancho_titulo = self._ancho_artista - px(42)  # deja lugar a chinche y candado
        self._item_titulo = lienzo.create_text(
            margen, px(14), anchor="w", font=self._fuente_titulo, fill=self.BLANCO
        )
        self._item_artista = lienzo.create_text(
            margen, px(30), anchor="w", font=self._fuente_artista, fill=self.GRIS
        )

        renglon = px(50)
        self._botones = {}
        for nombre, x, tamano in (
            ("aleatorio", 20, 14), ("anterior", 50, 14), ("reproducir", 80, 18),
            ("siguiente", 110, 14), ("parlante", 144, 14),
        ):
            self._botones[nombre] = lienzo.create_text(
                px(x), renglon, text=self.ICONOS.get(nombre, ""), font=(iconos, -px(tamano))
            )
            self.zonas[nombre] = (px(x - 15), px(38), px(x + 15), px(63))
        for nombre, x in (("chinche", 39), ("candado", 15)):  # desde la derecha
            self._botones[nombre] = lienzo.create_text(
                self.ancho - px(x), px(14), font=(iconos, -px(12))
            )
            self.zonas[nombre] = (self.ancho - px(x + 12), 0, self.ancho - px(x - 12), px(27))
        # El mismo puntito que pone Spotify debajo del botón cuando está activado.
        self._punto_aleatorio = lienzo.create_oval(
            px(18), px(59), px(22), px(63), fill=self.VERDE, width=0, state="hidden"
        )

        self._riel = (px(162), self.ancho - margen)
        grosor = px(4) // 2
        self._riel_y = (renglon - grosor, renglon + grosor)
        lienzo.create_rectangle(
            self._riel[0], self._riel_y[0], self._riel[1], self._riel_y[1], fill="#404040", width=0
        )
        self._item_volumen = lienzo.create_rectangle(0, 0, 0, 0, width=0)
        # Algo más grande que el riel, para agarrarlo fácil. No tanto como para
        # cambiar el volumen sin querer al mover la ventana.
        self.zonas["volumen"] = (px(159), px(42), self.ancho, px(59))
        self.deslizables.add("volumen")
        self._item_version = lienzo.create_text(
            self._riel[1], px(59), anchor="e", text=self._version,
            font=("Segoe UI", -px(9)), fill=self.APAGADO,
        )

        self._barra_y = self.alto - px(3)
        lienzo.create_rectangle(0, self._barra_y, self.ancho, self.alto, fill="#333333", width=0)
        self._item_avance = lienzo.create_rectangle(0, 0, 0, 0, fill=self.GRIS, width=0)

    # --- Acciones ---------------------------------------------------------

    def armar_menu(self, menu):
        menu.add_command(command=self._alternar_imagen)  # la etiqueta, en al_abrir_menu
        self._entrada_imagen = menu.index("end")
        menu.add_command(label="Abrir Spotify", command=self.abrir_spotify)
        menu.add_checkbutton(
            label="Iniciar con Spotify", variable=self._con_spotify,
            command=lambda: self._con_spotify.set(inicio.activar(self._con_spotify.get())),
        )

    def al_abrir_menu(self):
        self.menu.entryconfigure(
            self._entrada_imagen, label="Ocultar imagen" if self._imagen else "Ver imagen",
            state="normal" if self.cancion else "disabled",
        )
        # Se pudo activar o desactivar desde el Administrador de tareas.
        self._con_spotify.set(inicio.activado())

    def _alternar_imagen(self):
        if self._imagen:
            self._cerrar_imagen()
        else:
            self._imagen = VentanaImagen(self, self._cerrar_imagen)
            self.medios.seguir_imagen(
                lambda datos: self.app.encolar(lambda: self._poner_imagen(datos))
            )

    def _poner_imagen(self, datos):
        if self._imagen and not self._imagen.poner(datos):
            # Un formato que tkinter no sabe mostrar: que lo abra el visor de Windows.
            self._cerrar_imagen()
            abrir_con_el_visor(datos)

    def _cerrar_imagen(self):
        if self._imagen:
            self.medios.seguir_imagen(None)
            self._imagen.cerrar()
            self._imagen = None

    @staticmethod
    def abrir_spotify():
        try:
            os.startfile("spotify:")
        except OSError:
            pass  # Spotify no está instalado.

    def avisar_actualizacion(self, texto):
        """Lo muestra en chiquito, en lugar de la versión. None: vuelve la versión."""
        self.lienzo.itemconfigure(
            self._item_version, text=texto or self._version,
            fill=self.GRIS if texto else self.APAGADO,
        )

    def al_tocar(self, zona):
        if zona == "candado":
            self._tocar_candado()
        elif zona == "chinche":
            self.fijar(not self.fijo)
        elif not self.cancion:
            return
        elif zona == "parlante":
            self.medios.silenciar(not self.cancion.silenciada)
        elif zona == "aleatorio":
            self.medios.mezclar(not self.cancion.aleatorio)
        else:
            self.medios.pedir(zona)

    def _tocar_candado(self):
        """Un clic bloquea o desbloquea todo. Dos seguidos dejan solo cambiar de canción."""
        # No sirve el doble clic de tkinter: entre uno y otro cambia la ventana que los recibe.
        ahora = time.monotonic()
        es_doble = ahora - self._ultimo_candado <= GetDoubleClickTime() / 1000
        self._ultimo_candado = 0.0 if es_doble else ahora
        if es_doble:
            self.limitar_clics(self.SOLO_PISTAS)
        else:
            self.recibir_clics(not self.recibe_clics)

    def al_cambiar_los_clics(self):
        self._pintar_volumen(silenciada=bool(self.cancion and self.cancion.silenciada))
        self._pintar_botones()

    def al_deslizar(self, zona, x):
        inicio, fin = self._riel
        self._cambiar_volumen((x - inicio) / (fin - inicio))

    def al_girar_la_rueda(self, pasos):
        if self._volumen is not None:
            self._cambiar_volumen(self._volumen + pasos * self.PASO_RUEDA)

    def al_entrar(self):
        # Pudo cambiar desde la app o desde el mezclador de Windows, que no avisan.
        self.medios.pedir("volumen")

    def al_cambiar_ventana_activa(self):
        al_frente = PREFERIDA in volumen.programa_de(GetForegroundWindow())
        self.medios.vigilar_volumen(self.app.visible and al_frente)

    def _cambiar_volumen(self, valor):
        if self._volumen is None:
            return
        self._volumen = max(0.0, min(1.0, valor))
        self._pintar_volumen(silenciada=False)  # sin esperar a Windows, para que sea fluido
        self.lienzo.itemconfigure(
            self._item_artista, text=f"Volumen {round(self._volumen * 100)} %"
        )
        if self._aviso:
            self.top.after_cancel(self._aviso)
        self._aviso = self.top.after(1200, self._quitar_aviso)
        self.medios.fijar_volumen(self._volumen)

    def _quitar_aviso(self):
        self._aviso = None
        self.actualizar(self.cancion)

    def al_resaltar(self, zona, resaltada):
        if zona in self._botones:
            self._pintar_boton(zona, resaltada)

    def mostrar(self):
        super().mostrar()
        self._mover_barra()
        self.al_cambiar_ventana_activa()

    def ocultar(self):
        super().ocultar()
        self.medios.vigilar_volumen(False)
        self._cerrar_imagen()

    # --- Dibujo -----------------------------------------------------------

    def actualizar(self, cancion):
        self.cancion = cancion
        if cancion:
            titulo, artista = cancion.titulo or "Sin título", cancion.artista
        else:
            titulo, artista = "Nada sonando", "Clic derecho para abrir Spotify"
        self.lienzo.itemconfigure(
            self._item_titulo, text=self._recortar(titulo, self._fuente_titulo, self._ancho_titulo)
        )
        if not self._aviso:
            self.lienzo.itemconfigure(
                self._item_artista,
                text=self._recortar(artista, self._fuente_artista, self._ancho_artista),
            )
        self.lienzo.itemconfigure(
            self._botones["reproducir"],
            text=self.ICONOS["pausa" if cancion and cancion.sonando else "reproducir"],
        )
        self.lienzo.itemconfigure(
            self._punto_aleatorio, state="normal" if cancion and cancion.aleatorio else "hidden"
        )
        # Mientras se cambia el volumen manda la mano: lo que llega puede ser de un paso anterior.
        if not self.deslizando and not self._aviso:
            self._volumen = cancion.volumen if cancion else None
            self._pintar_volumen(silenciada=bool(cancion and cancion.silenciada))
        self._pintar_botones()
        self._mover_barra()
        if not cancion:
            self._cerrar_imagen()
        self._seguir_a_spotify(cancion)

    def _seguir_a_spotify(self, cancion):
        """Con "Iniciar con Spotify", aparece cuando se abre Spotify y se oculta al cerrarlo."""
        # Spotify es la preferida: si está abierto, la canción es siempre la suya.
        abierto = bool(cancion and PREFERIDA in cancion.app.lower())
        if abierto == self._spotify_abierto:
            return
        self._spotify_abierto = abierto
        if inicio.activado():
            if abierto:
                self.app.mostrar()
            else:
                self.app.ocultar()

    def _pintar_botones(self):
        self.lienzo.itemconfigure(
            self._botones["candado"],
            text=self.ICONOS["candado_abierto" if self.recibe_clics else "candado"],
        )
        self.lienzo.itemconfigure(
            self._botones["chinche"],
            text=self.ICONOS["chinche_puesta" if self.fijo else "chinche"],
        )
        for nombre in self._botones:
            self._pintar_boton(nombre, nombre == self._zona_resaltada)

    def _pintar_boton(self, nombre, resaltado):
        c = self.cancion
        disponible = nombre in ("candado", "chinche") or c and {
            "aleatorio": c.puede_aleatorio,
            "anterior": c.puede_anterior,
            "reproducir": True,
            "siguiente": c.puede_siguiente,
            "parlante": self._volumen is not None,
        }[nombre]
        if not disponible or not self.zona_viva(nombre):
            color = self.APAGADO
        elif nombre in self.INTERRUPTORES:
            activado = {
                "aleatorio": bool(c and c.aleatorio),
                "candado": self._zonas_vivas == self.SOLO_PISTAS,
                "chinche": self.fijo,
            }[nombre]
            color = self.VERDE if activado else self.BLANCO if resaltado else self.GRIS
        elif resaltado:
            color = self.VERDE
        else:
            color = self.BLANCO if nombre == "reproducir" else self.GRIS
        self.lienzo.itemconfigure(self._botones[nombre], fill=color)

    def _pintar_volumen(self, silenciada):
        nivel = self._volumen or 0.0
        if silenciada:
            icono = self.ICONOS["silencio"]
        else:
            icono = self.PARLANTES[min(3, math.ceil(nivel * 3))]
        self.lienzo.itemconfigure(self._botones["parlante"], text=icono)
        inicio, fin = self._riel
        self.lienzo.coords(
            self._item_volumen,
            inicio, self._riel_y[0], inicio + round((fin - inicio) * nivel), self._riel_y[1],
        )
        self.lienzo.itemconfigure(
            self._item_volumen,
            fill=self.APAGADO if silenciada or not self.zona_viva("volumen") else self.BLANCO,
        )

    def _mover_barra(self):
        if self._reloj:
            self.top.after_cancel(self._reloj)
            self._reloj = None
        avance = self.cancion.avance() if self.cancion else 0
        self.lienzo.coords(
            self._item_avance, 0, self._barra_y, round(self.ancho * avance), self.alto
        )
        # El único reloj del programa: una vez por segundo, y solo si suena algo y se ve.
        if self.cancion and self.cancion.sonando and self.cancion.duracion and self.app.visible:
            self._reloj = self.top.after(1000, self._mover_barra)

    @staticmethod
    def _recortar(texto, fuente, ancho):
        if fuente.measure(texto) <= ancho:
            return texto
        while texto and fuente.measure(texto + "…") > ancho:
            texto = texto[:-1]
        return texto.rstrip() + "…"


class VentanaImagen:
    """La imagen de lo que suena, como la tapa del disco, arriba del mini. Se cierra con un clic.

    Igual que el mini, no toma el foco: así no minimiza el juego que esté al frente.
    """

    LADO = 300  # lo más grande que se muestra, a escala 100 %; Spotify las manda de 300
    SEPARACION = 8

    def __init__(self, mini, al_cerrar):
        self._mini = mini
        self._foto = None  # tkinter borra las imágenes que nadie guarda
        activa = GetForegroundWindow()
        self.top = tk.Toplevel(mini.app.root, bg=mini.FONDO)
        self.top.withdraw()  # hasta saber dónde va, para que no aparezca un momento en otro lado
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self._etiqueta = tk.Label(
            self.top, bg=mini.FONDO, fg=mini.GRIS, bd=0, cursor="hand2",
            font=("Segoe UI", -mini.px(12)),
        )
        self._etiqueta.pack()
        self._etiqueta.bind("<ButtonRelease-1>", lambda _: al_cerrar())
        self._mostrar_texto("Cargando…")
        self.top.deiconify()
        hwnd = sin_foco(self.top)
        redondear(hwnd)
        if GetForegroundWindow() in (hwnd, None):  # tkinter la activa al mostrarla
            SetForegroundWindow(activa)

    def poner(self, datos):
        """Muestra esa imagen. Devuelve False si tkinter no entiende el formato."""
        if not datos:
            self._mostrar_texto("Sin imagen")
            return True
        try:
            foto = tk.PhotoImage(master=self.top, data=datos)
        except tk.TclError:
            return False
        # Si es más grande, se achica. tkinter solo sabe hacerlo por un número entero.
        veces = math.ceil(max(foto.width(), foto.height()) / self._mini.px(self.LADO))
        self._foto = foto.subsample(veces) if veces > 1 else foto
        self._etiqueta.configure(image=self._foto, padx=0, pady=0)
        self._ubicar()
        return True

    def cerrar(self):
        self.top.destroy()

    def _mostrar_texto(self, texto):
        self._foto = None
        px = self._mini.px
        self._etiqueta.configure(image="", text=texto, padx=px(16), pady=px(12))
        self._ubicar()

    def _ubicar(self):
        """Arriba del mini, alineada a su derecha. Si arriba no entra, abajo."""
        self.top.update_idletasks()
        ancho, alto = self.top.winfo_reqwidth(), self.top.winfo_reqheight()
        mini = self._mini
        x, y = mini.top.winfo_x(), mini.top.winfo_y()
        separacion = mini.px(self.SEPARACION)
        info = info_del_monitor(MonitorFromPoint(wt.POINT(x, y), MONITOR_DEFAULTTONEAREST))
        arriba = info.rcMonitor.top if info else 0
        izquierda = info.rcMonitor.left if info else 0
        nueva_y = y - separacion - alto
        if nueva_y < arriba:
            nueva_y = y + mini.alto + separacion
        self.top.geometry(f"+{max(izquierda, x + mini.ancho - ancho)}+{nueva_y}")


def abrir_con_el_visor(datos):
    extension = {b"\xff\xd8": ".jpg", b"BM": ".bmp", b"GI": ".gif", b"RI": ".webp"}.get(
        datos[:2], ".png"
    )
    CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
    ruta = CARPETA_DATOS / f"imagen{extension}"
    ruta.write_bytes(datos)
    os.startfile(ruta)

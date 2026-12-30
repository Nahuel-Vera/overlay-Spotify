# Overlay Apps

Mini reproductor flotante para Windows. Muestra lo que está sonando (Spotify, o lo que
suene en otra app) siempre a la vista, también arriba de los juegos, con anterior,
reproducir, siguiente, aleatorio y volumen.

## Instalar

Bajá `OverlayApps.exe` de la [última versión](../../releases/latest) y abrilo. No hace
falta instalar nada más.

Como el programa no está firmado, Windows puede avisar que es de un editor desconocido:
"Más información" y "Ejecutar de todas formas".

Al abrirlo busca si hay una versión nueva, y abajo a la derecha dice "Buscando
actualizaciones…". Si hay, pregunta si querés actualizar. Si decís que sí, la baja
mostrando cuánto falta, reemplaza a la vieja, se cierra y se vuelve a abrir ya
actualizado. Si decís que no, sigue con la que tenés y pregunta de nuevo la próxima vez
que lo abras. Si la nueva no arranca, vuelve a la anterior.

La versión que tenés se ve en chiquito abajo a la derecha del mini, por ejemplo
"v1.0.3". También aparece al pasar el mouse por el ícono de Overlay Apps junto al reloj.

## Usar

- A la izquierda, la tapa del disco (o la imagen que mande la app que suena). Se saca
  y se vuelve a poner con "Mostrar imagen" en el clic derecho.
- Se arrastra desde cualquier parte. Clic derecho: mostrar imagen, abrir Spotify,
  iniciar con Spotify, opacidad, minimizar y cerrar.
- Iniciar con Spotify: al prender la PC el programa queda esperando, oculto junto al
  reloj. Aparece cuando abrís Spotify y se oculta cuando lo cerrás. Cerrarlo con el clic
  derecho no lo cierra del todo: vuelve a esperar y aparece la próxima vez que abras
  Spotify, sin reiniciar la PC. Del todo se cierra con el menú del ícono. Figura como
  "Overlay Apps" en las aplicaciones de inicio del Administrador de tareas: activarlo o
  desactivarlo ahí es lo mismo que tildar o destildar la opción.
- Chinche: lo deja fijo; solo responden los botones y el resto deja pasar los clics.
- Candado: bloquea todo menos el propio candado. Dos clics seguidos: solo anterior y
  siguiente.
- `Ctrl+Alt+M` lo oculta o lo muestra. `Ctrl+Alt+T` activa o desactiva los clics.
- La configuración queda en `%LOCALAPPDATA%\OverlayApps`.

##En la app

<img width="244" height="69" alt="image" src="https://github.com/user-attachments/assets/2c749911-bf07-4e68-8c0d-242a2d60b101" />
<br>
<img width="451" height="267" alt="image" src="https://github.com/user-attachments/assets/05748744-0f2e-4de1-b4de-50f6dfe4bbe8" />

Y al precionar click derecho da todas las opciones

## Desde el código

Con Python 3.14 instalado, abrí `Iniciar.bat`: la primera vez instala lo que falta.
Así no se actualiza solo.

Para armar el `.exe`:

```
pip install -r empaquetar/requisitos.txt
pyinstaller empaquetar/OverlayApps.spec
```

## Publicar una versión

Cada cambio que llega a `main` se compila, se prueba y se publica solo
([publicar.yml](.github/workflows/publicar.yml)). Solo pueden hacerlo quienes tienen
permiso de escritura en el repositorio.

Para deshacer una versión con problemas, revertí el cambio y subilo: sale una versión
nueva con el código anterior. Borrar la publicación no alcanza, porque las PC que ya la
bajaron no vuelven a un número menor.

---
name: blender-render
description: Renderiza y exporta desde Blender - imágenes finales o vistas rápidas de revisión, secuencias de animación, y modelos en GLB/glTF, FBX, OBJ, STL (impresión 3D), PLY o USD. Úsala cuando el usuario diga "renderiza", "saca una imagen", "muéstrame cómo quedó", "haz un render en Cycles", "exporta a glb / fbx / stl", "pásalo a Unity / Unreal / la web", "prepáralo para un juego", "hazlo más liviano", "pocos polígonos", "con LODs", "con colisiones", "para imprimir en 3D", "renderiza la animación", "hazme un video / un mp4".
---

# Renderizar y exportar desde Blender

Requiere conexión (`blender-connect`): en vivo o con `-File`. **blender-cli** está definido en `blender-setup`.

En vivo, `render` y `export` guardan una copia del archivo abierto y trabajan sobre ella con Blender
en segundo plano: **el Blender del usuario no se congela** y su archivo no cambia.

## Imágenes
`blender-cli render -Path salida.png [opciones]` (`.jpg` también):

| Opción | Para qué |
|---|---|
| `-Preview` | Vista de revisión rápida: Workbench, 50 %, con sombras. Úsala para comprobar tu trabajo |
| `-View iso\|front\|back\|right\|left\|top` | Cámara temporal que encuadra la escena desde ese lado (no queda en el archivo). También una dirección propia: `-View "0.9,0.5,0.25"` (de dónde mira, p. ej. tres cuartos por detrás) |
| `-Objects a,b` | Con `-View` o sin cámara: encuadra solo esos objetos |
| `-Engine eevee\|cycles\|workbench` | EEVEE es rápido y bonito; Cycles, fotorrealista y lento |
| `-Samples N` | Calidad: EEVEE 32-64 bastan; Cycles 128-512 (más = menos ruido, más tiempo) |
| `-Resolution 1920x1080`, `-Percentage 50` | Tamaño de la imagen |
| `-Camera nombre`, `-Frame N`, `-Transparent` | Otra cámara, otro fotograma, fondo transparente (PNG) |
| `-Ortho` | Con `-View`: cámara ortográfica (sin perspectiva), justo de frente en `front`/`back`/`right`/`left`. Para comparar con planos y vistas dibujadas |

**Look retro de 32 bits**: `-Retro [-RetroWidth 320] [-RetroScale 4]` renderiza chico (320 de ancho,
con el formato de la escena), pasa el color a 15 bits (5 por canal) con tramado ordenado y amplía x4
con píxeles duros. Vale también con `-Animation` (procesa cada fotograma). Combínalo con texturas
`pixels` y sombreado plano (ver `blender-model`).

Sin cámara en la escena, se crea una temporal en vista `iso`. Siempre **lee la imagen** antes de
enseñarla: si algo se ve mal, corrígelo con `blender-model` y vuelve a renderizar.
Avisa el tiempo antes de un render largo (Cycles a 1080p con 256 muestras puede tardar minutos).

## Comparar con una referencia
`blender-cli compare -Reference ref.png -Path comparar.png [-View front|...] [-Objects a,b] [-Ortho] [-Camera n] [-Preview]`
renderiza con fondo transparente y el formato de la referencia, detecta la figura en las dos imágenes
(en la referencia la separa del fondo, también de un visor con degradado y cuadrícula) y **alinea** el
render: misma altura de figura, centrado y apoyado en la misma base, con un ajuste fino de hasta 0.25 % del
alto para que el redondeo a píxeles no cambie el parecido. Entrega una imagen con tres
paneles: referencia | render alineado | siluetas superpuestas (cian = referencia, magenta = render),
con guías cada 10 % del alto de la figura. Y medidas en `alignment`:
- `silhouetteIoU` (0-1): cuánto coinciden las siluetas; sirve para ver si una vuelta mejoró.
- `aspectReference` / `aspectRender`: ancho/alto de la figura.
- `widthByGuideReference` / `widthByGuideRender`: ancho de la figura en cada décimo de su alto, de
  abajo arriba, en fracción del alto. Compáralos guía a guía: «en la 7 la referencia mide 0.61 y el render 0.54».
- `zByGuide`: la altura del mundo (m) de lo que se ve en cada décimo de la figura (10 valores, de abajo
  arriba), calculada con los vértices reales proyectados por la cámara, así que vale en perspectiva.
- `edgesByGuide`: en cada décimo, qué pieza forma el borde izquierdo y cuál el derecho. Es la respuesta
  directa a «¿qué hace ancha esta guía?».

**Ángulo de cámara**: usa `-View` con el lado de la referencia si lo sabes (`front`, `iso`, `"0.5,-1,0.2"`).
Si no, `-FitView` prueba 33 ángulos (azimut -75° a 75°, elevación 0-30°) con renders rápidos de silueta y
usa el que más se parece; `fitView` en la respuesta dice cuál y los tres mejores. Tarda ~35 s. Funciona
bien con figuras asimétricas (una cola o un arma de un lado). En figuras casi simétricas la silueta
distingue poco el ángulo (los mejores difieren en centésimas): entonces elige tú el lado mirando la
imagen (hacia dónde apunta el hocico, qué brazo se ve más).

**Varias vistas**: repite `-Reference` y `-View` en orden (`-Reference a.png -Reference perfil.png -View
"0.4,-1,0.2" -View right`). Hace una comparación por vista (`comparar_1.png`, `comparar_2.png`) y
devuelve `views` con el IoU de cada una y `meanIoU`.

**Solo unas piezas**: con `-Objects` solo esas cuentan como figura: las demás mallas (un piso, una mesa,
el fondo) se ocultan mientras se renderiza. **Vistas dibujadas o planos**: agrega `-Ortho`; en
perspectiva la base y la boca de un objeto se ven desde arriba y el IoU baja aunque el modelo esté bien
(la regadera del ejemplo: 0.91 en perspectiva, 0.99 en ortográfica).

`-NoAlign` (sin alinear), `-NoOverlay` (sin panel de siluetas), `-NoGuides`. Úsalo en cada vuelta de un
trabajo con referencia (ver `blender-model`) y describe las diferencias con estas medidas, no de memoria.

**Cómo separa la figura**: se queda con la región más grande y con las partes sueltas que midan al
menos el 10 % de ella, conserva las partes finas y las que quedan separadas en una misma fila (dientes,
cuernos, dedos, un brazo despegado del torso) y borra líneas de hasta 2 px (cuadrícula del visor).
**Huecos** (`-Holes`): con `fill` (por defecto) tapa los huecos cerrados y las zonas interiores que
solo se abren al fondo por una rendija de ~6 px, en la referencia y en el render por igual: así una
zona del mismo color que el fondo (una barriga blanca sobre fondo blanco) no cuenta como agujero.
Con `keep` los conserva: úsalo para piezas con agujeros reales (engranajes, logos, una dona). `fit`
acepta el mismo `-Holes`.

Si la referencia tiene varias vistas o barras del programa, recórtala antes a una sola vista: una
segunda figura o un panel grande en la imagen entran en la silueta. Desde 1.11 la silueta es más fiel
y el IoU suele salir unas centésimas más alto que con versiones anteriores para el mismo modelo
(no compares números entre versiones).

## Animación
`blender-cli render -Path carpeta/toma.png -Animation [-Frames 1-120]` deja `toma_0001.png`, `toma_0002.png`...
(`pattern` en la respuesta) y un registro, `toma_render.json`, con lo que ya está hecho. Si va a tardar más de un minuto:

1. **Estima**: `-Animation -Estimate` dibuja el primero, el del medio y el último, y responde `secondsPerFrame`,
   `etaMinutes` y `diskNeededMB`. **Lee esas tres imágenes** antes de seguir y dile al usuario cuánto va a tardar.
   No se pierden: ya son parte de la animación.
2. **Dibuja por tramos**: `-Animation -Resume -MaxMinutes 8` para solo, entre dos fotogramas. Repite la misma orden hasta
   que `complete` sea `true`. Si se corta la luz o cierran Blender, `-Resume` sigue donde quedó.
3. **Mira `suspicious`** al terminar: fotogramas que no se parecen a sus vecinos cuando estos sí se parecen entre sí (un
   destello, una sombra que falta), en blanco o ilegibles. Ábrelos junto al de antes y el de después: puede ser a propósito
   (una luz que parpadea). Los malos se rehacen con `-Animation -Redraw 12,40`.

- Usa en todas las llamadas las mismas opciones (`-Frames`, `-Resolution`, `-Engine`, `-Samples`...): si cambian, o cambia la
  escena, `-Resume` se niega, porque mezclaría dos películas. Entonces dibújala entera, sin `-Resume`.
- Sin `-Resume` empieza de cero y reemplaza los fotogramas que hubiera con ese nombre: para otra versión usa otro nombre.
- Dos Blender no pueden dibujar la misma animación a la vez; el segundo lo dice.
- Si avisa que a EEVEE no le alcanzó la memoria para las sombras (rayas, luz que atraviesa paredes), agrega `-ShadowPool 1024`.
- Con telas, partículas o cuerpos rígidos, retomar tiene que recalcular los fotogramas anteriores: tarda un poco más en
  arrancar. Lo más seguro es guardar antes la simulación en caché.

### Un video (MP4), con su sonido
`blender-cli render -Path carpeta/toma.mp4 [-Sound sonido.json] [opciones]` hace lo mismo y al final une todo en un MP4 (H.264 y AAC), con
el propio Blender: no hace falta ffmpeg. `-Sound` es el spec de `sound` (`references/sonido.md` de `blender-model`) o un audio ya hecho.
- Los fotogramas quedan en `toma_fotogramas/`: valen `-Estimate`, `-MaxMinutes`, `-Resume` y `-Redraw`, igual que arriba. El video sale cuando
  `complete` es `true`, y la respuesta trae `video` (duración, tamaño, bytes).
- **Para cambiar solo el sonido**, repite la orden con `-Resume`: no vuelve a dibujar nada.
- El ancho y el alto tienen que ser pares. Un MP4 no lleva transparencia: para eso, los PNG.
- Si la escena tiene planos (`shots`, `references/planos.md` de `blender-model`), cada fotograma se dibuja con la cámara del suyo, también con
  `-Frame N`. `-Camera` y `-View` mandan sobre los planos.

## Exportar modelos
`blender-cli export -Path modelo.<ext> [-Objects a,b]` (sin `-Objects`, toda la escena; los
modificadores se aplican en el archivo exportado, no en el `.blend`):

| Extensión | Para |
|---|---|
| `.glb` / `.gltf` | Web (three.js, model-viewer), AR, Godot. Lleva materiales PBR y animación |
| `.fbx` | Unity, Unreal. Lleva animación |
| `.obj` | Intercambio general |
| `.stl` | Impresión 3D. Revisa antes que la pieza sea cerrada y esté en milímetros correctos (1 m de Blender = 1000 mm) |
| `.ply`, `.usd/.usdc/.usdz` | Escaneo y nubes de puntos; USD para pipelines y AR de Apple |

**Para un juego o la web**: agrega `-Game` (GLB, glTF o FBX). Aligera el modelo midiendo que no se note, lleva el desgaste de
`surface` en imágenes y, si se piden, hace copias para ver de lejos (`-Lods 2`) y formas de choque (`-Collision`). Es lo normal
cuando el destino es un juego o una página; lee antes [references/juegos.md](references/juegos.md). Para imprimir en 3D, no.

**Animación (GLB, glTF y FBX)**
- Un personaje de `rig`: un clip por movimiento, con su nombre (en FBX algunos programas muestran `Esqueleto|Caminar`). Para
  llevarte solo el personaje, sin piso, luces ni cámara, basta el esqueleto: `-Objects EsqueletoBrizna`.
- Una escena sin esqueleto (`motion`, `keys`, `walk`): una sola animación, `Scene`, con todos los objetos a la vez.
- Verificado exportando y volviendo a abrir en Blender: los clips llegan iguales a menos de medio milímetro. **No está probado
  dentro de Unity ni de Unreal**: dilo, y pide que lo miren allí (escala y ejes) antes de darlo por bueno.
- Un juego suele querer los clips en el lugar: `"travel": false` en `walk`, `run` y `jump`.

Cuéntale al usuario dónde quedó cada archivo y su tamaño.

No le muestres comandos al usuario salvo que lo pida.

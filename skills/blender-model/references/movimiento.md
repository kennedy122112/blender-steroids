<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Movimiento con ecuaciones (`motion`)
Para todo lo que oscila, rebota, cuelga o se bambolea, **no inventes claves**: en una entrada de
`animation` pon `motion` en vez de `keys`, con `property` (`location`, `rotation` en grados, `scale` o
`data.x`), `axis` (x/y/z) y `frames` (por defecto los de la escena). Se calcula un valor por fotograma y
se hornea como claves lineales en ese único canal, **sumado a su valor de reposo** (el que tenía la
primera vez; repetir `build` no lo corre ni duplica claves). Los otros ejes y animaciones no se tocan.

| kind | Para qué | Parámetros |
|---|---|---|
| `oscillate` | Cinemático: alas, ventiladores, respirar, flotar, una señal que parpadea | `frequency` (Hz), `amplitude`, `phase` (grados), `offset` |
| `noise` | Cinemático: variación suave y sin patrón (una llama, un motor, viento, un temblor) | `frequency` (Hz, sus componentes van de f/2 a 2f), `amplitude` (el máximo exacto), `seed` (otra semilla, otro ruido; la misma, el mismo), `offset` |
| `spring` | Simulado: rebota y se asienta (un golpe, una caída, un *squash*) | `frequency` + `dampingRatio` (0 sin pérdida, 1 crítico), o `mass` + `stiffness` + `damping`; `initial`, `velocity`, `force` |
| `pendulum` | Simulado: péndulo real, también con ángulos grandes | `length` (m), `initial` (grados), `velocity`, `damping`, `gravity` (9.81) |
| `follow` | Simulado: movimiento secundario (antenas, orejas, colas, cables) que sigue a otro objeto con retraso y rebote | `leader` (objeto), `leaderAxis` (eje de su aceleración en el mundo), `frequency`, `dampingRatio` (0.3), `gain` (grados o m que se inclina por cada m/s² del guía) |
| `fall` | Exacto: cae, rebota y queda en su sitio | `height` (m sobre donde queda), `bounce` (0 no rebota; pelota 0.7, madera 0.3, plato 0.2), `delay` (s), `gravity` |
| `rock` | Exacto: un plato, una moneda o un vaso que se mece sobre su borde hasta quedar plano | `initial` (grados, hasta 35), `radius` (m, del apoyo), `keep` (0.75; más alto, más dura), `delay` |
| `snap` | Exacto: se cierra acelerando y rebota un poco (tapa, puerta, imán) | `initial` (desde dónde, con signo), `duration` (s, 0.3), `bounce` (0.2), `delay` |
| `slide` | Exacto: se desliza y la fricción lo frena en su sitio | `velocity` (m/s, con signo), `friction` (0.3; hielo 0.03, madera 0.35), `delay` |
| `knock` | Exacto: tiembla con cada golpe de otro objeto, más cuanto más fuerte | `leader` (el que golpea), `frequency`, `dampingRatio` (0.15), `gain` (grados o m por cada unidad de velocidad del golpe) |

- **Caídas y golpes** (`examples/caidas.json`): modela cada cosa **donde termina**; el movimiento la lleva desde el principio
  hasta ahí. Lo que cae no se anima con claves suaves: algo que frena en el aire parece flotar.
  - La respuesta trae `hits`: fotograma y velocidad de cada golpe. Úsalos para otra animación; el sonido (`sound`, [sonido.md](sonido.md)) los lee solo. Cada golpe
    tiene su propia clave entre fotogramas, así que la curva toca de verdad el piso.
  - Un golpe va a algún lado: dale un `knock` pequeño a lo que está cerca (una taza, una lámpara). El que golpea tiene que
    ir **antes** en `animation`. Con un `snap` en grados la velocidad es de cientos: `gain` va en milésimas.
  - Un plato que cae inclinado: en `location` z, `[fall con bounce 0, rock]`; en `rotation`, el mismo `rock`. El `delay` de
    `rock` es el de `fall` más lo que tarda en caer (`√(2·height/9.81)`). En `location`, `rock` da lo que sube el centro.
  - Una pelota lanzada: `fall` en z y `slide` con `friction` muy baja en x.
  - Si no le alcanzan los fotogramas para asentarse, avisa. Después, `check -Animation` dice si algo se atraviesa.
- **Varios movimientos en un canal**: `motion` también acepta una lista y los suma (una llama:
  dos `noise` de frecuencias distintas; un balanceo con temblor: `pendulum` + `noise`).
- **Pivote**: la rotación es alrededor del origen del objeto. Para un ala, una antena o un péndulo crea
  un `empty` en la bisagra, emparenta la pieza (`parent`) y anima el empty (así lo hace
  `examples/libelula.json`).
- **Aliasing**: los fps tienen que alcanzar para la frecuencia. Con 2 fotogramas o menos por ciclo,
  build da error (se vería quieto o al revés); con menos de 8, aviso de que se verá entrecortado. Un
  aleteo real de 30 Hz no se puede mostrar a 24 fps: baja la frecuencia o sube `scene.fps`.
- El resultado de build trae `motions` (canal, `mode` kinematic, ode_simulated u ode_exact, fotogramas, máximo) y
  cada objeto guarda en `bs_motion` el modelo y sus parámetros. Dile al usuario si es cinemático
  (una fórmula), simulado (una ecuación integrada) o exacto (la solución de la ecuación): **no detecta choques
  entre objetos ni calcula aerodinámica**. El piso de `fall` es donde está modelada la pieza.
- `follow` con un personaje de `rig`: el guía puede ser cualquier pieza que lleven los huesos (`leader: "Cabeza"`). Va en un
  `build` **después** de `rig`; si cambias los clips, repítelo. Con `leaderAxis: "z"` vale aunque el personaje gire.
- `follow` con `walk`: después de `walk`, crea la bisagra de la antena con `parent: "bs_walk_cabeza"`,
  cuelga la antena de ella y usa `leader: "bs_walk_cabeza"`, `leaderAxis: "z"` (el rebote del paso).
- Se exporta: el GLB lleva un canal de animación por cada motion (verificado).
- El paso de integración se achica solo si el sistema oscila rápido (estable aunque sea muy rígido) y
  hay un tope de cálculo: si una simulación lo pasa, build lo dice en vez de quedarse colgado.
  `motions` trae `elapsedMs`, `step` y `substeps`.

# Caminar (personajes de piezas, sin huesos)
Si el personaje tiene rodillas o codos, va a hacer más de un movimiento o se exporta a un juego, usa
`rig` ([esqueleto.md](esqueleto.md)). `walk` queda para figuras de piernas cortas de una sola pieza o de
más de dos piernas. No uses los dos sobre el mismo personaje.

`blender-cli walk -Spec caminata.json [-Save x.blend]` arma un ciclo de caminata para un personaje hecho
de piezas: pivotes en las caderas que balancean cada pierna, el pie que avanza se levanta, el cuerpo
sube, baja y se mece, la cabeza asiente y, si se piden, los brazos se balancean al revés que las piernas.
```json
{ "cycle": 24, "cycles": 2, "angle": 22, "lift": 0.035, "follow": "Camara",
  "legs": [ { "pivot": [-0.1, 0, 0.31], "parts": ["PieI", "PiernaI"], "foot": "PieI" },
            { "pivot": [ 0.1, 0, 0.31], "parts": ["PieD", "PiernaD"], "foot": "PieD" } ],
  "body": { "pivot": [0, 0, 0.33], "parts": ["Torso", "BrazoI", "BrazoD"] },
  "head": { "pivot": [0, 0, 0.79], "parts": ["Cabeza", "Cara"] },
  "arms": [ { "pivot": [-0.25, 0, 0.68], "parts": ["BrazoI"] } ] }
```
- El personaje debe mirar a **-Y** en reposo; `direction` [x, y] cambia hacia dónde camina.
- `pivot` de cada pierna = la cadera (donde gira); `foot` = la pieza que apoya: se mantiene plana.
- El rebote del cuerpo se **mide** en cada fotograma para que el pie de apoyo toque el piso: la
  respuesta trae `footMinZ`, que debe ser 0. Si el personaje sostiene algo con las manos, no pongas
  `arms`: los brazos van en `body`.
- `check -Animation` dice si algo se atraviesa al caminar (la mano y el cuerpo, por ejemplo).
- `follow` hace que la cámara lo acompañe (el piso se desliza debajo): pon un piso con textura para que
  se note el avance. El ciclo se repite sin cortes; para un video, `render -Animation` (con `-Retro` si
  es estilo 32 bits) y une los fotogramas con ffmpeg.

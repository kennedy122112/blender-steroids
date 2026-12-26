<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Personajes con esqueleto (`blender-cli rig`)
`blender-cli rig -Spec esqueleto.json [-Save x.blend]` le pone huesos a un personaje de **dos piernas** ya
armado con `build`, une sus piezas y le hace clips con nombre. Ejemplo completo: `examples/brizna.json` (el
personaje) y `examples/brizna/esqueleto.json` (su esqueleto; camina, saluda y se agacha).

Orden: `build` → `check` y render hasta que el personaje quieto esté bien → `rig`. Si después cambias una
pieza, repite `build` y luego `rig`: los dos se pueden repetir sin duplicar ni mover nada.

```json
{ "name": "Esqueleto",
  "joints": { "hips": [0,0,0.44], "neck": [0,0,0.72], "head": [0,0,0.77], "top": [0,0,1.13],
    "shoulder.L": [0.12,0,0.67], "elbow.L": [0.2,0,0.56], "wrist.L": [0.27,-0.02,0.42], "hand.L": [0.29,-0.03,0.34],
    "hip.L": [0.077,0,0.42], "knee.L": [0.083,-0.006,0.26], "ankle.L": [0.085,0,0.1], "toe.L": [0.085,-0.13,0.03] },
  "extra": [ { "name": "cola", "parent": "hips", "head": [0,0.1,0.42], "tail": [0,0.3,0.4] } ],
  "parts": { "Cabeza": "head", "BotaI": "foot.L", "PiernaI": ["thigh.L","shin.L"], "Tunica": ["hips","spine","chest"] },
  "poses": { "saludo": { "upper_arm.L": { "side": 52 }, "forearm.L": { "side": 68 }, "head": { "turn": 8 } } },
  "clips": [ { "name": "Caminar", "walk": { "cycle": 24 } },
             { "name": "Saludar", "keys": [ { "frame": 1, "pose": "reposo" }, { "frame": 12, "pose": "saludo" } ] } ],
  "active": "Caminar" }
```

## Articulaciones (`joints`)
Puntos del mundo, con el personaje modelado **mirando a -Y**. `.L` es la izquierda **del personaje**, el lado
**+X** (a la derecha de la imagen, de frente). Da un solo lado: el otro sale por simetría respecto de `hips`.
- Obligatorias: `hips`, `neck` (base del cuello), `top` (coronilla) y las cuatro de la pierna: `hip`, `knee`,
  `ankle`, `toe`. Los brazos (`shoulder`, `elbow`, `wrist`, `hand` = punta de los dedos) se pueden omitir.
- Opcionales: `head` (base de la cabeza; crea el hueso del cuello), `spine` y `chest`.
- Ponlas **dentro** de las piezas, en el centro del grosor, y usa los mismos puntos que la `curve` del brazo o de
  la pierna. La rodilla, un poco adelante (-Y) de la línea cadera-tobillo.
- Huesos que salen: `root` (en el piso, mueve todo), `hips`, `spine`, `chest`, `neck`, `head` y por lado
  `upper_arm`, `forearm`, `hand`, `thigh`, `shin`, `foot`. `extra` agrega otros (cola, hoja, antena).

## Piezas (`parts`)
- **Rígida**: `"Cabeza": "head"`. Sirve para cualquier objeto (también una luz, o la cámara en `root` para que
  lo siga). Sus hijos (`parent`) van con ella: no hace falta nombrarlos.
- **Blanda**: una lista de huesos seguidos, `["upper_arm.L", "forearm.L"]`. Solo mallas. Necesita vértices donde
  se dobla: `tube` con `steps` 24 o más y el brazo o la pierna **en una sola pieza**. Si le faltan, avisa.
- Lo que cuelga de una pieza blanda no se dobla con ella: nómbralo aparte con su hueso (una hebilla, en `spine`).
- Mete el extremo de la pierna dentro de la bota y el del brazo dentro del torso: al doblar no se ve el corte.
- La respuesta trae `unbound`: mallas que se ven y no van con el esqueleto. Debe quedar solo el escenario.

## Poses
Cada hueso gira en grados **desde como está modelado**, respecto de su padre, y significa lo mismo en los dos lados:
| Giro | En brazos y piernas | En cadera, columna y cabeza |
|---|---|---|
| `forward` | la punta va hacia adelante (en el pie, la punta sube) | se inclina hacia adelante |
| `side` | se aleja del cuerpo | se inclina a **su** izquierda |
| `turn` | gira hacia afuera | mira a **su** izquierda |
| `bend` | dobla como se dobla: el codo adelante, la rodilla atrás | igual que `forward` |
- Sin lado (`"upper_arm"`) son los dos; `"upper_arm.L"` manda sobre eso. `"reposo"` es como está modelado.
- `hips` acepta `move` [x, y, z] en metros. **Los pies se quedan en su sitio** y las rodillas se resuelven solas:
  para agacharse basta `"hips": { "move": [0, 0.05, -0.13], "forward": 22 }`. Subir la cadera no: la pierna no llega.
- Si una pose mueve `thigh` o `shin` de un lado, esa pierna queda libre en todo el clip (una patada).
- Entre dos `keys` pasa con suavidad (`"interpolation": "linear"` para que no). Una pausa son dos keys iguales.

## Caminata (`walk`)
Todo es opcional y sale de las proporciones: `cycle` (fotogramas de los dos pasos, 24), `cycles` (2), `step` (largo
de un paso en metros; 0.7 de la pierna), `lift` (alza del pie), `bounce`, `sway`, `turn`, `lean`, `armSwing`,
`armOut` (separación del brazo en grados: súbela si roza una falda ancha), `elbow`, `direction` [x, y],
`travel: false` (en el lugar, lo usual en un juego). Los brazos modelados en T bajan solos.
- El pie de apoyo queda fijo, el talón se levanta antes de despegar y la cadera baja lo justo para que las piernas
  lleguen. Se mide en Blender: `footMinZ`, `footMaxGap` y `footSlide` deben ser 0 (o milésimas si la bota es blanda).
- Con `cycle` más corto camina más rápido. `speed` (m/s) es a la que tiene que ir el piso, o el juego, con `travel: false`.

## Correr (`run`) y saltar (`jump`)
```json
{ "name": "Correr", "run": {} },
{ "name": "Saltar", "jump": { "height": 0.28, "distance": 0.4 } }
```
- **`run`**: lo mismo que `walk`, con los codos doblados, el talón que sube atrás y un momento con los dos pies en el aire.
  `flight` es qué parte del ciclo dura (0.3; más alto, zancada más saltada), y `cycle` por defecto son 0.6 s. No lleva
  `bounce`: lo que sube y baja la cadera lo manda la gravedad. `step` por defecto es 1.2 veces la pierna.
- **`jump`**: se agacha, empuja, vuela y amortigua. `height` es lo que sube la cadera **en el aire** (obligatorio; el largo de
  la pierna ya es un salto enorme), `distance` cuánto avanza. Opcionales: `crouch` (cuánto baja antes), `tuck` (cuánto encoge
  las piernas), `lean`, `armSwing` (125), `elbow`, `armOut`, `direction`, `travel`.
- El tiempo en el aire no se elige: sale de `height`. Para un salto flotante de dibujo animado baja `gravity` (3 a 5).
- La respuesta trae `airSeconds`, y en el salto `takeoffFrame` y `landingFrame` para el sonido o el polvo del piso. Empieza y
  termina de pie con los brazos colgando, así que se puede pegar a otra pose.
- Con una túnica o una falda larga, las piernas la atraviesan por dentro al correr (`joined: true`): suele quedar tapado, pero míralo.

## Una toma con varios clips (`sequence`)
Para un video: camina, se frena, salta, se da vuelta y saluda, sin cortes. Los clips siguen existiendo por separado.
```json
{ "name": "Corto", "sequence": [
    { "clip": "Caminar", "cycles": 3, "direction": [1, -0.4] },
    { "pose": "quieto", "hold": 6 },
    "Saltar",
    { "clip": "Saludar", "direction": [0, -1] } ] }
```
- Cada paso es el nombre de otro clip, una `pose` que dura `hold` fotogramas, o `take` y `put`: tomar algo y dejarlo en otro lado
  ([manos.md](manos.md)). Con `"to": "Mesa"` un `walk` o un `run` llega hasta ahí. Empieza donde terminó el anterior, y entre
  los dos se hace el **enlace**: el cuerpo se frena o arranca con su envión, un pie queda clavado y el otro da el paso.
- **`direction`** [x, y]: hacia dónde mira desde ahí (`[0, -1]` es a una cámara de frente). Sin él, sigue como venía. Si tiene
  que girar, da un paso con cada pie; más de 100°, dos veces.
- **`blend`**: fotogramas del enlace. Solo sale 0.3 s si los pies no se mueven, 0.4 s con un paso y 0.75 s con dos; menos se ve
  apurado (sirve para un susto). `cycles` cambia los de ese `walk` o `run`.
- La respuesta trae `steps`: en qué fotogramas quedó cada paso, dónde y hacia dónde mira al final, y en un salto `takeoffFrame` y
  `landingFrame`. Como todos los clips, trae también `footsteps` (cuándo pisa cada pie). Úsalo para lo demás: la cámara, un objeto que cae justo antes del susto, un parpadeo.
- Ponlo en `active`: el largo de la escena pasa a ser el de la toma. `collisions` la revisa entera, también contra el escenario.
- **Ejemplo completo**: `examples/brizna.json` y después, en orden, `corto-1-escenario.json` (`build`),
  `corto-2-esqueleto.json` (`rig`) y `corto-3-animacion.json` (`build`), en `examples/brizna/`. La animación del escenario va
  **después** de `rig`: necesita saber por dónde pasa el personaje. `corto-4-cara.json` (`face`) son sus gestos
  y `corto-5-sonido.json` (`sound`), su sonido ([sonido.md](sonido.md)).
- Los gestos, los parpadeos y hacia dónde mira: `face` ([caras.md](caras.md)), después de `rig`. Un brote, una cola o una antena: un `empty` en la bisagra, colgado de `head` en `parts`, y
  `follow` con `leader` la cabeza.
- Antes del dibujo final mira el movimiento entero con `render -Animation -Engine workbench -Percentage 40`: es casi gratis.

## Clips y exportación
Cada clip es una acción con una clave por fotograma, en su pista NLA silenciada: el GLB y el FBX los llevan **todos**, con su
nombre, y la piel de las piezas blandas. `active` es el que se ve al reproducir y al renderizar.

## Piezas que se atraviesan
Cada clip de la respuesta trae `collisions`: los puntos que en reposo están fuera de otra pieza y al moverse quedan
dentro, con `frames`, el peor (`worst`) y cuánto se mete (`depth`, en metros).
- `joined: false`: dos piezas que no se tocaban (una mano en la cabeza). Sale también en `warnings`: **corrige la
  pose** y repite `rig` hasta que no quede ninguno, salvo que sea a propósito.
- `joined: true`: ya estaban unidas (la pierna bajo la túnica al agacharse, el brazo y el torso). Suele quedar tapado:
  mira el fotograma `worst` antes de cambiar nada.
- Las piezas abiertas o planas (una lámina, un calco) no tienen interior: nada puede meterse en ellas. Un choque
  de menos del 0.6 % del alto de la figura no cuenta.
- Si mueves algo a mano o la escena se anima sin `rig`: `blender-cli check -Animation [-Frames 1-48] [-Objects Mano]`.

Mira igual algún fotograma de cada clip (`render -Frame 12`): que nada se atraviese no quiere decir que la pose se vea bien.

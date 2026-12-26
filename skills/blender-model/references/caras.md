<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Caras con expresión (`blender-cli face`)
`blender-cli face -Spec cara.json [-Save x.blend]` anima la cara de un personaje cuyos ojos y boca son piezas pegadas a la
cabeza (`decal` con `attach`, `outline`, un `tube` con `onSurface`). Con sus siluetas arma una cara igual que se deforma,
pegada a la piel en todas las expresiones, y oculta las piezas originales (no las borra). **No animes los ojos a mano con `scale`.**
```json
{ "name": "CaraBrizna", "head": "Cabeza", "eyes": ["OjoI", "OjoD"], "highlights": ["BrilloI", "BrilloD"],
  "mouth": "Sonrisa", "brows": true,
  "play": [ { "frame": 1, "expression": "happy", "amount": 0.6 }, { "frame": 95, "expression": "scared", "blend": 3 },
            { "frame": 116, "expression": "worried", "blend": 8 } ],
  "look": [ { "frame": 95, "at": "Tapa" }, { "frame": 166, "at": "camera", "blend": 5 }, { "frame": 200, "at": null } ],
  "blink": { "every": 3.2, "seed": 4 } }
```
- **Piezas**: `head` y `eyes` son obligatorias. `pupils` si el ojo es blanco con pupila: entonces se mueve solo ella. `highlights`,
  los brillos. `mouth`, la boca cerrada. `brows: true` le pone cejas del color de los ojos; un personaje sin cejas asusta y se
  enoja mucho menos, pero cambia su diseño: dilo. `brows` también acepta `{ "objects": [...], "material": "...", "thickness": 0.17 }`.
- **`play`**: los gestos. Cada uno empieza a cambiar en `frame`, tarda `blend` fotogramas (4; un susto 2 o 3, una pena 8 a 12) y se
  queda hasta el siguiente. `amount`, de 0 a 1, cuánto.
- **Expresiones**: `neutral` (como está modelada), `happy`, `laugh`, `sad`, `worried`, `angry`, `surprised`, `scared`, `sleepy`,
  `thinking`, `smirk`. Las propias van en `expressions`, y parten de otra:
  `{ "picaro": { "from": "smirk", "eyes": { "lid": 0.3 }, "mouth": { "curve": 0.5 } } }`. Se puede cambiar:
  - `eyes`: `width`, `height`, `highlight`, `pupil` (veces), `lid` y `lowerLid` (párpados, 0 a 1), `tilt` (+ enojo, - pena), `close` (0 a 1)
    y `curve` (la línea del ojo cerrado: + ríe, - duerme).
  - `brows`: `raise`, `tilt` (+ baja hacia la nariz), `arch`, `uneven`.
  - `mouth`: `width`, `curve` (+ sonríe), `up` y `down` (cuánto se abre hacia cada lado), `skew`, `tongue` (0 a 1).
- **`look`**: hacia dónde miran los ojos: un objeto (lo siguen aunque se muevan él o la cabeza), `"camera"`, un punto o `null` (al frente).
  Los ojos llegan a unos 40° de lado y 28° de alto; si está más allá, gira también la cabeza con una pose de `rig`.
- **`blink`**: parpadea solo, a ritmo irregular, y no lo hace con los ojos muy abiertos. `{ "at": [30, 144] }` da los
  fotogramas; `false`, nunca.
- **Orden**: `build` → `rig` → `build` de la animación → `face` → `sound`. Va con el largo de la escena: si cambias los fotogramas,
  la cabeza o los ojos, repite `face` (no duplica nada; `build` avisa).
- **Actuación**: primero los ojos, después la cabeza y el cuerpo. El gesto empieza en el fotograma del golpe (`hits`), no antes,
  y la calma vuelve lento. Un gesto cada segundo o más; si cambian todo el tiempo, no se lee ninguno.
- **Mira los renders** de cerca y desde la cámara de la escena: de perfil la boca casi no se ve, y el gesto lo tienen que contar los ojos,
  las cejas y el cuerpo. Una cara dentro de un solo objeto con ojos y boca juntos hay que separarla antes. Si los ojos además están
  **pintados en la piel** (`paint` de `views`), se ven debajo al cerrarse: pinta esa zona del color de la piel.
- Para una imagen fija, el mismo spec con un solo gesto en el primer fotograma y `blend` 0.
- **Exportar**: GLB y FBX llevan las expresiones como shape keys (`happy`, `blink`, `look_left`...) y su animación, que en el GLB va aparte
  de los clips del cuerpo. No mueve la boca al hablar.
- **Ejemplo**: `examples/brizna/corto-4-cara.json`.

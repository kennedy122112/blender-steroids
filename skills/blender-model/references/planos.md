<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Una película con cortes (`blender-cli shots`)
`blender-cli shots -Spec planos.json [-Save x.blend] [-Sheet hoja.png]` pone una cámara por plano y los cortes entre ellas. Di **qué se
ve y de cuán cerca**; la posición, la lente, el foco y el seguimiento salen solos. No calcules posiciones de cámara.
```json
{ "handheld": 0.6,
  "shots": [
    { "from": 1, "of": ["EsqueletoBrizna", "Tapa", "Balde"], "size": "wide" },
    { "from": 44, "of": "EsqueletoBrizna", "size": "close", "move": "follow" },
    { "from": 66, "of": ["ManoD", "Tapa"], "size": "detail", "move": "follow", "height": "high" },
    { "from": 180, "of": ["Tapa", "Balde"], "size": "detail" },
    { "from": 214, "of": "EsqueletoBrizna", "size": "full", "angle": "front", "push": 0.15 } ] }
```
Ejemplo completo: `examples/brizna/tapa-6-planos.json`, después de los pasos `tapa-1` a `tapa-4` ([manos.md](manos.md)).

## Cada plano
- **`from`**: el fotograma en que empieza; dura hasta el siguiente. El primero, donde empieza la animación. Los fotogramas de lo que pasa
  están en la respuesta de `rig` (`steps`, `takeFrame`, `putFrame`).
- **`of`**: un objeto, el esqueleto (el personaje entero) o una lista. Lo que se nombra es lo que no puede quedar fuera.
- **`size`**: `wide` (con mucho aire, para ubicar), `full` (entero; es el normal), `medium` (de la cadera para arriba), `close` (la
  cara), `detail` (una mano, un objeto).
- **`angle`**: `front`, `three-quarter` (el normal con un personaje), `side`, `over` (por detrás del hombro), `back`, o `scene`: desde donde
  mira la cámara que ya tenía la escena (el normal en `wide` y con objetos). Es respecto de **hacia dónde mira el personaje** a mitad del
  plano, y elige solo de qué lado, para que nada lo tape, no se vea el borde del decorado y no se cruce la línea. Con un
  número de grados (positivo, hacia su izquierda) va exactamente ahí.
- **`height`**: `eye`, `low` (lo hace grande), `high`, `top`, o grados.
- **`move`**: `still` (el normal: todo lo que pasa en el plano entra), `follow` (va con ello, sin sus rebotes), `pan` (lo mira pasar).
  `push`: se acerca despacio (0.15 es un 15 %) y termina en el encuadre; negativo, se aleja.
- Si hace falta: `lens` (mm), `fstop` (desenfoque del fondo; solo, el justo para que todo lo de `of` salga nítido), `handheld`, `lead` (0.07: el
  lugar que deja hacia donde mira). `{ "from": 90, "camera": "Otra" }` usa una cámara de la escena tal como está.

## Cómo cortar
1. **Primero ubica, después acércate**: `wide`, y luego lo que importa. Un plano, una idea.
2. **Corta sobre la acción**, no antes ni después: 10 a 15 fotogramas antes de que la mano agarre, y sale del detalle cuando ya la levantó.
3. **La cara, cuando reacciona**: `close` del susto o la risa. Mira que no esté parpadeando justo en el corte.
4. De 1 a 4 segundos por plano. Menos de 0.8 no se llega a ver (avisa).
5. Entre dos planos de lo mismo cambia el tamaño o gira 30° o más: si no, parece un salto (avisa).
6. No cruces la línea por la que mira o camina: en el plano siguiente iría para el otro lado (avisa).

## Revisar y entregar
1. **Mira la hoja** (`-Sheet`): una fila por plano, con el principio, el medio y el final. Tarda segundos. En la respuesta, `visible` y `inFrame`
   tienen que estar cerca de 1, y no debe haber `warnings`.
2. El video, con su sonido, en una sola orden: `blender-cli render -Path peli.mp4 -Sound sonido.json` (ver la skill `blender-render`).
   Prueba antes con `-Engine workbench -Percentage 25`: se ve el ritmo en un par de minutos.
- Va **al final**, después de `rig`, `build` con animación y `face`. Si cambias el movimiento, repite `shots`: rehace los suyos sin duplicar.
- `"shots": []` los quita y vuelve la cámara de antes. Son cámaras y marcas normales de Blender (colección `Planos`): se pueden retocar a mano.
- `sound` usa la cámara de cada plano, y el volumen no pega un salto al cortar. Si el personaje mira a cámara (`look` con `"camera"`), repite
  `face` después de `shots`: así mira a la del plano.
- El decorado se arma para una cámara: si un plano mira hacia donde no hay nada, avisa. Agrega una pared o usa `"angle": "scene"`.
- Los cortes son directos: no hay fundidos ni títulos, y todo pasa en una sola escena y un solo tiempo.

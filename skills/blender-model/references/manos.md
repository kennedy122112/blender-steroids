<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Tomar, llevar y dejar cosas (`take` y `put`)
Son pasos de una toma (`sequence`) de `rig`: lee antes [esqueleto.md](esqueleto.md). El personaje camina hasta la cosa, se agacha
lo que haga falta, la agarra, se la lleva y la deja donde digas. No calcules poses, distancias ni fotogramas: sale todo de
las medidas del personaje y de la cosa.
```json
{ "name": "Tapar", "sequence": [
    { "clip": "Caminar", "to": "Tapa" },
    { "take": "Tapa" },
    { "clip": "Caminar", "to": "Balde" },
    { "put": "Tapa", "at": "Balde" },
    { "clip": "Saludar", "direction": [0, -1] } ] }
```
Ejemplo completo, en `examples/brizna/`: `build` de `examples/brizna.json`, `corto-1-escenario.json` y `tapa-1-escenario.json`, y después
`tapa-2-esqueleto.json` (`rig`), `tapa-3-animacion.json` (`build`), `tapa-4-cara.json` (`face`), `tapa-5-sonido.json` (`sound`) y `tapa-6-planos.json` (`shots`, [planos.md](planos.md)).

## Los pasos
- **`"to"`**, en un clip de `walk` o `run`: camina derecho hasta un objeto o un punto [x, y], con los pasos que hagan falta. Si lo que
  sigue es `take` o `put`, llega justo a donde tiene que pararse. **Casi siempre va uno antes de cada `take` y de cada `put`**:
  si la cosa queda lejos, `rig` lo dice y no toca la escena. No esquiva nada: si hay una mesa en medio, pon antes otro `to` a un
  punto que la rodee (`collisions` avisa si la atraviesa).
- **`"take"`**: el nombre del objeto. Lo que cuelgue de él (`parent`) va con él. Opcionales:
  - `hand`: `"L"`, `"R"` o `"both"`. Sin decirlo, lo chico va con la derecha (o la que esté libre) y lo ancho con las dos.
    Puede llevar una cosa en cada mano: dos `take` seguidos.
  - `grip`: `"top"` (la mano encima: una perilla, algo chato) o `"side"` (la palma al costado: un vaso, una caja).
  - `handle` [x, y, z]: por dónde, en las medidas del propio objeto, desde su origen. Para un asa o un mango: `[0, 0, 0.17]`.
  - `carry` [x, y, z]: dónde la lleva, como un punto de `joints`. Sin él, delante del cuerpo a la altura del codo.
- **`"put"`**: lo que lleva. `at` es dónde:
  - el nombre de un objeto: encima, apoyada de verdad (una tapa queda en el borde del balde, no en el fondo);
  - `[x, y]`: sobre lo que haya ahí, o en el piso; `[x, y, z]`: su origen justo en ese punto;
  - sin `at`: delante de sus pies, en el piso.
- `direction` y `blend` valen como en los demás pasos. Entre `take` y `put` van los que quieras (caminar, girar, saltar, una
  pose): la mano ocupada no hace lo que diga el clip. Para saludar mientras lleva algo, toma la cosa con la otra mano.

## Orden y revisión
1. `build` con las cosas **donde las va a tomar**. Si una llega ahí cayendo o rodando, su `location` es donde termina.
2. `rig`. La respuesta trae en `steps` cuándo la toma (`takeFrame`), cuándo la deja (`putFrame`), en qué punto (`at`) y con qué manos.
3. `build` con `animation`, usando esos fotogramas para la cámara y las miradas. Lo que se anime de la cosa vale **hasta que la toma**:
   desde ahí la mueve el personaje. Si a esa hora no está en su sitio, `build` avisa.
4. Mira tres fotogramas: `takeFrame`, uno a mitad de camino y `putFrame`.
- Si cambias la cosa de sitio o de tamaño, repite `rig`.
- El aviso «al agacharse… se le encima un poco» es del cuerpo doblado (el cinturón y los muslos): suele quedar tapado. Si se ve,
  sube la cosa a una mesa o un cajón. Si dice que «ni agachándose llega», también, o acércala al borde.
- En `sound`, una pista con la cosa (`{ "object": "Tapa", "sound": "metal" }`) suena al dejarla.
- En `face`, `look` con `at` la cosa: que la mire antes de tomarla.

## Límites
- La mano no abre ni cierra los dedos: están pensadas para manos de dibujo, de una pieza, que envuelven lo que agarran.
- La cosa va siempre derecha: no se inclina para servir ni se balancea. No se lanza, ni pasa de un personaje a otro.
- Solo se ve en el clip `active`. En el GLB y el FBX (`export` del esqueleto) la cosa va colgada de su hueso `lleva_…`, en todos los clips; lo que
  hacía por su cuenta antes de que la tomen no va.

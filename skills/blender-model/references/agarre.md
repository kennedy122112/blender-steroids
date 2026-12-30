<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Manos con dedos que agarran (`hand`)
Una mano entera (cuatro dedos, pulgar, palma y muñeca en una sola malla) que se cierra sobre un objeto **hasta tocarlo**. Mide
lo que agarra y dobla cada dedo articulación por articulación: puño con un palo, mano abierta con un vaso, yemas con una
perla. No armes manos con tubos ni esferas. Ejemplo con ocho tamaños: `examples/manos.json`.
```json
{ "name": "ManoD", "type": "hand", "holds": "Lanza", "at": [-0.3, -0.1, 0.35], "arm": [-0.3, 0.1, 0.33],
  "hand": "right", "size": 0.1, "material": "Piel" }
```
| Clave | Qué es |
|---|---|
| `holds` | El objeto que agarra. Ponlo antes en `objects`, ya en su lugar: la mano va hacia él, no al revés |
| `arm` | **Obligatoria**: de dónde viene el antebrazo (el codo). Los dedos siguen esa dirección |
| `at` | El punto por donde lo toma, dentro del objeto. Sin él, su centro. En algo largo o con asa, ponlo siempre |
| `size` | Largo de la mano, de la muñeca a la punta del dedo del medio (0.18 una persona; 0.1 una figura cabezona de 60 cm) |
| `hand` | `right` (por defecto) o `left`, las del personaje: si mira a -Y, su derecha está en -X |
| `palm` | Hacia dónde mira la palma: `in` (por defecto, pulgar arriba), `up` (sostener desde abajo), `down` o `[x, y, z]` |
| `grip` | `auto`, o fuérzalo: `wrap` (envolver), `support` (sobre la palma), `pinch` (entre índice y pulgar) |
| `curl` | Sin `holds`: mano suelta con la muñeca en `at`, de 0 (abierta) a 1 (puño). 0.25 es relajada |

**Qué elige sola** (medidas en largos de mano): menos de 0.26 de grueso y corto, pellizco; hasta ~0.95, lo envuelve, más abierta
cuanto más grande; más ancho que eso, lo apoya en la palma. Una barra acostada la toma por arriba.

## Lo que devuelve
`build` trae `hands`: por mano, `grip`, `objectSize`, `touching` (qué dedos tocan), `wrist` y `fingertips`.
- **Termina la manga en `wrist`**: arma primero la mano, lee dónde quedó la muñeca y lleva hasta ahí el brazo. La mano trae un
  trocito de antebrazo para que no se vea la junta.
- Uñas: un `decal` con `attach` a la mano, cerca de cada `fingertips`. En un guante, no.
- Si avisa que el pulgar o los dedos no llegan, casi siempre el asa es más corta que la mano (hace falta ~0.55 de `size` libres,
  más el pulgar), `at` está corrido, o la mano es chica para eso.

## Trampas
- **Mírala de cerca y por los dos lados** antes de darla por buena: por fuera se ven los nudillos, y si algo falla se ve por dentro.
- Si lo que sostiene se mueve o cambia de tamaño, repite la mano en el `build`: se vuelve a cerrar.
- Solo mira lo que agarra. Lo demás (un escudo detrás del asa, la ropa) puede tocar los dedos: déjales ~0.3 de `size`.
- Queda fija en esa postura. En un personaje con esqueleto las manos siguen siendo las de [manos.md](manos.md); ésta va en
  figuras quietas, o emparentada (`parent`) a lo que sostiene.

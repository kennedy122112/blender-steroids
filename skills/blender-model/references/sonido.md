<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Sonido (`blender-cli sound`)
`blender-cli sound -Spec sonido.json -Path toma.wav [-Frames 1-120]` hace la banda sonora de la animación: un WAV estéreo
tan largo como ella. **No hay que buscar los instantes**: los lee de la escena. Cada golpe de un `motion` (`fall`, `rock`,
`snap`), cada pisada de un personaje de `rig` y cada cosa que deja (`put`) suena cuando ocurre, más fuerte cuanto más rápido llega, y desde el lado y la
distancia a los que lo ve la cámara. Los sonidos se fabrican (no son grabaciones, no se descarga nada) y no cambia la escena.
```json
{ "room": "small", "ambience": "room", "tracks": [
    { "object": "Tapa", "sound": "metal", "on": "wood", "gain": -3 },
    { "object": "EsqueletoBrizna", "sound": "step", "on": "wood" },
    { "object": "ManoI", "sound": "cloth" },
    { "sound": "ceramic", "at": [40, [52.5, 0.4]], "size": 0.09 } ] }
```
| `sound` | Suena | Con |
|---|---|---|
| `metal` `glass` `ceramic` `wood` `stone` `plastic` `soft` | Un golpe de ese material; más chico, más agudo | Un objeto con golpes, o `at` |
| `step` | Una pisada; más fuerte al correr y al caer de un salto | El esqueleto (el objeto que nombra `rig`), o `at` |
| `cloth` `air` | Ropa que roza, o el aire que corta algo rápido: crece con la velocidad | Un objeto que se mueve |

- **De cada pista**: `on` (el piso: `wood`, `stone`, `soft` para alfombra o tierra), `gain` (dB), `pitch` (1; 1.2 más agudo),
  `ring` (1; 0.4 más seco, 2 queda sonando), `size` (metros; sale solo de la pieza) y `seed` (otra variante).
- **`at`**: los fotogramas en que suena, con su fuerza si quieres (`[52.5, 0.4]`, de 0 a 1). Para lo que se anima con `keys`,
  o para un `knock`, que tiembla pero no da golpes propios. Con `object`, suena desde donde está.
- **De la mezcla**: `room` (`none`, `small`, `room`, `hall`, `outdoors`: el eco), `ambience` (`room` un cuarto en silencio,
  `wind`; sin él, entre golpe y golpe parece que se cortó el audio), `ambienceLevel` (-52 dB) y `level` (-1 dB, el punto más alto).
- **La respuesta** trae `events`: fotograma, segundo, `db` y `pan` de cada sonido. **No puedes oír el resultado**: comprueba ahí
  que esté todo lo que se ve y que nada tape a lo demás (de 6 a 15 dB entre lo principal y lo secundario), y pide al
  usuario que lo escuche.
- Una pieza **blanda** (la manga, la túnica) no cambia de sitio para Blender: para el roce usa la mano.
- `rig` anota las pisadas en `footsteps` de cada clip (`[fotograma, lado, velocidad]`) y `sound` usa las del clip activo. Si
  cambias los clips o los golpes, repite `sound`; un personaje hecho antes de la versión 1.33 necesita repetir `rig`.
- **Con el video**, si hay ffmpeg: `ffmpeg -framerate 24 -i toma_%04d.png -i toma.wav -pix_fmt yuv420p -c:a aac -b:a 192k toma.mp4`.
  Los fps tienen que ser los de la escena y los fotogramas, los mismos que los del sonido.
- No hace música ni voces.
- **Ejemplo**: `examples/brizna/corto-5-sonido.json`, después de los otros cuatro pasos del corto.

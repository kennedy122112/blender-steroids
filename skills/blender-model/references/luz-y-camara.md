<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Luz y cámara: que parezca filmado
Ejemplo con todo: `examples/tetera-cromada.json`.
```json
"scene": { "engine": "eevee", "reflections": true, "motionBlur": true, "exposure": 0.2,
           "world": { "hdri": "studio", "strength": 0.55, "turn": 200, "background": "#2b3038" } }
```

## Reflejos
Un metal o un esmalte solo se ve como tal si tiene qué reflejar. Con el mundo de un color liso parece plástico gris.
1. **Un entorno**: `world.hdri` con uno de los que trae Blender, sin descargar nada: `studio` (paneles de luz: productos),
   `interior`, `courtyard`, `city`, `forest`, `sunrise`, `sunset`, `night`. Queda guardado dentro del `.blend`. También la
   ruta de un `.hdr`/`.exr` (`asset search -Type hdri` busca otros).
2. **`background`**: el color que ve la cámara detrás, en vez de la foto. Lo que se refleja y lo que ilumina sigue siendo el HDRI.
3. **`turn`** (grados): gira el entorno hasta que un brillo recorra el borde de la pieza. Prueba dos o tres con `-Frame` a baja
   resolución y mira las imágenes: es lo que más cambia un metal.
4. **`reflections: true`**: en EEVEE, las cosas se reflejan unas en otras y en el piso. Sin esto solo reflejan el entorno.
- Límite de EEVEE: solo refleja a los vecinos **que se ven en la imagen**. Lo que está detrás de la cámara o tapado no
  aparece; si eso importa (un espejo, vidrio), usa `"engine": "cycles"`, que no necesita `reflections`.
- Un piso con `roughness` 0.1-0.2 da un reflejo suave; menos de 0.05 es un espejo y muestra los límites de EEVEE.
- `hdri: null` y `background: null` los quitan.

## Luces
- Una luz con motivo (una ventana, una lámpara) y otra más débil del lado contrario. Más de tres suele ser peor.
- Luz `area` alargada, como una ventana o un tubo: `size` (ancho) y `sizeY` (alto). Su forma se ve en el metal.
- `spread` (grados, 180 por defecto): menos de 90 la concentra, para un haz con borde.
- **Expón para lo más claro que deba conservar detalle**: `exposure` en pasos (1 = el doble de luz). No subas todas las luces.

## Desenfoque de movimiento
`motionBlur: true` abre el obturador medio fotograma, como en el cine; un número es otra fracción (0.25 más nítido, 1 más
corrido). Es buena parte de lo que hace que un movimiento parezca filmado. Ponlo en animaciones, no en imágenes de producto.
- Vale para `motion`, `keys`, `walk` y esqueletos. Un golpe cae en su instante exacto: el borrón llega al piso.
- Algo que salta de vuelta al principio en un solo fotograma sale como un manchón: escóndelo o hazlo dar la vuelta entera.

## Cámara
```json
{ "name": "Camara", "type": "camera", "lens": 60, "location": [0.2, -1, 0.3], "lookAt": "Mira", "track": true,
  "focus": "Mira", "fstop": 5.6, "handheld": true }
```
- **`handheld`**: cámara en mano, un pulso lento que no se detiene ni se repite, con medio grado como mucho. `true`, un número
  (0.5 apenas, 2 nervioso) o `{ "amount": 1, "speed": 1, "seed": 0 }`. Se suma a lo que ya haga la cámara: claves,
  `track`, un padre. El viaje va en proporción a la distancia hasta lo que mira. `false` la deja firme.
  - Va bien en escenas con vida: un personaje, una calle. En un producto o un logo, mejor firme.
  - Dos tomas seguidas con la misma `seed` comparten el pulso. Una cámara chica ve más profundo: sube `fstop` (5.6-8).
- **Lente**: 45-85 mm para cosas en una mesa, 28-40 para lugares. Las medidas reales hacen que el foco se comporte.
- **Apunta a un `empty`** (`lookAt` y `focus`) en vez de a la pieza: así ajustas el encuadre sin mover nada, y si lo animas,
  la mirada y el foco pasan de una cosa a otra. Un zoom: `property: "data.lens"`.
- **Un movimiento con un motivo**, que termine donde se entiende la idea. Que un golpe se sienta: `knock` en la `location`
  de la cámara, con 1 o 2 mm ([movimiento.md](movimiento.md)).

## Antes de darlo por bueno
| Se ve | Arreglo |
|---|---|
| El metal parece plástico o cartón | un `hdri` y gíralo con `turn`; después `reflections` |
| Los colores salen apagados al lado del dibujo o del logo | `scene.viewTransform: "Standard"` y corrige con `exposure` (de 0 a -0.7): `AgX`, el normal, imita una foto y lava los colores planos |
| El metal se ve negro | le falta algo claro enfrente: sube `strength` o pon una `area` grande del lado de la cámara |
| Un brillo tapa la etiqueta o la pantalla | más `roughness` en esa cara, o mueve la luz, no la pieza |
| Todo parece de juguete | medidas reales, una sola luz principal, colores menos saturados |
| Se ve el borde del piso | un piso mucho más grande que la escena |

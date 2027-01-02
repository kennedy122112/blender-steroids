<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Materiales con desgaste (`surface`)
Un color parejo con un brillo parejo es lo que más delata un render. `surface` hace variar juntos el color, el brillo
y el relieve, a varios tamaños, con nodos: no descarga nada y se ve bien de cerca. Ejemplo: `examples/mesa-gastada.json`.
```json
{ "name": "Roble", "surface": "wood" }
{ "name": "Patas", "surface": { "type": "wood", "grain": "z" } }
{ "name": "Caja azul", "color": "#3f6f8f", "surface": { "type": "wood", "wear": 1.5 } }
```
| `type` | Qué es | Para |
|---|---|---|
| `wood` | tabla con anillos y poros a lo largo de la veta | muebles, cajas, mangos |
| `cloth` | tejido liso con zonas rozadas | ropa, tapizados, bolsas |
| `leather` | grano de cuero, pliegues, zonas pulidas | botas, cinturones, libros |
| `ceramic` | gres al torno, con anillos alrededor de Z | tazas, macetas, jarrones |
| `enamel` | esmalte brillante con huellas | ollas, letreros, electrodomésticos |
| `brass` | latón cepillado que envejece, pardo en los rincones | faroles, hebillas, manijas |
| `metal` | aleación mate con huellas y rayones | máquinas, equipos |
| `stone` | piedra porosa con vetas | pisos, muros, bases |
| `plaster` | cal a mano, con poros y grietas finas | paredes |

- **`color`**: sin él, el propio de cada una. Con otro, la veta, las manchas y los poros siguen a ese tono (madera pintada).
- **`wear`**: 0 nuevo, 1 normal, 2 muy usado. **`scale`**: 2 = el dibujo el doble de grande. **`grain`**: eje local por
  donde corre la veta (`x`; en una pata vertical, `z`). **`seed`**: otro dibujo.
- `roughness` corre el brillo entero (más bajo, más barnizado) sin perder la variación; `metallic`, `coat` y `sheen` mandan
  si los pones.
- **Tamaño real**: los dibujos están en metros. Un personaje de 1 m o una mesa van bien; en un juguete de 10 cm baja `scale`,
  y en un edificio súbela. Estirar una pieza con `scale` no estira la veta. Cada objeto recibe otro trozo del dibujo.
- En un personaje con esqueleto el dibujo no resbala al doblar un brazo.
- El metal necesita algo que reflejar: `"world": { "hdri": "studio" }` y `reflections` ([luz-y-camara.md](luz-y-camara.md)).
  Frente a un fondo vacío parece plástico.
- No la pongas en todo: caras y piezas estilizadas se ven mejor lisas. Una o dos superficies por personaje bastan.
- No se combina con `maps`, `texture` ni `pixels`. `"surface": null` la quita; cambiar solo el `color` la conserva.
- **En un `export` normal no viaja**: el archivo lleva el color, la rugosidad y el metálico lisos, y lo avisa. Para un juego o la
  web, `export -Game` pasa el desgaste a imágenes (`references/juegos.md` de `blender-render`).

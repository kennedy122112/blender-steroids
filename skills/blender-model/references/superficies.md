<!-- Parte de la skill blender-model: léela cuando SKILL.md te mande aquí. -->

# Materiales con desgaste (`surface`)
Un color parejo con un brillo parejo es lo que más delata un render. `surface` hace variar juntos el color, el brillo
y el relieve, a varios tamaños, con nodos: no descarga nada y se ve bien de cerca. Ejemplos: `examples/mesa-gastada.json` y
`examples/repisa.json` (pintura saltada, hoja, cera y laca).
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
| `paint` | una mano de pintura, saltada en los cantos y con golpes sueltos; debajo asoma otra cosa | cajas, muebles, juguetes, máquinas |
| `lacquer` | pintura de auto: escamas de metal bajo un barniz espejado | autos, cascos, instrumentos |
| `wax` | la luz entra y sale al lado | velas, jabón, quesos, golosinas |
| `leaf` | nervio y venas a lo largo de la veta; la luz la atraviesa | hojas y pétalos (piezas finas, sin grosor) |

- **`color`**: sin él, el propio de cada una. Con otro, la veta, las manchas y los poros siguen a ese tono (madera pintada).
- **`wear`**: 0 nuevo, 1 normal, 2 muy usado. **`scale`**: 2 = el dibujo el doble de grande. **`grain`**: eje local por
  donde corre la veta (`x`; en una pata vertical, `z`). **`seed`**: otro dibujo.
- **`edges`** (0 a 2): los cantos que salen se rozan, por tramos. En `paint` viene en 1; en las demás, en 0 (el canto se aclara y se
  pule). Va según la forma, no según los vértices: un cubo sin bisel también se gasta, y una bola no. Un bisel chico lo hace creíble.
- **`under`**: lo que asoma bajo la pintura: `metal` (el de siempre, con algo de óxido), `wood`, `rust`, `plaster` o un color (otra mano
  de pintura más vieja). También vale en las demás superficies, con `edges`.
- **`dirt`** (0 a 2): mugre en los pliegues y donde la pieza se apoya en otra. En `paint` viene en 0.5.
- **Hoja**: modélala tendida con el largo en `grain` (x) y el origen en el centro del nervio; las venas van cada 11 mm por `scale`. Se luce a
  contraluz. La luz que atraviesa (`leaf`, `wax`) es más fiel en Cycles; en EEVEE sale más oscura.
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
  web, `export -Game` pasa el desgaste a imágenes (`references/juegos.md` de `blender-render`). Lo que atraviesa una hoja o una vela
  no viaja: va el color, y avisa.

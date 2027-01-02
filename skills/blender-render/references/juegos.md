<!-- Parte de la skill blender-render: léela cuando SKILL.md te mande aquí. -->

# Modelos para juegos y para la web (`export -Game`)
```
blender-cli export -Path pip.glb -Objects EsqueletoPip -Game [-Triangles 8000] [-Texture 1024] [-Lods 2] [-Collision]
```
Trabaja sobre una copia: el `.blend` no cambia. **Nombra siempre qué exportar** con `-Objects` (un personaje, por su esqueleto): si va la
escena entera, el piso y las paredes se llevan casi toda la imagen y la medida de «no se nota» se hace para algo enorme.

## Qué hace
- **Menos triángulos.** De cada pieza prueba versiones cada vez más ligeras y mide cuánto se apartan de la original: en la forma, en cómo
  le resbala la luz, en el borde entre dos colores y, si tiene esqueleto, también doblada en las poses de sus clips. Se queda con la más
  ligera que no se distinga con el modelo a pantalla completa (1080 de alto). Lo que va pegado (ojos, parches, botones) no se hunde.
- **El desgaste, en imágenes.** Los materiales con `surface` (y cualquiera hecho con nodos que el archivo no sabe llevar) pasan a tres
  imágenes: color, datos (verde = rugosidad, azul = metal) y relieve. Los colores lisos siguen lisos: pesan menos.
- Los clips, los huesos, los nombres de las piezas y los de los materiales no cambian.

## Opciones
| Opción | Para qué |
|---|---|
| `-Triangles N` | Tope para **todo** el modelo. Sin él, los que hagan falta para que no se note. Si el tope obliga a que se note, avisa |
| `-Texture N` | Lado de las imágenes: 256 a 2048 según el tamaño del modelo, o el que digas (hasta 4096). `0`: sin imágenes, todo liso |
| `-Lods N` | De 1 a 3 copias para ver de lejos, cada una en su archivo (`pip_LOD1.glb`…), con imágenes más chicas |
| `-Collision [tipo]` | Formas de choque en `pip_colision.glb`. Solo: una cápsula por personaje y una envolvente por cada otra pieza. O `box`, `capsule`, `hull` (una sola para todo) o `parts` (una por pieza) |

Si el usuario no da números: un objeto, sin tope; un personaje para el celular, `-Triangles 10000`; para la web, `-Texture 1024`.

## La respuesta (`game`)
- `triangles` antes y después, `maxErrorMm` (lo más que se aparta alguna pieza) y `heaviest`, las piezas que más pesaban.
- `untouched`: piezas que quedaron como estaban, y por qué: las que tienen gestos (`face`) y las que ya llevan imágenes (`maps`, `texture`).
  Si una de esas pesa mucho, hazla más simple en el spec (menos `segments`, `rings` o `subsurf`).
- `lods`: de cada copia, `screenHeight` (úsala cuando el modelo ocupe menos de esa parte del alto de la pantalla) y `fromMeters` (lo mismo en
  metros, con una cámara de 50°). Si una copia casi no ahorra, no se hace y se avisa.

## Antes de entregarlo
1. **Ábrelo y míralo**: `import` en un `.blend` nuevo y un `render -View iso` al lado del original. Con `-Triangles`, siempre.
2. Una forma de choque es convexa: una taza queda llena y un arco, tapado. Si hace falta entrar (una puerta, una cueva), modélalo en
   piezas: cada una lleva la suya.
3. **FBX**: el color y el relieve llegan puestos; la rugosidad y el metal no caben, así que las tres imágenes van también sueltas junto al
   archivo (`texture.files`) para conectarlas en el motor. Con GLB llega todo conectado. En Unreal hay que invertir el verde del relieve.
4. **No está probado dentro de Unity, Unreal ni Godot**, solo abriendo los archivos en Blender: dilo.

Tarda de unos segundos a un minuto o dos: las imágenes de 2048 son lo más lento.

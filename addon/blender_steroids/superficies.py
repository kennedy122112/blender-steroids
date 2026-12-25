"""Materiales con desgaste (`surface` en un material): madera, latón, cerámica… hechos con nodos. Un color
parejo con un brillo parejo es lo que delata un render: aquí el color, el brillo y el relieve varían juntos y
a varios tamaños a la vez. No necesita bpy: recibe el material.

Los patrones de plaster, wood, cloth, ceramic, enamel, brass, metal y stone, y la idea de operar con los nodos
como si fueran números, están adaptados de surfaces.py de «Opus 5.6 Blender Motion Graphics Skill», de Seif
Hashish (licencia MIT; el aviso completo, en AVISOS-DE-TERCEROS.md). Lo que cambia: se piden desde el spec con
color, desgaste, escala y veta; no se estiran con la escala del objeto ni resbalan al doblar una pieza con
esqueleto; y cada objeto recibe otro trozo del patrón."""
import json
import math

try:
    from . import formato
except ImportError:              # fuera del add-on (los tests) se carga suelto
    import formato

MARCA = 'bs_sup'
REPOSO = 'bs_reposo'             # propiedad de los objetos que se doblan: el patrón se lee en su forma de reposo

# tipo: (color por defecto, rugosidad típica, metálico, otros valores del Principled)
TIPOS = {
    'plaster': ('#e9dfd0', 0.86, 0.0, {'specular': 0.3}),
    'wood': ('#b98a58', 0.5, 0.0, {'specular': 0.4}),
    'cloth': ('#8d5a4a', 0.84, 0.0, {'sheen': 0.25, 'specular': 0.3}),
    'leather': ('#7a4527', 0.5, 0.0, {'specular': 0.45}),
    'ceramic': ('#d8d0c2', 0.3, 0.0, {'coat': 0.35}),
    'enamel': ('#f1ead9', 0.18, 0.0, {'coat': 0.5}),
    'brass': ('#d2a045', 0.33, 1.0, {}),
    'metal': ('#c4c5c9', 0.34, 1.0, {}),
    'stone': ('#cdbfa9', 0.76, 0.0, {'specular': 0.4}),
}
CLAVES = frozenset('type wear scale grain seed'.split())
VETA = {'x': (0, 1, 2), 'y': (1, 2, 0), 'z': (2, 0, 1)}


def opciones(v):
    """`surface` como texto («wood») o como objeto -> el objeto."""
    return {'type': v} if isinstance(v, str) else dict(v)


def tono(color, base, otro):
    """El color que es a `color` lo que `otro` es a `base`: la veta de una madera pintada de azul es azul oscura."""
    c, b, o = (formato.color(x)[:3] for x in (color, base, otro))
    return tuple(min(1.0, x * min(6.0, z / max(y, 0.004))) for x, y, z in zip(c, b, o)) + (1.0,)


# ----------------------------------------------------------------------------------- nodos como números

class N:
    """La salida de un nodo, para operar con ella: (s.ruido(40) * 0.3 + s.z).sin()"""

    def __init__(self, s, sock):
        self.s, self.sock = s, sock

    def _m(self, op, *otros, primero=None):
        n = self.s.nodo('ShaderNodeMath')
        n.operation = op
        for i, v in enumerate((self if primero is None else primero,) + otros):
            self.s.poner(n.inputs[i], v)
        return N(self.s, n.outputs[0])

    def __add__(self, o):
        return self._m('ADD', o)

    def __sub__(self, o):
        return self._m('SUBTRACT', o)

    def __mul__(self, o):
        return self._m('MULTIPLY', o)

    def __rsub__(self, o):
        return self._m('SUBTRACT', self, primero=o)

    __radd__, __rmul__ = __add__, __mul__

    def __pow__(self, o):
        return self._m('POWER', o)

    def sin(self):
        return self._m('SINE')

    def abs(self):
        return self._m('ABSOLUTE')

    def min(self, o):
        return self._m('MINIMUM', o)

    def max(self, o):
        return self._m('MAXIMUM', o)

    def paso(self, a, b, desde=0.0, hasta=1.0):
        """`desde` por debajo de a, `hasta` por encima de b, y una rampa suave entre los dos."""
        n = self.s.nodo('ShaderNodeMapRange')
        n.interpolation_type = 'SMOOTHSTEP'
        for i, v in enumerate((self, a, b, desde, hasta)):
            self.s.poner(n.inputs[i], v)
        return N(self.s, n.outputs[0])


class Superficie:
    def __init__(self, m, p, color, tipo, o):
        self.m, self.p, self.nt, self.n = m, p, m.node_tree, 0
        self.color, self.tipo = color, tipo
        self.uso = float(o.get('wear', 1.0))
        self.escala = float(o.get('scale', 1.0))
        self._lugar(str(o.get('grain', 'x')).lower(), float(o.get('seed', 0)))

    def nodo(self, tipo):
        n = self.nt.nodes.new(tipo)
        n.label, n.hide = MARCA, True
        n.location = (self.p.location.x - 1500 + 180 * (self.n % 7), self.p.location.y + 400 - 45 * (self.n // 7))
        self.n += 1
        return n

    def poner(self, entrada, v):
        if isinstance(v, N):
            self.nt.links.new(v.sock, entrada)
        elif hasattr(v, 'is_output'):
            self.nt.links.new(v, entrada)
        else:
            entrada.default_value = v

    def _vector(self, op, a, b):
        n = self.nodo('ShaderNodeVectorMath')
        n.operation = op
        self.poner(n.inputs[0], a)
        self.poner(n.inputs[3 if op == 'SCALE' else 1], b)
        return n.outputs[0]

    def _del_objeto(self, nombre, salida):
        n = self.nodo('ShaderNodeAttribute')
        n.attribute_type, n.attribute_name = 'OBJECT', nombre
        return n.outputs[salida]

    def _lugar(self, veta, semilla):
        """El punto donde se lee el patrón, en metros de verdad: la posición en el objeto por su escala (una mesa
        hecha de cubos estirados no estira la veta), la de reposo si la pieza se dobla con un esqueleto, y corrido
        en cada objeto para que dos tablas iguales no lleven la misma veta."""
        coord = self.nodo('ShaderNodeTexCoord')
        reposo = self.nodo('ShaderNodeAttribute')
        reposo.attribute_name = 'rest_position'
        cual = self.nodo('ShaderNodeMix')
        cual.data_type = 'VECTOR'
        self.poner(cual.inputs[0], self._del_objeto(REPOSO, 'Fac'))
        self.poner(cual.inputs[4], coord.outputs['Object'])
        self.poner(cual.inputs[5], reposo.outputs['Vector'])
        v = self._vector('MULTIPLY', cual.outputs[1], self._del_objeto('scale', 'Vector'))
        v = self._vector('SCALE', v, 1.0 / self.escala)
        azar = N(self, self.nodo('ShaderNodeObjectInfo').outputs['Random']) * 9.0 + semilla * 3.7
        v = self._vector('ADD', v, azar)
        partes = self.nodo('ShaderNodeSeparateXYZ')
        self.poner(partes.inputs[0], v)
        self.x, self.y, self.z = (N(self, partes.outputs[i]) for i in VETA[veta])
        self.lugar = self.en(self.x, self.y, self.z)

    def en(self, x, y, z):
        n = self.nodo('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            self.poner(n.inputs[i], v)
        return n.outputs[0]

    def _textura(self, tipo, escala, estira, donde):
        n, donde = self.nodo(tipo), donde or self.lugar
        if estira:
            donde = self._vector('MULTIPLY', donde, estira)
        self.poner(n.inputs['Vector'], donde)
        n.inputs['Scale'].default_value = escala
        return n

    def ruido(self, escala, detalle=5, aspero=0.55, tuerce=0.0, estira=None, donde=None):
        n = self._textura('ShaderNodeTexNoise', escala, estira, donde)
        n.inputs['Detail'].default_value, n.inputs['Roughness'].default_value = detalle, aspero
        n.inputs['Distortion'].default_value = tuerce
        return N(self, n.outputs[0])

    def celdas(self, escala, borde=False, estira=None, donde=None):
        """Distancia al punto suelto más cercano, o al borde entre dos."""
        n = self._textura('ShaderNodeTexVoronoi', escala, estira, donde)
        n.feature = 'DISTANCE_TO_EDGE' if borde else 'F1'
        return N(self, n.outputs['Distance'])

    def rayones(self, escala=9, ancho=0.02):
        """Rayones finos y casi rectos, pocos y en tres direcciones: un ruido muy estirado, girado cada vez."""
        out, lado = None, self.y + self.z
        for k, grados in enumerate((12, 71, -38)):
            c, d = math.cos(math.radians(grados)), math.sin(math.radians(grados))
            largo, cruza = self.x * c + lado * d, lado * c - self.x * d
            v = self.ruido(escala * (1 + k * 0.3), 1, 0.4, 0, None, self.en(largo * 0.35, cruza * 14, k * 5.3))
            linea = (v - 0.5).abs().paso(0, ancho, 1, 0)
            linea = linea * self.ruido(escala * 0.9, 2, donde=self.en(largo, cruza * 3, k * 3.1)).paso(0.58, 0.68)
            out = linea if out is None else out.max(linea)
        return out

    def rincon(self, tamano):
        """1 donde se juntan dos superficies (ahí queda la mugre), 0 en lo abierto."""
        n = self.nodo('ShaderNodeAmbientOcclusion')
        n.inputs['Distance'].default_value = tamano
        n.samples = 4
        return 1 - N(self, n.outputs['AO'])

    def de_cerca(self, hasta):
        """1 con la cámara cerca, 0 a partir de `hasta` metros: un dibujo más fino que un píxel hace ondas falsas."""
        d = N(self, self.nodo('ShaderNodeCameraData').outputs['View Distance'])
        return d.paso(hasta * 0.4 * self.escala, hasta * self.escala, 1, 0)

    def pintar(self, *capas):
        """(cantidad, color) sobre el color del material, una encima de otra. Los colores son los del original y se
        llevan al tono pedido."""
        base = TIPOS[self.tipo][0]
        abajo = formato.color(self.color)
        for cuanto, c in capas:
            n = self.nodo('ShaderNodeMix')
            n.data_type = 'RGBA'
            self.poner(n.inputs[0], cuanto)
            self.poner(n.inputs[6], abajo)
            self.poner(n.inputs[7], tono(self.color, base, c))
            abajo = n.outputs[2]
        self.poner(self.p.inputs['Base Color'], abajo)

    def brillo(self, r, corre):
        self.poner(self.p.inputs['Roughness'], (r + corre).max(0.02).min(1.0))

    def relieve(self, *capas):
        """(forma de 0 a 1, alto en metros), las grandes primero."""
        antes = None
        for forma, alto in capas:
            n = self.nodo('ShaderNodeBump')
            n.inputs['Distance'].default_value = alto * self.escala
            self.poner(n.inputs['Height'], forma)
            if antes is not None:
                self.poner(n.inputs['Normal'], antes)
            antes = n.outputs[0]
        self.poner(self.p.inputs['Normal'], antes)


# ----------------------------------------------------------------------------------- las superficies
# Cada una pinta, da relieve y devuelve la rugosidad. `u` es el desgaste (1 = el normal, 0 = nuevo).

def _plaster(s, u):
    """Cal puesta a mano: pasadas de llana, nubes suaves, poros y alguna grieta fina."""
    llana, nube = s.ruido(2.6, 3, 0.5, 0.5, (1, 1, 2.2)), s.ruido(0.55, 5, 0.6)
    grano = s.ruido(130, 4, 0.7)
    poros = s.celdas(34).paso(0.02, 0.13, 1, 0) * s.ruido(3).paso(0.5, 0.62) * u
    corre = (s.ruido(5, 6, 0.7) - 0.5) * 0.55
    grieta = s.celdas(0.55, True, None, s.en(s.x + corre, s.y, s.z - corre)).paso(0, 0.0035, 1, 0) \
        * s.ruido(0.8, 3).paso(0.56, 0.64) * u
    s.pintar((nube.paso(0.34, 0.68) * 0.75, '#cbb99f'), (llana.paso(0.5, 0.7) * 0.35, '#cbb99f'),
             (grano.paso(0.35, 0.75) * 0.22, '#a8937a'), (poros * 0.5 + grieta * 0.6, '#a8937a'))
    s.relieve((llana, 0.010), (grano, 0.0011), (1 - poros - grieta, 0.0020))
    return 0.90 - llana.paso(0.5, 0.7) * 0.10


def _wood(s, u):
    """Tabla cortada a lo largo de la veta (grain): anillos que ondulan, poros alargados y manchas."""
    onda = (s.ruido(1.4, 3, 0.5, 0, (0.35, 6, 6)) - 0.5) * 0.05
    anillo = (((s.y + s.z * 0.7 + onda) * 260).sin() * 0.5 + 0.5) ** 3
    poro = s.ruido(60, 3, 0.6, 0, (0.4, 22, 22)).paso(0.60, 0.74)
    raya = s.rayones(7, 0.012) * u
    s.pintar((anillo * 0.45, '#74502c'), (s.ruido(3, 4).paso(0.4, 0.7) * 0.4 * u, '#74502c'), (poro * 0.8, '#4a3017'),
             (raya * 0.35, '#d9b88a'))
    s.relieve((1 - poro, 0.00025), (anillo, 0.00008), (1 - raya, 0.00006))
    return 0.46 + poro * 0.25 + s.ruido(20).paso(0.4, 0.7) * 0.08 + raya * 0.1


def _cloth(s, u):
    """Tejido liso de hilos de 1,2 mm, con zonas rozadas más claras."""
    k = 2 * math.pi / 0.0012
    a, b = (s.x * k).sin() * 0.5 + 0.5, ((s.y + s.z) * k).sin() * 0.5 + 0.5
    hilo = ((a * b).max((1 - a) * (1 - b)) - 0.35) * s.de_cerca(1.0) + 0.35
    roce = s.ruido(60, 5, 0.65).paso(0.48, 0.75) * s.ruido(6, 3).paso(0.45, 0.65) * u
    s.pintar((hilo * 0.45, '#5f3a30'), (s.ruido(5, 4).paso(0.4, 0.7) * 0.25, '#5f3a30'), (roce * 0.22, '#c9a698'))
    s.relieve((s.ruido(9, 3), 0.0020), (hilo, 0.00015))
    return 0.84 - hilo * 0.08


def _leather(s, u):
    """Grano de cuero en dos tamaños, pliegues, y el lomo pulido y aclarado por el uso."""
    grano = s.celdas(420, True).paso(0, 0.10) * 0.6 + s.celdas(170, True).paso(0, 0.07) * 0.4
    corre = (s.ruido(12, 3) - 0.5) * 0.05
    pliegue = s.celdas(24, True, (1, 1, 2), s.en(s.x + corre, s.y - corre, s.z + corre)).paso(0, 0.05, 1, 0) \
        * s.ruido(6, 2).paso(0.48, 0.66) * u
    gasto = s.ruido(8, 5, 0.6).paso(0.5, 0.72) * u
    s.pintar(((1 - grano) * 0.55, '#42230f'), (s.ruido(3.5, 4).paso(0.35, 0.7) * 0.35, '#5a2f18'),
             (gasto * 0.4, '#a86a40'), (pliegue * 0.35, '#42230f'))
    s.relieve((1 - pliegue, 0.0008), (grano, 0.00035))
    return 0.52 - gasto * 0.16 + (1 - grano) * 0.18


def _ceramic(s, u):
    """Gres hecho al torno: anillos de los dedos alrededor de Z, motas de hierro en el esmalte."""
    anillo = ((s.z + (s.ruido(18, 2) - 0.5) * 0.004) * 900).sin() * 0.5 * s.de_cerca(6.0) + 0.5
    mota = s.celdas(260).paso(0.04, 0.15, 1, 0) * s.ruido(70, 2).paso(0.50, 0.60)
    s.pintar((s.ruido(9, 5, 0.6).paso(0.4, 0.7) * 0.28, '#a9987f'), (anillo * 0.14, '#a9987f'), (mota * 0.85, '#5b4636'))
    s.relieve((anillo, 0.00012), (1 - mota, 0.00008))
    return 0.26 + s.ruido(60).paso(0.4, 0.7) * 0.1 + s.rayones(12, 0.010) * 0.2 * u


def _enamel(s, u):
    """Vidrio horneado sobre metal: piel apenas ondulada, huellas y algún punto saltado."""
    manos = s.ruido(34, 5, 0.6, 0.5).paso(0.50, 0.68) * s.ruido(9, 2).paso(0.45, 0.6) * u
    punto = s.celdas(420).paso(0.02, 0.09, 1, 0) * s.ruido(40, 2).paso(0.60, 0.68) * u
    s.pintar((s.ruido(12, 4).paso(0.4, 0.75) * 0.35, '#d8ccb0'), (punto * 0.7, '#3a2f28'))
    s.relieve((s.ruido(260, 2), 0.00005), (1 - punto, 0.00010))
    return 0.13 + manos * 0.16 + s.rayones(12, 0.010) * 0.12 * u


def _brass(s, u):
    """Cepillado a mano a lo largo de la veta y dejado envejecer: claro donde se roza, pardo en los rincones."""
    linea = s.ruido(42, 4, 0.7, 0.1, (1, 60, 60))
    edad = s.ruido(5.5, 6, 0.62, 0.7).paso(0.42, 0.72) * u
    hueco = s.rincon(0.03 * s.escala).paso(0.15, 0.7) * u
    pelo = s.rayones(14, 0.012) * u
    s.pintar((edad * 0.55, '#8a5a1f'), (hueco * 0.8, '#3d2a14'), (pelo * 0.5, '#f3d488'))
    s.relieve((s.ruido(9, 3), 0.0010), (linea, 0.00008), (1 - pelo, 0.00006))
    return 0.20 + linea * 0.14 + edad * 0.13 + hueco * 0.25


def _metal(s, u):
    """Aleación mate de fábrica: grano finísimo, huellas y rayones."""
    grano = s.ruido(1500, 2, 0.6)
    manos = s.ruido(26, 5, 0.6, 0.6).paso(0.52, 0.68) * u
    raya = s.rayones(10, 0.010) * u
    s.pintar((s.ruido(4, 3).paso(0.4, 0.7) * 0.25, '#9b9da3'), (raya * 0.4, '#e6e7ea'))
    s.relieve((1 - raya, 0.00004), (grano, 0.00002))
    return 0.30 + manos * 0.12 + raya * 0.1


def _stone(s, u):
    """Piedra porosa con vetas anchas, tipo travertino."""
    vena = s.ruido(1.6, 8, 0.65, 1.4, (1, 1, 3))
    hoyo = s.celdas(26, False, (1, 1, 2.4)).paso(0.05, 0.22, 1, 0) * s.ruido(5, 4).paso(0.52, 0.64) * u
    grano = s.ruido(110, 4, 0.7)
    s.pintar((vena.paso(0.45, 0.68) * 0.7, '#a08e75'), (grano.paso(0.4, 0.75) * 0.3, '#a08e75'), (hoyo * 0.8, '#7d6c56'))
    s.relieve((vena, 0.004), (1 - hoyo, 0.006), (grano, 0.0008))
    return 0.72 + grano * 0.1


_HACER = {'plaster': _plaster, 'wood': _wood, 'cloth': _cloth, 'leather': _leather, 'ceramic': _ceramic,
          'enamel': _enamel, 'brass': _brass, 'metal': _metal, 'stone': _stone}


# ----------------------------------------------------------------------------------- en el material

_ENTRADAS = {'specular': 'Specular IOR Level', 'coat': 'Coat Weight', 'sheen': 'Sheen Weight'}


def quitar(m):
    """Deja el material liso, con el color, la rugosidad y el metálico que tenía de base."""
    for n in [n for n in m.node_tree.nodes if n.label == MARCA]:
        m.node_tree.nodes.remove(n)


def aplicar(m, p, spec):
    """Pone, rehace o quita la superficie según el material del spec. Lo que el spec no repite (el color, la
    rugosidad) queda como estaba, así que un build que solo cambia el color conserva la madera."""
    antes = json.loads(m.get('bs_surface', '{}'))
    if 'surface' in spec:
        o = opciones(spec['surface']) if spec['surface'] else None
    elif antes and not any(spec.get(k) for k in ('maps', 'texture', 'pixels')):
        o = antes['surface']
    else:
        o = None
    if not o:
        if antes:
            quitar(m)
            del m['bs_surface']
        return
    tipo = o['type']
    color, rugoso, metal, otros = TIPOS[tipo]
    dado = {k: spec[k] for k in ('color', 'roughness', 'metallic', *_ENTRADAS) if spec.get(k) is not None}
    dado = dict(antes.get('dado', {}), **dado)
    quitar(m)
    color = dado.get('color', color)
    lisa = formato.color(color)
    p.inputs['Base Color'].default_value = m.diffuse_color = lisa
    p.inputs['Roughness'].default_value = float(dado.get('roughness', rugoso))
    p.inputs['Metallic'].default_value = float(dado.get('metallic', metal))
    for k, v in otros.items():
        p.inputs[_ENTRADAS[k]].default_value = float(dado.get(k, v))
    s = Superficie(m, p, color, tipo, o)
    s.brillo(_HACER[tipo](s, s.uso), float(dado.get('roughness', rugoso)) - rugoso)
    m['bs_surface'] = json.dumps({'surface': o, 'dado': dado})

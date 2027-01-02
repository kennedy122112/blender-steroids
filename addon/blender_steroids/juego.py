"""`export -Game`: la versión para juegos de un modelo. Menos triángulos sin que se note, el desgaste de `surface` pasado a
imágenes (que sí viajan en un GLB o un FBX), copias todavía más ligeras para ver de lejos y formas simples para los choques.

Todo se mide en vez de suponerse. De cada pieza se sacan versiones cada vez más ligeras y se mide, en metros, cuánto se
aparta cada una de la original, también con el esqueleto doblado. La medida de siempre es un píxel: lo que se vería si el
modelo ocupara toda la altura de una pantalla de 1080. Con eso se elige la versión de cada pieza, y las de lejos.

Trabaja sobre la escena abierta y la cambia: se llama solo desde una copia que no se guarda (Blender sin interfaz).

La idea de medir la diferencia y de ahí sacar la distancia a la que nadie la ve, y la de pasar cada valor del material a una
imagen como si fuera luz, son de game.py de «Frontier Blender Skill», de Seif Hashish (licencia MIT; el aviso completo, en
AVISOS-DE-TERCEROS.md).

La parte de arriba es numpy puro (se prueba sin Blender); la de abajo necesita bpy."""
import math

import numpy as np

PANTALLA = 1080                 # alto de la pantalla para la que «no se nota»
CAMPO = 50.0                    # grados que ve, de alto, la cámara de un juego
PIEZA = 250                     # una pieza chica no se aparta más de 1/250 de su propio tamaño: si no, se le ven los lados
PASO = 0.6                      # cada versión tiene esta parte de los triángulos de la anterior
MINIMO = 40                     # una pieza así de simple no se toca
MUESTRAS = 2500
GIRO = 8.0                      # grados que puede girar la luz sobre la pieza sin que se note: cuenta como apartarse «un píxel»
COPIAS = 3                      # cuántas copias para lejos, como mucho
LEJOS = 4                       # cada copia es para cuando se ve esta cantidad de veces más chica que la anterior
CHOQUES = ('auto', 'box', 'capsule', 'hull', 'parts')
PUNTAS = 32                     # vértices de una forma de choque, como mucho


# ------------------------------------------------------------------------------------------------ elegir (sin Blender)
def elegir(curva, tol):
    """El índice de la versión más ligera que no se aparta más que `tol`. `curva`: [(triángulos, error)], de más a menos."""
    i = 0
    while i + 1 < len(curva) and curva[i + 1][1] <= tol:
        i += 1
    return i


def repartir(curvas, tols, tope=None):
    """Qué versión de cada pieza: (índices, k). Sin tope, la que no se nota (k = 1). Con un tope de triángulos que no
    alcanza, todas ceden por igual: k es cuántas veces más que «no se nota» hubo que apartarse."""
    def con(k):
        return [elegir(c, t * k) for c, t in zip(curvas, tols)]

    def suma(ix):
        return sum(c[i][0] for c, i in zip(curvas, ix))

    ix = con(1.0)
    if not tope or suma(ix) <= tope:
        return ix, 1.0
    a, b = 1.0, 2.0
    while suma(con(b)) > tope and b < 1e5:
        a, b = b, b * 2
    for _ in range(24):
        m = math.sqrt(a * b)
        a, b = (m, b) if suma(con(m)) > tope else (a, m)
    return con(b), b


def distancia(alto, parte=1.0):
    """A cuántos metros un modelo de ese alto ocupa esa parte de la altura de la pantalla."""
    return alto / (2 * math.tan(math.radians(CAMPO) / 2) * parte)


def lado_textura(area, tamano, llena=0.55):
    """El lado de la imagen (potencia de 2) para que un punto mida lo que un píxel con el modelo a pantalla completa."""
    puntos = math.sqrt(max(area, 1e-12) / llena) / max(tamano / PANTALLA, 1e-9)
    return int(min(2048, max(256, 2 ** round(math.log2(max(puntos, 1))))))


def achicar(im, pintado):
    """La mitad de lado, promediando solo lo pintado: el fondo no ensucia los bordes."""
    h, w = im.shape[0] // 2, im.shape[1] // 2
    p = pintado[:h * 2, :w * 2].reshape(h, 2, w, 2).astype(np.float32)
    n = p.sum((1, 3))
    suma = (im[:h * 2, :w * 2].reshape(h, 2, w, 2, -1) * p[..., None]).sum((1, 3))
    return suma / np.maximum(n, 1)[..., None], n > 0


def rellenar(im, pintado, vueltas):
    """Estira el color de cada isla hacia afuera: al ver la imagen de lejos o inclinada, el vecino no se cuela."""
    im, p = im.copy(), pintado.copy()
    for _ in range(vueltas):
        if p.all():
            break
        suma, n = np.zeros_like(im), np.zeros(p.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            a = [slice(max(0, dy), p.shape[0] + min(0, dy)), slice(max(0, dx), p.shape[1] + min(0, dx))]
            b = [slice(max(0, -dy), p.shape[0] + min(0, -dy)), slice(max(0, -dx), p.shape[1] + min(0, -dx))]
            suma[tuple(a)] += im[tuple(b)] * p[tuple(b)][..., None]
            n[tuple(a)] += p[tuple(b)]
        nuevos = ~p & (n > 0)
        im[nuevos] = suma[nuevos] / n[nuevos][:, None]
        p |= nuevos
    if p.any():
        im[~p] = im[pintado].mean(0)                 # el resto, del color medio: se comprime mejor y no asoma nunca
    return im


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 1e-9) ** (1 / 2.4) - 0.055)


def extremos(puntos, n=PUNTAS):
    """Los puntos más salidos en n direcciones repartidas: con ellos la envolvente cambia poco y es mucho más simple."""
    p = np.asarray(puntos, float)
    i = np.arange(n) + 0.5
    z, a = 1 - 2 * i / n, math.pi * (1 + 5 ** 0.5) * i
    r = np.sqrt(1 - z * z)
    d = np.concatenate([np.stack([r * np.cos(a), r * np.sin(a), z], 1), np.eye(3), -np.eye(3)])
    centro, escala = p.mean(0), np.maximum(np.ptp(p, axis=0), 1e-9)
    return p[np.unique(np.argmax((p - centro) / escala @ d.T, axis=0))]


def capsula(puntos, gajos=12, anillos=3):
    """Los puntos de una cápsula vertical que encierra a la figura: lo que usa un juego para un personaje."""
    p = np.asarray(puntos, float)
    lo, hi = p.min(0), p.max(0)
    c, alto = (lo + hi) / 2, hi[2] - lo[2]
    r = min(float(np.percentile(np.hypot(p[:, 0] - c[0], p[:, 1] - c[1]), 90)), alto / 2)
    out = [(c[0], c[1], lo[2]), (c[0], c[1], hi[2])]
    for s, z0 in ((-1, lo[2] + r), (1, hi[2] - r)):
        for k in range(anillos):
            e = math.pi / 2 * k / anillos
            out += [(c[0] + r * math.cos(e) * math.cos(a), c[1] + r * math.cos(e) * math.sin(a), z0 + s * r * math.sin(e))
                    for a in np.linspace(0, 2 * math.pi, gajos, endpoint=False)]
    return np.array(out)


def lejanas(quats, n):
    """Los índices de las n poses más distintas entre sí. `quats`: (poses, huesos, 4)."""
    q = np.asarray(quats, float)
    lejos = lambda i: (1 - np.abs((q * q[i]).sum(-1))).sum(-1)
    d, out = lejos(0), []
    while len(out) < min(n, len(q)):
        i = int(np.argmax(d))
        if out and d[i] < 1e-4:
            break
        d = np.minimum(d, lejos(i)) if out else lejos(i)
        out.append(i)
    return out


# ------------------------------------------------------------------------------------------------ medir (con Blender)
try:
    import bpy
    import bmesh
    from mathutils import Matrix, Vector
    from mathutils.bvhtree import BVHTree
    from . import superficies
except ImportError:             # los tests de arriba no lo necesitan
    bpy = None


def _malla(o, dg):
    """La malla terminada de una pieza, con sus modificadores (menos el esqueleto, que se apaga antes) y sus materiales."""
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    mats = [s.material for s in o.material_slots]
    if mats and [m for m in me.materials] != mats:
        cuales = np.zeros(len(me.polygons), 'i4')
        me.polygons.foreach_get('material_index', cuales)
        me.materials.clear()
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set('material_index', cuales)
    me.name = o.data.name
    return me


class _Forma:
    """Una malla en metros del mundo, en reposo y en unas cuantas poses, lista para medir."""

    def __init__(self, me, mw, doblar=None):
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
        t, v, k = np.empty(n * 3, 'i4'), np.empty(len(me.vertices) * 3, 'f4'), np.zeros(n, 'i4')
        me.loop_triangles.foreach_get('vertices', t)
        me.loop_triangles.foreach_get('material_index', k)
        me.vertices.foreach_get('co', v)
        m = np.array(mw)
        self.t, self.mat = t.reshape(-1, 3), k
        v = v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
        self.poses = [v] + (doblar(me, v) if doblar else [])
        self._arboles = {}
        self.mats = sorted(set(k.tolist()))

    def arbol(self, pose, mat):
        if (pose, mat) not in self._arboles:
            t = self.t if mat is None else self.t[self.mat == mat]
            self._arboles[pose, mat] = BVHTree.FromPolygons(self.poses[pose].tolist(), t.tolist(), all_triangles=True) if len(t) else None
        return self._arboles[pose, mat]

    def muestras(self, pose, mat, n=MUESTRAS):
        """Puntos repartidos por la superficie, más algunos vértices (las puntas)."""
        v, t = self.poses[pose], self.t if mat is None else self.t[self.mat == mat]
        if not len(t):
            return np.zeros((0, 3))
        azar = np.random.default_rng(7)
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
        i = azar.choice(len(t), n, p=area / area.sum()) if area.sum() > 0 else np.zeros(1, int)
        u, w = azar.random((2, len(i), 1))
        u, w = np.where(u + w > 1, 1 - u, u), np.where(u + w > 1, 1 - w, w)
        vs = np.unique(t)
        return np.concatenate([a[i] + u * (b[i] - a[i]) + w * (c[i] - a[i]), v[vs[azar.permutation(len(vs))[:n // 2]]]])


def _error(a, b):
    """Cuánto se aparta, en metros, una forma de la otra: lo peor de las dos, en todas las poses y material por material
    (para que una mancha de color tampoco cambie de borde)."""
    mats = a.mats
    peor = 0.0
    for pose in range(len(a.poses)):
        for m in (mats if len(mats) > 1 else [None]):
            for p, q in ((a, b), (b, a)):
                arbol = q.arbol(pose, m)
                if arbol is None:
                    return math.inf
                for x in p.muestras(pose, m, MUESTRAS if pose == 0 else MUESTRAS // 3).tolist():
                    peor = max(peor, arbol.find_nearest(x)[3] or 0.0)
    return peor


def _bordes(me):
    """Los vértices donde se juntan dos materiales: ahí la forma puede ser lisa, pero el dibujo no."""
    cual = np.zeros(len(me.polygons), 'i4')
    me.polygons.foreach_get('material_index', cual)
    if len(np.unique(cual)) < 2:
        return []
    vs, aristas = np.empty(len(me.loops), 'i4'), np.empty(len(me.loops), 'i4')
    me.loops.foreach_get('vertex_index', vs)
    me.loops.foreach_get('edge_index', aristas)
    cuantos = np.empty(len(me.polygons), 'i4')
    me.polygons.foreach_get('loop_total', cuantos)
    m = np.repeat(cual, cuantos)
    lo, hi = np.full(len(me.edges), 1 << 30), np.full(len(me.edges), -1)
    np.minimum.at(lo, aristas, m)
    np.maximum.at(hi, aristas, m)
    puntas = np.empty(len(me.edges) * 2, 'i4')
    me.edges.foreach_get('vertices', puntas)
    return np.unique(puntas.reshape(-1, 2)[hi > lo]).tolist()


class _Ligera:
    """Un objeto suelto para pasarle Decimate a una malla sin tocar la pieza."""

    def __init__(self, o):
        self.grupos = [g.name for g in o.vertex_groups]

    def __call__(self, me, parte, fijar=True):
        o = bpy.data.objects.new('bs_ligera', me)
        bpy.context.scene.collection.objects.link(o)
        try:
            for g in self.grupos:
                if o.vertex_groups.get(g) is None:
                    o.vertex_groups.new(name=g)
            m = o.modifiers.new('menos', 'DECIMATE')
            m.ratio, m.use_collapse_triangulate = parte, True
            borde = _bordes(me) if fijar else []
            if borde:                                # quietos: si no, la línea entre dos colores sale dentada
                o.vertex_groups.new(name='bs_borde').add(borde, 1.0, 'REPLACE')
                m.vertex_group, m.invert_vertex_group, m.vertex_group_factor = 'bs_borde', True, 1000
            dg = bpy.context.evaluated_depsgraph_get()
            dg.update()
            out = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
            if borde:
                o.vertex_groups.remove(o.vertex_groups['bs_borde'])
                o.data = out
                if o.vertex_groups.get('bs_borde') is None:
                    o.vertex_groups.new(name='bs_borde')
                o.vertex_groups.remove(o.vertex_groups['bs_borde'])
            return out
        finally:
            bpy.data.objects.remove(o)


def _triangulos(me):
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def _giro(baja, alta):
    """Cuántos grados se aparta la luz: la normal de la ligera contra la de la original, en el 95 % de la superficie. Una cara
    plana cuyas esquinas tomaron la normal de un canto redondeado se ve con una mancha en diagonal, aunque la forma sea casi exacta."""
    azar = np.random.default_rng(3)
    baja.calc_loop_triangles()
    area = np.array([x.area for x in baja.loop_triangles])
    if not area.sum():
        return 0.0
    arbol, tris, n = alta
    m, grados = baja.corner_normals, []
    for i in azar.choice(len(area), 800, p=area / area.sum()).tolist():
        x = baja.loop_triangles[i]
        u = azar.dirichlet((1, 1, 1)).tolist()
        p, k = Vector(), Vector()
        for v, l, w in zip(x.vertices, x.loops, u):
            p += baja.vertices[v].co * w
            k += m[l].vector * w
        q = _normal_en(arbol, tris, n, p)
        if q is not None and k.length > 1e-6:
            grados.append(math.degrees(k.angle(q)))
    return float(np.percentile(grados, 95)) if grados else 0.0


def _curva(o, me, mw, doblar, tol, lejos):
    """[(triángulos, error, malla, metros)], de la original a la más ligera que no se aparta más que `tol` por `lejos`. El error
    junta la forma (los metros) y la luz."""
    n = _triangulos(me)
    hasta, alta = tol * lejos, None
    curva, ligera = [(n, 0.0, me, 0.0)], _Ligera(o)
    if n <= MINIMO:
        return curva
    original, antes = _Forma(me, mw, doblar), me
    def probar(fijar):
        nonlocal alta
        m = ligera(antes, PASO, fijar)
        k = _triangulos(m)
        if k >= n * 0.97 or k < 4:                   # ya no se deja
            bpy.data.meshes.remove(m)
            return None
        metros = max(curva[-1][3], _error(original, _Forma(m, mw, doblar)))
        e = max(curva[-1][1], metros)
        if k <= 20000:
            alta = alta or _para_normales(me)
            _normales(m, alta)
            e = max(e, tol * _giro(m, alta) / GIRO)
        m.name = me.name
        return k, e, m, metros

    while n > 8:
        x = probar(True)
        if (x is None or x[1] > 1.5 * max(curva[-1][1], tol)) and len(original.mats) > 1:
            y = probar(False)                        # con los bordes de color quietos ya no da más: de lejos, que se muevan
            x = y if x is None or y and y[1] < x[1] else x
        if x is None:
            break
        curva.append(x)
        n, antes = x[0], x[2]
        if x[1] > hasta:
            break
    return curva


def _poses(arm, n=4):
    """Las matrices de los huesos en las poses más distintas de sus clips (o de la animación de la escena)."""
    s, ad = bpy.context.scene, arm.animation_data
    f0 = s.frame_current
    fotos, quats = [], []

    def mirar(a, b):
        for f in np.linspace(a, b, 7):
            s.frame_set(int(f))
            fotos.append({b.name: arm.matrix_world @ b.matrix @ b.bone.matrix_local.inverted() @ arm.matrix_world.inverted()
                          for b in arm.pose.bones})
            quats.append([tuple(b.matrix_basis.to_quaternion()) for b in arm.pose.bones])

    pistas = [t for t in ad.nla_tracks if len(t.strips)] if ad else []
    if pistas:
        antes, accion = [(t, t.mute, t.is_solo) for t in pistas], ad.action
        ad.action = None
        for t in pistas:
            t.mute, t.is_solo = False, True
            mirar(t.strips[0].frame_start, t.strips[-1].frame_end)
            t.is_solo = False
        for t, m, solo in antes:
            t.mute, t.is_solo = m, solo
        ad.action = accion
    else:
        mirar(s.frame_start, s.frame_end)
    s.frame_set(f0)
    return [fotos[i] for i in lejanas(quats, n)]


def _doblador(o, poses):
    """Una función que da los vértices de una malla de `o` en cada pose, según sus pesos."""
    nombres = [g.name for g in o.vertex_groups]
    huesos = [i for i, n in enumerate(nombres) if poses and n in poses[0]]
    if len(huesos) < 2:
        return None                                  # va entera con un hueso: doblado o no, la forma es la misma
    col = {g: k for k, g in enumerate(huesos)}

    def doblar(me, v):
        w = np.zeros((len(v), len(huesos)), 'f4')
        for x in me.vertices:
            for g in x.groups:
                if g.group in col:
                    w[x.index, col[g.group]] = g.weight
        w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
        h = np.concatenate([v, np.ones((len(v), 1))], 1)
        out = []
        for p in poses:
            m = np.array([np.array(p[nombres[i]]) for i in huesos])
            out.append(np.einsum('vb,bij,vj->vi', w, m[:, :3], h, optimize=True))
        return out
    return doblar


def _para_normales(me):
    me.calc_loop_triangles()
    v = [x.co.copy() for x in me.vertices]
    tris = [([v[i] for i in t.vertices], tuple(t.loops)) for t in me.loop_triangles]
    return BVHTree.FromPolygons(v, [tuple(t.vertices) for t in me.loop_triangles], all_triangles=True), tris, me.corner_normals


def _normal_en(arbol, tris, n, x):
    """La normal con la que se ve la malla en su punto más cercano a x."""
    q, plana, i, _ = arbol.find_nearest(x)
    if q is None:
        return None
    (a, b, c), ls = tris[i]
    e0, e1, e2 = b - a, c - a, q - a
    d00, d01, d11, d20, d21 = e0.dot(e0), e0.dot(e1), e1.dot(e1), e2.dot(e0), e2.dot(e1)
    den = d00 * d11 - d01 * d01
    s, t = ((d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den) if abs(den) > 1e-20 else (0.0, 0.0)
    m = n[ls[0]].vector * (1 - s - t) + n[ls[1]].vector * s + n[ls[2]].vector * t
    return m.normalized() if m.length > 1e-6 else plana


def _normales(baja, alta):
    """Le pone a la ligera las normales de la original: la luz resbala por ella igual, aunque tenga menos caras. Cada esquina
    mira un poco hacia adentro de su cara: así un canto vivo sigue vivo."""
    out = [(0.0, 0.0, 1.0)] * len(baja.loops)
    for p in baja.polygons:
        for li in p.loop_indices:
            m = _normal_en(*alta, baja.vertices[baja.loops[li].vertex_index].co.lerp(p.center, 0.05))
            out[li] = tuple(m if m is not None else p.normal)
    baja.polygons.foreach_set('use_smooth', [True] * len(baja.polygons))
    baja.normals_split_custom_set(out)


def _holguras(objs, mallas, mw, tol):
    """Un calco va a un milímetro de la piel: si ella o él se apartan más que eso, lo tapa. Baja la tolerancia de los dos."""
    encima = [o for o in objs if 'bs_cara' in o or any(m.type == 'SHRINKWRAP' for m in o.modifiers)
              or '"attach"' in o.get('bs_geom', '') or '"onSurface"' in o.get('bs_geom', '')]
    if not encima:
        return
    formas = {o.name: _Forma(mallas[o.name], mw[o.name]) for o in objs}
    caja = {n: (f.poses[0].min(0), f.poses[0].max(0)) for n, f in formas.items() if len(f.poses[0])}
    for o in encima:
        if o.name not in caja:
            continue
        p = formas[o.name].muestras(0, None, 300)
        for q in objs:
            if q is o or q.name not in caja or (caja[q.name][0] > caja[o.name][1] + tol[o.name]).any() \
                    or (caja[q.name][1] < caja[o.name][0] - tol[o.name]).any():
                continue
            d = np.array([formas[q.name].arbol(0, None).find_nearest(x)[3] for x in p.tolist()])
            if np.mean(d < 0.004) < 0.5:             # no va pegado a esa pieza
                continue
            libre = max(0.35 * float(np.percentile(d, 25)), 2e-5)
            tol[o.name], tol[q.name] = min(tol[o.name], libre), min(tol[q.name], libre)


# ------------------------------------------------------------------------------------------------ del material a imágenes
_VIAJAN = {'TEX_IMAGE', 'NORMAL_MAP', 'UVMAP', 'SEPARATE_COLOR', 'VERTEX_COLOR', 'REROUTE', 'MAPPING', 'TEX_COORD'}
_DE_SUPERFICIE = ('Base Color', 'Roughness', 'Metallic', 'Normal')


def _bsdf(m):
    return next((n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if m and m.node_tree else None


def no_viaja(m):
    """Si el color, el brillo, el metal o el relieve del material salen de nodos que ningún formato de intercambio lleva."""
    p = _bsdf(m)
    pila, vistos = [l.from_node for k in _DE_SUPERFICIE for l in p.inputs[k].links] if p else [], set()
    while pila:
        n = pila.pop()
        if n.type not in _VIAJAN:
            return True
        if n.name not in vistos:
            vistos.add(n.name)
            pila += [l.from_node for i in n.inputs for l in i.links]
    return False


def _desplegar(objs, lado):
    """Una red de UV para todas las piezas en una sola imagen, con el mismo detalle por metro en todas."""
    vl = bpy.context.view_layer
    for o in bpy.context.selected_objects:
        o.select_set(False)
    quietas = []
    for o in objs:
        uv = o.data.uv_layers.get('bs_juego') or o.data.uv_layers.new(name='bs_juego', do_init=False)
        o.data.uv_layers.active = uv
        v = np.empty(len(o.data.vertices) * 3, 'f4')
        o.data.vertices.foreach_get('co', v)
        quietas.append(v)
        m = np.array(o.matrix_world)[:3, :3]
        o.data.vertices.foreach_set('co', (v.reshape(-1, 3) @ m.T).astype('f4').ravel())     # a tamaño real mientras se despliega
        o.select_set(True)
    vl.objects.active = objs[0]
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.0, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode='OBJECT')
    for o in objs:
        me = o.data
        uv = np.empty(len(me.loops) * 2, 'f4')
        me.uv_layers['bs_juego'].data.foreach_get('uv', uv)
        uv = uv.reshape(-1, 2)
        me.calc_loop_triangles()
        t = np.empty(len(me.loop_triangles) * 3, 'i4')
        me.loop_triangles.foreach_get('loops', t)
        a, b, c = (uv[t.reshape(-1, 3)[:, i]] for i in range(3))
        plana = np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]).sum() / 2
        real = sum(p.area for p in me.polygons)
        me.uv_layers['bs_juego'].data.foreach_set('uv', (uv * math.sqrt(real / max(plana, 1e-12))).astype('f4').ravel())
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(rotate=True, scale=True, shape_method='AABB', margin_method='FRACTION', margin=_hueco(lado) / lado)
    bpy.ops.object.mode_set(mode='OBJECT')
    for o, v in zip(objs, quietas):
        o.data.vertices.foreach_set('co', v)
        o.data.update()


def _hueco(lado):
    return max(4, lado // 128)


class _ComoLuz:
    """Mientras dura, el material brilla con sus propios valores: (color) o (1, rugosidad, metal). Así se copian tal cual."""

    def __init__(self, m, que, lejos):
        self.nt, self.nuevos, n = m.node_tree, [], m.node_tree.nodes
        self.sale = next((x for x in n if x.type == 'OUTPUT_MATERIAL' and x.is_active_output), None) or self._nodo('ShaderNodeOutputMaterial')
        self.antes = self.sale.inputs['Surface'].links[0].from_socket if self.sale.inputs['Surface'].links else None
        # un dibujo más fino que un punto de la imagen haría grano: los patrones que se borran con la distancia se leen como
        # si la cámara estuviera donde un punto de la imagen mide un píxel
        self.ojos = []
        for c in [x for x in n if x.type == 'CAMERA']:
            for l in [l for l in c.outputs['View Distance'].links]:
                v = self._nodo('ShaderNodeValue')
                v.outputs[0].default_value = lejos
                self.ojos.append((l.from_socket, l.to_socket))
                self.nt.links.new(v.outputs[0], l.to_socket)
        # cada muestra de la imagen lanza sus propios rayos para buscar cantos y rincones: con pocos por muestra alcanza
        self.rayos = [(x, x.samples) for x in n if x.type == 'AMBIENT_OCCLUSION']
        for x, _ in self.rayos:
            x.samples = 1 if que == 'relieve' else 4
        if que == 'relieve':
            return
        p, e = _bsdf(m), self._nodo('ShaderNodeEmission')
        if que == 'color':
            self._pasar(p.inputs['Base Color'] if p else None, e.inputs[0], (0.5, 0.5, 0.5, 1))
        else:
            c = self._nodo('ShaderNodeCombineColor')
            c.inputs[0].default_value = 1.0
            self._pasar(p.inputs['Roughness'] if p else None, c.inputs[1], 0.5)
            self._pasar(p.inputs['Metallic'] if p else None, c.inputs[2], 0.0)
            self.nt.links.new(c.outputs[0], e.inputs[0])
        self.nt.links.new(e.outputs[0], self.sale.inputs['Surface'])

    def _nodo(self, tipo):
        x = self.nt.nodes.new(tipo)
        self.nuevos.append(x)
        return x

    def _pasar(self, de, a, si_no):
        if de is None:
            a.default_value = si_no
        elif de.links:
            self.nt.links.new(de.links[0].from_socket, a)
        else:
            a.default_value = de.default_value

    def volver(self):
        for de, a in self.ojos:
            self.nt.links.new(de, a)
        for x, k in self.rayos:
            x.samples = k
        if self.antes:
            self.nt.links.new(self.antes, self.sale.inputs['Surface'])
        for x in self.nuevos:
            self.nt.nodes.remove(x)


def _guardar(nombre, px, color):
    h, w = px.shape[:2]
    im = bpy.data.images.new(nombre, w, h, alpha=False)
    im.colorspace_settings.name = 'sRGB' if color else 'Non-Color'
    out = np.ones((h, w, 4), 'f4')
    out[..., :3] = np.clip(px, 0, 1)
    im.pixels.foreach_set(out.ravel())
    im.pack()
    return im


def _hornear(objs, lado, area, nombre):
    """Color, (rugosidad, metal) y relieve de todas las piezas, cada uno en una imagen. Devuelve {cuál: imagen}."""
    s = bpy.context.scene
    r, c = s.render, s.cycles
    antes = (r.engine, c.samples, c.use_denoising, c.use_adaptive_sampling, c.device)
    r.engine, c.samples, c.use_denoising, c.use_adaptive_sampling, c.device = 'CYCLES', 2, False, False, 'CPU'
    k = 2 if lado <= 1024 else 1                     # dibujada al doble y achicada, los bordes salen suaves; una grande ya lo son
    mats = list({m.name: m for o in objs for m in o.data.materials if m}.values())
    punto = math.sqrt(area / 0.55) / lado            # metros por punto de la imagen, más o menos
    lejos = distancia(punto * PANTALLA)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
        o.hide_render = False
    bpy.context.view_layer.objects.active = objs[0]
    nodos = []
    for m in mats:
        t = m.node_tree.nodes.new('ShaderNodeTexImage')
        nodos.append((m, t, m.node_tree.nodes.active))
        m.node_tree.nodes.active = t
    out, pintado = {}, None
    try:
        for que in ('datos', 'color', 'relieve'):
            im = bpy.data.images.new('bs_' + que, lado * k, lado * k, alpha=False, float_buffer=True)
            im.colorspace_settings.name = 'Linear Rec.709' if que == 'color' else 'Non-Color'
            for _, t, _ in nodos:
                t.image = im
            # un grano más fino que un punto de la imagen tiene que promediarse: con pocas muestras queda como lija
            c.samples = (16 if k == 2 else 32) if que == 'relieve' else (2 if k == 2 else 4)
            luces = [_ComoLuz(m, que, lejos) for m in mats]
            try:
                bpy.ops.object.bake(type='NORMAL' if que == 'relieve' else 'EMIT', use_clear=False, margin=0, uv_layer='bs_juego',
                                    **({'normal_space': 'TANGENT'} if que == 'relieve' else {}))
            finally:
                for x in luces:
                    x.volver()
            px = np.empty((lado * k) ** 2 * 4, 'f4')
            im.pixels.foreach_get(px)
            bpy.data.images.remove(im)
            px = px.reshape(lado * k, lado * k, 4)[..., :3]
            if pintado is None:
                pintado = px[..., 0] > 0.5           # el rojo de `datos` vale 1 donde hay pieza
            chica, p = achicar(px, pintado) if k == 2 else (px, pintado)
            if que == 'relieve':
                v = chica * 2 - 1
                chica = v / np.maximum(np.linalg.norm(v, axis=2, keepdims=True), 1e-6) * 0.5 + 0.5
            chica = rellenar(chica, p, _hueco(lado))
            out[que] = _guardar('%s_%s' % (nombre, que), srgb(chica) if que == 'color' else chica, que == 'color')
    finally:
        for m, t, activo in nodos:
            m.node_tree.nodes.remove(t)
            if activo:
                m.node_tree.nodes.active = activo
        r.engine, c.samples, c.use_denoising, c.use_adaptive_sampling, c.device = antes
    return out


def _vestir(objs, imagenes):
    """Cada material, copiado con las imágenes en lugar de sus nodos: conserva el barniz, la transparencia y la luz propia."""
    nuevos = {}
    for m in {m.name: m for o in objs for m in o.data.materials if m}.values():
        n = m.copy()
        nombre, m.name = m.name, m.name + '.nodos'
        n.name = nombre
        if 'bs_surface' in n:
            superficies.quitar(n)
            del n['bs_surface']
        nt, p = n.node_tree, _bsdf(n)
        if p is None:
            continue
        for k in _DE_SUPERFICIE:
            for l in list(p.inputs[k].links):
                nt.links.remove(l)
        usados, pila = set(), [x for x in nt.nodes if x.type == 'OUTPUT_MATERIAL']
        while pila:                                  # lo que ya no llega a la salida, fuera
            x = pila.pop()
            if x.name not in usados:
                usados.add(x.name)
                pila += [l.from_node for i in x.inputs for l in i.links]
        for x in [x for x in nt.nodes if x.name not in usados]:
            nt.nodes.remove(x)

        uv = nt.nodes.new('ShaderNodeUVMap')
        uv.uv_map = 'bs_juego'

        def foto(que):
            t = nt.nodes.new('ShaderNodeTexImage')
            t.image = imagenes[que]
            nt.links.new(uv.outputs[0], t.inputs[0])
            return t.outputs[0]
        nt.links.new(foto('color'), p.inputs['Base Color'])
        sep = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(foto('datos'), sep.inputs[0])
        nt.links.new(sep.outputs[1], p.inputs['Roughness'])
        nt.links.new(sep.outputs[2], p.inputs['Metallic'])
        rel = nt.nodes.new('ShaderNodeNormalMap')
        rel.uv_map = 'bs_juego'
        nt.links.new(foto('relieve'), rel.inputs[1])
        nt.links.new(rel.outputs[0], p.inputs['Normal'])
        nuevos[m.name] = n
    for o in objs:
        me = o.data
        for i, m in enumerate(me.materials):
            if m and m.name in nuevos:
                me.materials[i] = nuevos[m.name]
        for u in [u.name for u in me.uv_layers if u.name != 'bs_juego']:
            me.uv_layers.remove(me.uv_layers[u])


# ------------------------------------------------------------------------------------------------ chocar
def _envolvente(nombre, puntos):
    bm = bmesh.new()
    for p in puntos:
        bm.verts.new(p)
    r = bmesh.ops.convex_hull(bm, input=bm.verts)
    sobra = {x for x in r['geom_interior'] + r['geom_unused'] if isinstance(x, bmesh.types.BMVert)}
    bmesh.ops.delete(bm, geom=list(sobra), context='VERTS')
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    vol = abs(bm.calc_volume())
    me = bpy.data.meshes.new(nombre)
    bm.to_mesh(me)
    bm.free()
    return me, vol


def choques(piezas, modo, personajes):
    """Las formas con las que choca un juego: pocas, simples y cerradas. `piezas`: {nombre: puntos en el mundo};
    `personajes`: {nombre: sus piezas}. Solo (`auto`), una cápsula por personaje y una envolvente por cada otra pieza."""
    todos = np.concatenate(list(piezas.values()))
    if modo == 'box':
        lo, hi = todos.min(0), todos.max(0)
        quedan = [('Caja', np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]))]
    elif modo == 'capsule':
        quedan = [('Capsula', capsula(todos))]
    elif modo == 'hull':
        quedan = [('Envolvente', extremos(todos))]
    else:
        quedan, suyas = [], set()
        if modo == 'auto':
            for n, ps in personajes.items():
                suyas |= set(ps)
                quedan.append((n, capsula(np.concatenate([piezas[p] for p in ps]))))
        quedan += [(n, extremos(p)) for n, p in piezas.items() if len(p) > 3 and n not in suyas]
    hechas = []
    for n, p in quedan:
        me, vol = _envolvente(n + '_colision', p)
        hechas.append((vol, n, me))
    grande = float(np.ptp(todos, axis=0).max())
    hechas.sort(key=lambda x: -x[0])
    out, dentro = [], []
    for vol, n, me in hechas:
        planos = [(f.normal.copy(), f.center.copy()) for f in me.polygons]
        # lo que queda dentro de otra forma (o apenas asoma: un calco, un botón), y las migajas, no cambian con qué choca nadie
        v = np.array([v.co for v in me.vertices])
        if out and (np.ptp(v, axis=0).max() < 0.08 * grande or any(all((v.co - c).dot(k) < 0.015 * grande for v in me.vertices for k, c in d) for d in dentro)):
            bpy.data.meshes.remove(me)
            continue
        o = bpy.data.objects.new(n + '_colision', me)
        bpy.context.scene.collection.objects.link(o)
        out.append(o)
        dentro.append(planos)
    return out


# ------------------------------------------------------------------------------------------------ todo junto
def _imagen_menor(im, lado):
    c = im.copy()
    c.scale(max(1, lado), max(1, lado))
    c.pack()
    return c


class Version:
    """La versión para juegos de unas piezas. `poner(0)` deja la de cerca en la escena; `poner(1)`, la primera de lejos."""

    def __init__(self, objetos, tope=None, textura=None, copias=0):
        from . import rig
        s = bpy.context.scene
        self.avisos, self.quedan = [], {}
        self.objs = []
        for o in objetos:
            if o.type in ('CURVE', 'FONT', 'SURFACE', 'META'):
                self._a_malla(o)
            if o.type == 'MESH' and len(o.data.polygons):
                self.objs.append(o)
        if not self.objs:
            raise ValueError('No hay ninguna pieza con superficie para preparar: revisa -Objects')
        brazos = {m.object for o in self.objs for m in o.modifiers if m.type == 'ARMATURE' and m.object}
        brazos |= {o for o in objetos if o.type == 'ARMATURE'}
        self.personajes = {}
        for o in self.objs:
            arm = next((m.object for m in o.modifiers if m.type == 'ARMATURE' and m.object), None)
            x = o
            while arm is None and x is not None:
                arm, x = (x if x.type == 'ARMATURE' else None), x.parent
            if arm:
                self.personajes.setdefault(arm.name, []).append(o.name)
        poses = {a.name: _poses(a) for a in brazos}

        with rig.en_reposo():
            apagados = [(m, m.show_viewport) for o in self.objs for m in o.modifiers if m.type == 'ARMATURE']
            for m, _ in apagados:
                m.show_viewport = False
            dg = bpy.context.evaluated_depsgraph_get()
            dg.update()
            self.mw = {o.name: o.matrix_world.copy() for o in self.objs}
            mallas = {o.name: _malla(o, dg) for o in self.objs}
            puntos = {n: self._mundo(mallas[n], self.mw[n]) for n in mallas}
            self.puntos = puntos
            todos = np.concatenate(list(puntos.values()))
            self.tamano = float(np.ptp(todos, axis=0).max())
            self.alto = float(np.ptp(todos[:, 2])) or self.tamano
            tol = {n: min(self.tamano / PANTALLA, max(float(np.ptp(p, axis=0).max()), 1e-6) / PIEZA) for n, p in puntos.items()}
            _holguras(self.objs, mallas, self.mw, tol)
            self.tol = tol
            self._curvas(mallas, poses, LEJOS ** copias if not tope else 400)
            self._elegir(tope, copias)
            self._hacer(0)
            self.antes = sum(c[0][0] for c in self.curvas.values())
            self.lado, self.con_textura = 0, []
            if textura != 0:
                self._texturas(textura)
            for m, v in apagados:
                m.show_viewport = v
        bpy.context.view_layer.update()

    @staticmethod
    def _mundo(me, mw):
        v = np.empty(len(me.vertices) * 3, 'f4')
        me.vertices.foreach_get('co', v)
        m = np.array(mw)
        return v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]

    @staticmethod
    def _a_malla(o):
        for x in bpy.context.selected_objects:
            x.select_set(False)
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.convert(target='MESH')

    def _curvas(self, mallas, poses, lejos):
        self.curvas, iguales = {}, {}
        for o in self.objs:
            n, me = o.name, mallas[o.name]
            por = None
            if o.data.shape_keys:
                por = 'tiene gestos'
            elif any(x.type == 'TEX_IMAGE' for m in me.materials if m and m.node_tree for x in m.node_tree.nodes):
                por = 'tiene imágenes'
            if por:
                if _triangulos(me) > MINIMO:
                    self.quedan[n] = por
                self.curvas[n] = [(_triangulos(me), 0.0, me, 0.0)]
                continue
            # las copias de una misma pieza (las patas de una mesa) se calculan una vez y comparten la malla
            clave = (o.data.name, tuple(round(x, 5) for r in self.mw[n].to_3x3() for x in r), round(self.tol[n], 7),
                     tuple(m.name if m else '' for m in me.materials)) if not len(o.modifiers) else n
            if clave not in iguales:
                arm = next((m.object for m in o.modifiers if m.type == 'ARMATURE' and m.object), None)
                doblar = _doblador(o, poses[arm.name]) if arm else None
                iguales[clave] = _curva(o, me, self.mw[n], doblar, self.tol[n], lejos)
            self.curvas[n] = iguales[clave]

    def _elegir(self, tope, copias):
        nombres = [o.name for o in self.objs]
        curvas = [[x[:2] for x in self.curvas[n]] for n in nombres]
        tols = [self.tol[n] for n in nombres]
        ix, self.k = repartir(curvas, tols, tope)
        self.niveles = [dict(zip(nombres, ix))]
        if tope and sum(c[i][0] for c, i in zip(curvas, ix)) > tope:
            self.avisos.append('No se puede bajar a %d triángulos sin romper la forma: quedó en %d. Junta o quita piezas chicas.'
                               % (tope, sum(c[i][0] for c, i in zip(curvas, ix))))
        elif self.k > 3:
            self.avisos.append('Con ese tope de triángulos la forma se aparta %.0f veces más de lo que pasa desapercibido de cerca: '
                               'mírala antes de entregarla' % self.k)
        for c in range(1, copias + 1):
            otro = {n: max(elegir(cu, t * max(self.k, 1.0) * LEJOS ** c), i) for n, cu, t, i in zip(nombres, curvas, tols, ix)}
            if self.triangulos(otro) > 0.75 * self.triangulos(self.niveles[-1]):
                self.avisos.append('No hay más que una copia que valga la pena: la siguiente casi no ahorra triángulos' if c == 2 else
                                   'El modelo ya es tan simple que una copia para lejos no ahorra casi nada' if c == 1 else
                                   'La copia %d para lejos no ahorra casi nada: se dejan %d' % (c, c - 1))
                break
            self.niveles.append(otro)

    def triangulos(self, nivel):
        return sum(self.curvas[n][i][0] for n, i in nivel.items())

    def error(self, nivel):
        return max(self.curvas[n][i][3] for n, i in nivel.items())

    def _hacer(self, nivel):
        """Pone en cada pieza su malla de ese nivel, sin modificadores (menos el esqueleto)."""
        self.hechas = getattr(self, 'hechas', {})
        for o in self.objs:
            i = self.niveles[nivel][o.name]
            curva = self.curvas[o.name]
            if o.data.shape_keys:
                continue
            clave = (id(curva), i)
            if clave not in self.hechas:
                if i:
                    _normales(curva[i][2], _para_normales(curva[0][2]))
                self.hechas[clave] = curva[i][2]
            for m in [m for m in o.modifiers if m.type != 'ARMATURE']:
                o.modifiers.remove(m)
            for x in o.material_slots:
                x.link = 'DATA'
            o.data = self.hechas[clave]

    def _texturas(self, lado):
        objs = [o for o in self.objs if not o.data.shape_keys and any(no_viaja(m) for m in o.data.materials)]
        faltan = sorted({m.name for o in self.objs if o.data.shape_keys for m in o.data.materials if no_viaja(m)})
        if faltan:
            self.avisos.append('Van lisos, porque la pieza tiene gestos: %s' % ', '.join(faltan))
        if not objs:
            return
        for o in objs:                               # cada pieza lleva su trozo del dibujo: nada de compartir malla
            if o.data.users > 1:
                o.data = o.data.copy()
        area = sum(f.area for o in objs for f in self._real(o))
        lado = int(lado or lado_textura(area, self.tamano))
        self.con_textura = [o.name for o in objs]
        self.materiales = sorted({m.name for o in objs for m in o.data.materials if m})
        luz = sorted({m.name for o in objs for m in o.data.materials if m and superficies.deja_pasar(m)})
        if luz:
            self.avisos.append('La luz que atraviesa no viaja en el archivo, va solo el color: %s. En el motor, ponles un material de hoja '
                               'o de cera' % ', '.join(luz))
        _desplegar(objs, lado)
        self.imagenes = _hornear(objs, lado, area, 'Modelo')
        _vestir(objs, self.imagenes)
        self.lado = lado
        self.base = {o.name: o.data for o in objs}
        self.nombres = {m: m.name for o in objs for m in o.data.materials if m}

    def _real(self, o):
        class F:
            pass
        v = self._mundo(o.data, self.mw[o.name])
        for p in o.data.polygons:
            f, q = F(), v[list(p.vertices)]
            f.area = float(np.linalg.norm(sum(np.cross(q[i] - q[0], q[i + 1] - q[0]) for i in range(1, len(q) - 1)))) / 2
            yield f

    def lejos(self, c):
        """Cambia la escena a la copia `c` para ver de lejos. Las que llevan imágenes salen de la de cerca: la red de UV es la misma."""
        menor = {}
        for o in self.objs:
            n, i = o.name, self.niveles[c][o.name]
            if n not in self.con_textura:
                continue
            curva, cerca = self.curvas[n], self.base[n]
            me = cerca
            if i > self.niveles[0][n]:
                me = _Ligera(o)(cerca, curva[i][0] / _triangulos(cerca))
                _normales(me, _para_normales(curva[0][2]))
            for k, m in enumerate(me.materials):
                if m and m not in menor:
                    x = m.copy()
                    nombre = self.nombres[m]         # en todas las copias el material se llama igual
                    otro = bpy.data.materials.get(nombre)
                    if otro:
                        otro.name = nombre + '.otra'
                    x.name = nombre
                    for t in [t for t in x.node_tree.nodes if t.type == 'TEX_IMAGE' and t.image in self.imagenes.values()]:
                        if t.image.name not in menor:
                            menor[t.image.name] = _imagen_menor(t.image, max(64, self.lado // LEJOS ** c))
                        t.image = menor[t.image.name]
                    menor[m] = x
            mats = [menor.get(m) for m in me.materials]
            if me is cerca:
                me = cerca.copy()
            for k, m in enumerate(mats):
                me.materials[k] = m
            o.data = me
        resto = [o for o in self.objs if o.name not in self.con_textura]
        todos, self.objs = self.objs, resto
        self._hacer(c)
        self.objs = todos

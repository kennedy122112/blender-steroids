"""`face`: le da expresiones a un personaje cuya cara son piezas pegadas a la cabeza (ojos, brillos, boca). Con sus siluetas
arma dos mallas iguales a ellas que se deforman (una shape key por expresión), oculta las piezas originales y anima gestos,
parpadeos y mirada. Las formas y el tiempo los calcula gestos.py. Repetirlo rehace lo suyo sin duplicar nada."""
import json

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

from . import camara, gestos as G, ops, rig, validar

np = G.np
MARCA = 'bs_cara'


def _malla(o, dg):
    """(vértices en el mundo, aristas) de un objeto como se ve."""
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    try:
        v = np.empty(3 * len(me.vertices))
        me.vertices.foreach_get('co', v)
        a = np.empty(2 * len(me.edges), int)
        me.edges.foreach_get('vertices', a)
    finally:
        e.to_mesh_clear()
    m = np.array(o.matrix_world)
    return v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3], a.reshape(-1, 2)


def _sueltas(v, a):
    """Las partes de una malla que no se tocan entre sí: los dos ojos pueden ser un solo objeto."""
    padre = list(range(len(v)))

    def raiz(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i
    for i, j in a:
        padre[raiz(i)] = raiz(j)
    r = np.array([raiz(i) for i in range(len(v))])
    for x in np.unique(r):
        idx = np.nonzero(r == x)[0]
        if len(idx) > 2:
            nuevo = np.full(len(v), -1)
            nuevo[idx] = np.arange(len(idx))
            yield v[idx], nuevo[a[r[a[:, 0]] == x]]


class _Pared:
    """La superficie de la cabeza en reposo, y el plano que la toca en un punto."""

    def __init__(self, cabeza, dg):
        e = cabeza.evaluated_get(dg)
        me = e.to_mesh()
        try:
            m = cabeza.matrix_world
            v = [m @ x.co for x in me.vertices]
            self.arbol = BVHTree.FromPolygons(v, [tuple(p.vertices) for p in me.polygons])
        finally:
            e.to_mesh_clear()
        p = np.array(v)
        self.centro, self.ancho = (p.min(0) + p.max(0)) / 2, float(np.ptp(p, 0)[:2].max())
        self.sobre = 0.004 * self.ancho              # separación de la piel: al pasar de una forma a otra no se hunde

    def plano(self, c):
        """(centro, ejes) del plano de la cara en un punto: hacia la izquierda del personaje, hacia arriba y hacia afuera."""
        q, n, _, _ = self.arbol.find_nearest(Vector(c))
        n = np.array(n)
        if n @ (np.array(q) - self.centro) < 0:
            n = -n
        izq = np.cross([0.0, 0.0, 1.0], n)
        izq = izq / max(np.linalg.norm(izq), 1e-9)    # si mira a -Y, su izquierda es +X
        return np.array(q), np.array([izq, np.cross(n, izq), n])

    def pegar(self, puntos, c, ejes, capa=0):
        """Puntos (n x 2, en metros) del plano, llevados a la superficie."""
        out, n = [], Vector(ejes[2])
        for x, y in puntos.reshape(-1, 2):
            p = Vector(c + ejes[0] * x + ejes[1] * y)
            q, m, _, _ = self.arbol.ray_cast(p + n * self.ancho, -n)
            if q is None or (q - p).length > 0.5 * self.ancho:
                q, m, _, _ = self.arbol.find_nearest(p)
            if m.dot(n) < 0:
                m = -m
            out.append(q + m * self.sobre * (1 + 0.5 * capa))
        return np.array(out)


class _Pieza:
    """Una silueta de la cara: dónde está, cuánto mide y sus bordes."""

    def __init__(self, v, a, pared, material, plano=None):
        self.c, self.ejes = plano or pared.plano(v.mean(0))
        p = (v - self.c) @ self.ejes[:2].T
        self.en, self.a, self.b, self.arriba, self.abajo = G.tira(p, a)
        self.material = material

    def centrar(self, pared):
        """El plano pasa por el centro de la silueta: de ahí se mide todo."""
        self.c = self.c + self.en @ self.ejes[:2]
        self.en = np.zeros(2)


def _piezas(nombres, dg, pared, avisos):
    out = []
    for n in nombres:
        o = bpy.data.objects[n]
        mat = o.active_material
        v, a = _malla(o, dg)
        partes = list(_sueltas(v, a))
        if not partes:
            avisos.append('«%s» no tiene forma: se ignora' % n)
        out += [(v, a, mat) for v, a in partes]
    return out


def _lista(spec, k):
    v = spec.get(k) or []
    return [v] if isinstance(v, str) else list(v)


class _Dibujo:
    """Una malla hecha de rejillas, con la misma forma para cada expresión."""

    def __init__(self):
        self.formas, self.materiales = {}, []        # {nombre: [puntos en el mundo por rejilla]}

    def poner(self, nombre, puntos, material=None):
        self.formas.setdefault(nombre, []).append(puntos)
        if material is not None:
            self.materiales.append(material)

    def objeto(self, nombre, cabeza):
        inv = np.array(cabeza.matrix_world.inverted())
        local = {k: np.concatenate(v) @ inv[:3, :3].T + inv[:3, 3] for k, v in self.formas.items()}
        base, n = local.pop('neutral'), G.COLUMNAS * G.FILAS
        cs = np.concatenate([G.caras() + n * i for i in range(len(self.materiales))])
        me = bpy.data.meshes.new(nombre)
        me.from_pydata(base.tolist(), [], cs.tolist())
        distintos = list(dict.fromkeys(self.materiales))
        for m in distintos:
            me.materials.append(m)
        por = len(G.caras())
        me.polygons.foreach_set('material_index', np.repeat([distintos.index(m) for m in self.materiales], por))
        me.shade_smooth()
        me.update()
        o = bpy.data.objects.new(nombre, me)
        (cabeza.users_collection[0] if cabeza.users_collection else ops._scene().collection).objects.link(o)
        o.parent = cabeza
        o.matrix_parent_inverse = Matrix()
        o.shape_key_add(name='Basis', from_mix=False)
        for k, v in local.items():
            if np.abs(v - base).max() < 1e-7:
                continue
            kb = o.shape_key_add(name=k, from_mix=False)
            kb.data.foreach_set('co', v.ravel())
            kb.value = 0.0
        return o


def _dibujar(spec, dg, pared, avisos):
    """(malla de los ojos, malla de cejas y boca o None, qué encontró)"""
    todas = G.catalogo(spec)
    crudos = _piezas(_lista(spec, 'eyes'), dg, pared, avisos)
    ojos = [_Pieza(v, a, pared, m) for v, a, m in crudos]
    if not ojos:
        raise ValueError('eyes: esos objetos no tienen forma')
    for o in ojos:
        o.centrar(pared)
        o.capas = []
    medio = np.mean([o.c for o in ojos], 0) if len(ojos) > 1 else pared.centro
    frente = np.mean([o.ejes[2] for o in ojos], 0) * [1, 1, 0]
    frente = frente / max(np.linalg.norm(frente), 1e-9)
    izquierda = np.cross([0.0, 0.0, 1.0], frente)
    for o in ojos:
        o.lado = 1 if (o.c - medio) @ izquierda >= 0 else -1    # 1: el izquierdo del personaje
        o.nariz = -o.lado
    for que in ('pupils', 'highlights'):
        for v, a, m in _piezas(_lista(spec, que), dg, pared, avisos):
            o = min(ojos, key=lambda o: np.linalg.norm(o.c - v.mean(0)))
            o.capas.append((que, _Pieza(v, a, pared, m, (o.c, o.ejes))))

    dibujo, hay_pupila = _Dibujo(), bool(spec.get('pupils'))
    vistas = {'neutral': {}, **{k: v for k, v in todas.items() if k != 'neutral'}, 'blink': G.PARPADEO}
    for o in ojos:
        base, tam = G.rejilla(o.arriba, o.abajo), np.array([o.a, o.b])
        tam_pupila = max([p.a / o.a for q, p in o.capas if q == 'pupils'] or [0.5])
        for nombre, e in list(vistas.items()) + [('look_' + m, None) for m in G.MIRADAS]:
            v = (e or {}).get('eyes', {})
            corre = np.zeros(2) if e is not None else G.corrida(nombre[5:], hay_pupila, tam_pupila)
            quieto = hay_pupila                      # con pupila, el blanco del ojo no se mueve
            q = (G.ojo(base, v, o.nariz) + (0 if quieto else corre)) * tam
            dibujo.poner(nombre, pared.pegar(q, o.c, o.ejes), o.material if nombre == 'neutral' else None)
            for i, (que, p) in enumerate(o.capas):
                g = G.rejilla(p.arriba, p.abajo) * [p.a, p.b] / tam
                en = p.en / tam
                g = G.brillo(g + en, en, v, o.nariz) if que == 'highlights' else G.dentro(g + en, en, G.con('eyes', v)['pupil'])
                q = (G.ojo(g, v, o.nariz) + corre) * tam
                dibujo.poner(nombre, pared.pegar(q, o.c, o.ejes, 1 + i), p.material if nombre == 'neutral' else None)

    abajo = _Dibujo()
    cejas = spec.get('brows')
    if cejas:
        cejas = {} if cejas is True else cejas
        # si ya tiene cejas, su sitio y su grosor; si no, encima de cada ojo
        suyas = [_Pieza(v, a, pared, m) for v, a, m in _piezas(_lista(cejas, 'objects'), dg, pared, avisos)]
        for c in suyas:
            c.centrar(pared)
        mat = bpy.data.materials.get(cejas.get('material') or '')
        if cejas.get('material') and mat is None:
            raise ValueError('brows: no existe el material «%s»' % cejas['material'])
        for o in ojos:
            mia = min(suyas, key=lambda c: np.linalg.norm(c.c - o.c)) if suyas else None
            c, ejes = (mia.c, mia.ejes) if mia else pared.plano(o.c + o.ejes[1] * o.b * 1.75)
            ancho, grueso = mia.a if mia else o.a * 1.2, cejas.get('thickness') or (mia.b / o.b if mia else 0.17)
            for nombre, e in vistas.items():
                if nombre != 'blink':
                    q = G.ceja(e.get('brows'), o.lado, o.nariz, grueso) * [ancho, o.b]
                    abajo.poner(nombre, pared.pegar(q, c, ejes), (mat or (mia or o).material) if nombre == 'neutral' else None)
    if spec.get('mouth'):
        vs, as_, n = [], [], 0
        partes = _piezas(_lista(spec, 'mouth'), dg, pared, avisos)
        for v, a, _ in partes:
            vs.append(v)
            as_.append(a + n)
            n += len(v)
        if not partes:
            raise ValueError('mouth: ese objeto no tiene forma')
        m = _Pieza(np.concatenate(vs), np.concatenate(as_), pared, partes[0][2])
        m.centrar(pared)
        neutra = m.arriba * m.b / m.a, m.abajo * m.b / m.a
        grueso = float(np.median(neutra[0] - neutra[1])) / 2
        lengua = bpy.data.materials.get('Lengua') or ops.build_material({'name': 'Lengua', 'color': '#c4575f', 'roughness': 0.5}, None)[0]
        for nombre, e in vistas.items():
            if nombre != 'blink':
                p, q = G.boca(e.get('mouth'), neutra, grueso)
                abajo.poner(nombre, pared.pegar(p * m.a, m.c, m.ejes), m.material if nombre == 'neutral' else None)
                abajo.poner(nombre, pared.pegar(q * m.a, m.c, m.ejes, 1), lengua if nombre == 'neutral' else None)
    return dibujo, abajo if abajo.materiales else None, (ojos, frente, izquierda)


def _molde(nombres):
    """De qué piezas salió la cara, para notar después si alguna cambió."""
    out = {}
    for n in nombres:
        o = bpy.data.objects.get(n)
        out[n] = [o.get('bs_geom', ''), [round(x, 4) for f in o.matrix_basis for x in f]] if o else None
    return out


def despues_de_build(avisos):
    """Avisa si `build` cambió la cabeza o una pieza de la cara: la que se ve se hizo con las de antes."""
    for o in bpy.data.objects:
        antes = json.loads(o.get('bs_cara_de', '{}'))
        ahora = _molde(antes)
        cambio = [n for n in antes if json.loads(json.dumps(ahora[n])) != antes[n]]
        if cambio:
            avisos.append('cambió %s: repite `face` para que la cara «%s» lo tenga en cuenta' % (', '.join('«%s»' % n for n in cambio), o[MARCA]))


def _claves(o, curvas, cuadros):
    """Las claves de cada shape key: solo donde la curva cambia de rumbo."""
    ks = o.data.shape_keys
    for nombre, vs in curvas.items():
        kb = ks.key_blocks.get(nombre)
        if kb is None or np.abs(vs).max() < 1e-6:
            continue
        for i, f in enumerate(cuadros):
            if 0 < i < len(cuadros) - 1 and abs(vs[i - 1] + vs[i + 1] - 2 * vs[i]) < 1e-7:
                continue
            kb.value = float(vs[i])
            kb.keyframe_insert('value', frame=int(f))
    bag = ops._fcurve_bag(ks)
    if bag is not None:
        ks.animation_data.action.name = o.name
        for fc in bag.fcurves:
            for k in fc.keyframe_points:
                k.interpolation = 'LINEAR'


def _miradas(spec, cabeza, reposo, ojos, frente, izquierda, cuadros):
    """(x, y) de la mirada en cada fotograma. Lo que sigue a un objeto se mide con la cabeza donde está en ese momento."""
    entradas = sorted(spec.get('look') or [], key=lambda e: e['frame'])
    out = np.zeros((len(cuadros), 2))
    if not entradas:
        return out
    s, centro = ops._scene(), np.mean([o.c for o in ojos], 0)
    antes, de_antes = (s.frame_current, s.frame_subframe), s.camera
    if any(e.get('at') == 'camera' for e in entradas) and s.camera is None:
        raise ValueError('look: la escena no tiene cámara')

    def hacia(e, inv):
        at = e.get('at')
        if at is None:
            return np.zeros(2)
        p = Vector(at) if isinstance(at, list) else (s.camera if at == 'camera' else bpy.data.objects[at]).matrix_world.translation
        return np.array(G.mirada(frente, np.array([0.0, 0.0, 1.0]), izquierda, np.array(inv @ p) - centro))
    try:
        for i, f in enumerate(cuadros):
            ya = [e for e in entradas if e['frame'] <= f]
            if not ya or all(e.get('at') is None for e in ya[-2:]):
                continue
            s.frame_set(int(f))
            camara.del_fotograma(s, int(f))          # con cortes, mira a la del plano
            inv = reposo @ cabeza.matrix_world.inverted()    # del mundo a la cara en reposo
            v = np.zeros(2)
            # cada una sale de donde miraba la anterior, que sigue apuntando a lo suyo mientras tanto
            for e in ya[-3:]:
                n = float(e.get('blend', 3))
                v = v + (hacia(e, inv) - v) * (float(G.suave((f - e['frame']) / n)) if n else 1.0)
            out[i] = v
    finally:
        s.frame_set(antes[0], subframe=antes[1])
        s.camera = de_antes
    return out


def _hacer(spec, avisos):
    s, nombre = ops._scene(), spec.get('name') or 'Cara' + spec['head']
    cabeza = bpy.data.objects[spec['head']]
    cejas = spec.get('brows')
    suyas = [n for k in ('eyes', 'pupils', 'highlights', 'mouth') for n in _lista(spec, k)] \
        + (_lista(cejas, 'objects') if isinstance(cejas, dict) else [])
    for o in [o for o in bpy.data.objects if o.get(MARCA) == nombre]:
        ks, me = o.data.shape_keys, o.data
        if ks and ks.animation_data and ks.animation_data.action:
            bpy.data.actions.remove(ks.animation_data.action)
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me)
    with rig.en_reposo():
        for n in suyas:                              # ocultas no tienen forma que medir
            o = bpy.data.objects[n]
            o.hide_viewport = False
            o.hide_set(False)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        reposo = cabeza.matrix_world.copy()
        arriba, abajo, (ojos, frente, izquierda) = _dibujar(spec, dg, _Pared(cabeza, dg), avisos)
        objetos = [arriba.objeto(nombre + 'Ojos', cabeza)] + ([abajo.objeto(nombre + 'Boca', cabeza)] if abajo else [])
        for o in objetos:
            o[MARCA] = nombre
        for n in suyas:
            o = bpy.data.objects[n]
            o.hide_render = o.hide_viewport = True
        objetos[0]['bs_cara_de'] = json.dumps(_molde([spec['head']] + suyas))
    bpy.context.view_layer.update()

    fps = s.render.fps / s.render.fps_base
    cuadros = np.arange(s.frame_start, s.frame_end + 1)
    todas = [e for e in G.catalogo(spec) if e != 'neutral']
    pesos = G.pesos(spec.get('play') or [], todas, cuadros)
    b, cat = spec.get('blink', bool(spec.get('play') or spec.get('look'))), G.catalogo(spec)
    ojos_de = lambda e: G.con('eyes', cat[e].get('eyes'))
    golpes = []
    if b:
        b = {} if b is True else b
        abiertos = sum(pesos[e] * (ojos_de(e)['height'] > 1.15) for e in todas)
        cerrados = sum(pesos[e] * (ojos_de(e)['close'] > 0.5) for e in todas)
        # quien se asusta no parpadea, y con los ojos ya cerrados no hay qué cerrar
        evita = [(int(f), int(f)) for f, x in zip(cuadros, np.maximum(abiertos, cerrados)) if x > 0.3]
        golpes = b['at'] if b.get('at') is not None else G.parpadeos(
            int(cuadros[0]), int(cuadros[-1]), fps, b.get('every', 3.2), b.get('seed', 1), evita)
    cierra = G.cierre(golpes, cuadros, fps)
    mira = _miradas(spec, cabeza, reposo, ojos, frente, izquierda, cuadros)
    abre = 1 - cierra
    curvas = {e: p * abre for e, p in pesos.items()}
    curvas['blink'] = cierra
    for m, (x, y) in G.MIRADAS.items():
        curvas['look_' + m] = np.clip(mira[:, 0] * x + mira[:, 1] * y, 0, 1) * abre
    if len(cuadros) == 1:                            # una imagen fija: la cara queda puesta, sin claves
        for o in objetos:
            for k, v in (curvas if o is objetos[0] else pesos).items():
                if k in o.data.shape_keys.key_blocks:
                    o.data.shape_keys.key_blocks[k].value = float(v[0])
    else:
        _claves(objetos[0], curvas, cuadros)
        if len(objetos) > 1:
            _claves(objetos[1], pesos, cuadros)
    s.frame_set(s.frame_current)
    res = {'face': nombre, 'objects': [o.name for o in objetos], 'eyes': len(ojos), 'hidden': suyas, 'expressions': sorted(cat),
           'frames': [int(cuadros[0]), int(cuadros[-1])], 'blinks': [round(float(g), 2) for g in golpes]}
    if spec.get('look'):
        res['look'] = [{'frame': e['frame'], 'at': e.get('at'), 'eyes': [round(float(x), 2) for x in
                        mira[min(len(cuadros) - 1, max(0, int(e['frame'] + e.get('blend', 3)) - int(cuadros[0])))]]} for e in spec['look']]
    if avisos:
        res['warnings'] = avisos
    ops._deshacer('face')
    return res


def op_face(spec):
    """Expresiones, parpadeo y mirada. El spec: skills/blender-model/references/caras.md."""
    errores, avisos = G.revisar(spec, [o.name for o in bpy.data.objects])
    validar.exigir(errores)
    fuera = [e['frame'] for k in ('play', 'look') for e in spec.get(k) or []
             if not ops._scene().frame_start <= e['frame'] <= ops._scene().frame_end]
    if fuera:
        avisos.append('hay cambios fuera de los fotogramas de la escena (%d a %d): %s'
                      % (ops._scene().frame_start, ops._scene().frame_end, ', '.join('%g' % f for f in fuera)))
    return ops._o_nada('face', _hacer, spec, avisos)

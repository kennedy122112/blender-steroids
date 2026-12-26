"""Piezas que se atraviesan al animar. No basta con ver si dos mallas se cruzan: en un personaje de piezas casi
todas se cruzan a propósito (el brazo sale de dentro del torso). Se siguen puntos fijos de la superficie de
cada pieza: hay choque si uno que en reposo está claramente fuera de la otra acaba claramente dentro.

La parte de cuentas (muestrear, cerrada, tramos) no necesita Blender: tests/test_choques.py."""
import itertools

import numpy as np

PUNTOS = 300                     # por pieza, repartidos por área
MARGEN = 0.02                    # lo que tiene que estar fuera en reposo, en fracción del alto de la figura
HONDO = 0.006                    # lo que se tiene que meter para que cuente
TOCA = 0.002                     # a menos de esto, en reposo ya se tocan: van unidas
_RAYOS = ((0.5377, 0.2713, 0.7983), (-0.6131, 0.7411, -0.2734), (0.1973, -0.8219, 0.5342))


# ----------------------------------------------------------------------------------- cuentas

def muestrear(v, t, n=PUNTOS):
    """Puntos fijos de la superficie, repartidos por área: (triángulo de cada uno, sus pesos). Los mismos
    índices sirven con la malla deformada."""
    a, b, c = (v[t[:, i]] for i in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    if area.sum() <= 0:
        return np.zeros(0, int), np.zeros((0, 3))
    rnd = np.random.default_rng(0)
    # a intervalos iguales sobre el área acumulada: ninguna zona grande se queda sin puntos
    i = np.searchsorted(np.cumsum(area) / area.sum(), (np.arange(n) + 0.5) / n).clip(0, len(t) - 1)
    r = rnd.random((n, 2))
    r[r.sum(axis=1) > 1] = 1 - r[r.sum(axis=1) > 1]
    return i, np.column_stack([1 - r.sum(axis=1), r])


def en_malla(v, t, muestra):
    i, w = muestra
    return np.einsum('ij,ijk->ik', w, v[t[i]])


def cerrada(v, t):
    """¿Tiene interior? Cada arista, de dos caras (se admite algún descuido). Los vértices repetidos en el mismo
    sitio cuentan como uno: muchas piezas llevan las tapas sin soldar."""
    if len(t) < 4:
        return False
    paso = max(float(np.ptp(v, axis=0).max()) * 1e-5, 1e-9)
    junto = np.unique(np.round(v / paso).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)[t]
    junto = junto[(junto[:, 0] != junto[:, 1]) & (junto[:, 1] != junto[:, 2]) & (junto[:, 0] != junto[:, 2])]
    if len(junto) < 4:
        return False
    aristas = np.sort(np.vstack([junto[:, [0, 1]], junto[:, [1, 2]], junto[:, [2, 0]]]), axis=1)
    veces = np.unique(aristas, axis=0, return_counts=True)[1]
    return float((veces % 2 == 1).mean()) < 0.01


def tramos(fotogramas, paso=1):
    """[3, 4, 5, 9] -> [[3, 5], [9, 9]]; seguidos son los que distan `paso` o menos."""
    out = []
    for f in sorted(fotogramas):
        if out and f - out[-1][1] <= paso:
            out[-1][1] = f
        else:
            out.append([f, f])
    return out


# ----------------------------------------------------------------------------------- en Blender

def _malla(o, dg):
    """(vértices en el mundo, triángulos) de la malla evaluada."""
    e = o.evaluated_get(dg)
    me = e.to_mesh()
    v = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get('co', v)
    me.calc_loop_triangles()
    t = np.empty(len(me.loop_triangles) * 3, int)
    me.loop_triangles.foreach_get('vertices', t)
    e.to_mesh_clear()
    m = np.array(e.matrix_world)
    return v.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3], t.reshape(-1, 3)


def _arbol(v, t):
    from mathutils.bvhtree import BVHTree
    return BVHTree.FromPolygons(v.tolist(), t.tolist())


def _vueltas(arbol, p, d):
    """Cuántas veces la superficie rodea al punto (0 = fuera), con un rayo. Sirve aunque la malla tenga las
    normales al revés o esté hecha de varios volúmenes encimados."""
    p, n = p.copy(), 0
    for _ in range(200):
        q, nor, _, _ = arbol.ray_cast(p, d)
        if q is None:
            return n
        n += 1 if nor.dot(d) > 0 else -1
        p = q + d * 1e-5
    return 0


def _dentro(arbol, p):
    """Dos rayos que coincidan: uno solo que pase justo por una arista cuenta de más o de menos."""
    from mathutils import Vector
    p, si, no = Vector(p), 0, 0
    for r in _RAYOS:
        if _vueltas(arbol, p, Vector(r).normalized()):
            si += 1
        else:
            no += 1
        if 2 in (si, no):
            break
    return si > no


class _Pieza:
    def __init__(self, o, dg):
        self.o, self.nombre = o, o.name
        # lo que cuelga de otra malla (los ojos, de la cabeza) habla en nombre de ella
        p = o.parent
        while p is not None:
            if p.type == 'MESH' and not p.hide_render:
                self.nombre = p.name
            p = p.parent
        self.blanda = any(m.type in ('ARMATURE', 'CLOTH', 'SOFT_BODY', 'HOOK', 'LATTICE', 'CURVE') and m.show_viewport
                          for m in o.modifiers) or bool(o.data.shape_keys)
        self.v0, self.t = _malla(o, dg)
        self.muestra = muestrear(self.v0, self.t)
        self.p0 = en_malla(self.v0, self.t, self.muestra)
        self.arbol0 = _arbol(self.v0, self.t)
        self.volumen = cerrada(self.v0, self.t)
        self.m0 = np.linalg.inv(np.array(o.evaluated_get(dg).matrix_world))
        self.fuera = {}                              # {otra pieza: (puntos fuera en reposo, si ya se tocan)}

    def mover(self, dg):
        """La lleva al fotograma actual. Una rígida guarda solo su movimiento: el árbol del reposo le sirve."""
        self.d, self.arbol = np.eye(4), self.arbol0
        if self.blanda:
            v, t = _malla(self.o, dg)
            self.vale = len(t) == len(self.t) and len(v) == len(self.v0)
            if self.vale:
                self.p, self.arbol = en_malla(v, t, self.muestra), None
                self.v = v
        else:
            self.vale = True
            self.d = np.array(self.o.evaluated_get(dg).matrix_world) @ self.m0
            self.p = self.p0 @ self.d[:3, :3].T + self.d[:3, 3]
            self.v = self.v0
        self.inv = np.linalg.inv(self.d)
        self.lo, self.hi = self.v.min(0), self.v.max(0)
        # la caja en el mundo (por las esquinas: puede sobrar, nunca faltar)
        c = np.array(list(itertools.product(*zip(self.lo, self.hi)))) @ self.d[:3, :3].T + self.d[:3, 3]
        self.caja = np.concatenate([c.min(0), c.max(0)])

    def hacia_dentro(self, p):
        return p @ self.inv[:3, :3].T + self.inv[:3, 3]

    def el_arbol(self):
        if self.arbol is None:
            self.arbol = _arbol(self.v, self.t)
        return self.arbol

    def en_reposo_fuera_de(self, b, margen, toca):
        """Los puntos de esta pieza que en reposo están fuera de `b` y a más de `margen`, y si las dos se tocan."""
        if b not in self.fuera:
            d = np.array([b.arbol0.find_nearest(p)[3] for p in self.p0.tolist()])
            lejos = d > margen
            caja = ((self.p0 >= b.v0.min(0)) & (self.p0 <= b.v0.max(0))).all(axis=1)
            for i in np.flatnonzero(lejos & caja):
                lejos[i] = not _dentro(b.arbol0, self.p0[i].tolist())
            self.fuera[b] = lejos, bool(d.min() <= toca or self.arbol0.overlap(b.arbol0))
        return self.fuera[b]


def _se_mete(a, b, margen, hondo, toca):
    """Lo más hondo que un punto de `a`, fuera en reposo, está dentro de `b` ahora (0 = ninguno)."""
    p = b.hacia_dentro(a.p)
    cerca = np.flatnonzero(((p > b.lo + hondo) & (p < b.hi - hondo)).all(axis=1))
    if not len(cerca):
        return 0.0
    fuera, _ = a.en_reposo_fuera_de(b, margen, toca)
    peor = 0.0
    for i in cerca[fuera[cerca]]:
        d = b.el_arbol().find_nearest(p[i].tolist())[3]
        if d is not None and d > max(hondo, peor) and _dentro(b.el_arbol(), p[i].tolist()):
            peor = d
    return peor


class Revision:
    """Las piezas como están ahora (en reposo); después, `medir` en los fotogramas que se quieran."""

    def __init__(self, objetos, alto=1.0):
        import bpy
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        self.piezas = [_Pieza(o, dg) for o in objetos if o.type == 'MESH' and len(o.data.polygons)]
        self.piezas = [p for p in self.piezas if len(p.t) and len(p.muestra[0])]
        self.escala(alto)

    def escala(self, alto):
        self.medidas = [alto * k for k in (MARGEN, HONDO, TOCA)]

    def lo_que_se_mueve(self, fotogramas):
        """El tamaño de lo que se mueve (0 = nada): el piso o un fondo grande no cuentan para saber qué es mucho."""
        import bpy
        mueven = set()
        for f in fotogramas:
            bpy.context.scene.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            for p in self.piezas:
                if p not in mueven:
                    p.mover(dg)
                    if np.abs(p.v - p.v0).max() > 1e-6 if p.blanda and p.vale else np.abs(p.d - np.eye(4)).max() > 1e-6:
                        mueven.add(p)
        return float(np.ptp(np.vstack([[p.v0.min(0), p.v0.max(0)] for p in mueven]), axis=0).max()) if mueven else 0.0

    def medir(self, fotogramas, juntos=()):
        """[{object, into, frames, worst, depth, joined}], lo más hondo primero. `joined`: en reposo ya se tocan (el
        brazo y el torso), así que puede ser parte de cómo está armada la figura. `juntos`: los pares {a, b} que no cuentan
        (la mano y lo que lleva)."""
        import bpy
        s = bpy.context.scene
        margen, hondo, toca = self.medidas
        vistos = {}
        fotogramas = list(fotogramas)
        for f in fotogramas:
            s.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            for p in self.piezas:
                p.mover(dg)
            # solo los pares con las cajas encimadas: con un escenario, casi ninguno
            cajas = np.array([p.caja for p in self.piezas]).reshape(-1, 6)
            cerca = ((cajas[:, None, :3] <= cajas[None, :, 3:]) & (cajas[None, :, :3] <= cajas[:, None, 3:])).all(axis=2)
            for i, a in enumerate(self.piezas):
                for b in (self.piezas[j] for j in np.flatnonzero(cerca[i])):
                    if a is b or not b.volumen or not (a.vale and b.vale) or a.nombre == b.nombre \
                            or frozenset((a.nombre, b.nombre)) in juntos:
                        continue
                    if not a.blanda and not b.blanda and np.abs(a.d - b.d).max() < 1e-6:
                        continue                     # se mueven juntas
                    h = _se_mete(a, b, margen, hondo, toca)
                    if h:
                        vistos.setdefault((a.nombre, b.nombre), {}).setdefault(f, [0, False])
                        x = vistos[a.nombre, b.nombre][f]
                        x[0], x[1] = max(x[0], h), x[1] or a.en_reposo_fuera_de(b, margen, toca)[1]
        out = {}
        for (a, b), por in vistos.items():
            # del mismo par en los dos sentidos queda el más hondo, con los fotogramas de ambos
            k = tuple(sorted((a, b)))
            peor = max(por, key=lambda f: por[f][0])
            r = {'object': a, 'into': b, '_f': set(por), 'worst': peor, 'depth': round(por[peor][0], 4),
                 'joined': any(x[1] for x in por.values())}
            v = out.get(k)
            if v:
                mejor, otro = (r, v) if r['depth'] > v['depth'] else (v, r)
                r = dict(mejor, _f=mejor['_f'] | otro['_f'], joined=mejor['joined'] or otro['joined'])
            out[k] = r
        paso = max([b - a for a, b in zip(fotogramas, fotogramas[1:])], default=1)
        res = [{'object': r['object'], 'into': r['into'], 'frames': tramos(r['_f'], paso), 'worst': r['worst'],
                'depth': r['depth'], 'joined': r['joined']} for r in out.values()]
        return sorted(res, key=lambda r: (r['joined'], -r['depth']))


def texto(r):
    donde = ', '.join(str(a) if a == b else '%d-%d' % (a, b) for a, b in r['frames'][:4])
    return '«%s» se mete %.3f m en «%s» (fotogramas %s; lo peor, en el %d)' % (r['object'], r['depth'], r['into'], donde, r['worst'])

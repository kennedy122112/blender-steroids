"""`shots`: pone una cámara por plano y los cortes entre ellas (planos.py dice dónde), y el montaje: los fotogramas y el sonido en
un MP4, hecho con el propio Blender. Los cortes son marcas de la línea de tiempo con su cámara, como los haría cualquiera."""
import json
import math
import os

import bpy
from mathutils import Matrix, Vector

from . import camara, choques, ops, planos as P, validar

np = P.np
NOMBRE = 'Plano %d'
_MUESTRAS = 160                                      # puntos por malla: con los más salidos alcanza para encuadrar


# ----------------------------------------------------------------------------------- lo que se ve

def _salidos(v, n=_MUESTRAS):
    """Los índices de unos pocos puntos que dicen por dónde pasa el borde de la malla, y otros repartidos."""
    if len(v) <= n:
        return np.arange(len(v))
    a = np.random.default_rng(0).normal(size=(60, 3))
    return np.unique(np.concatenate([np.argmax(v @ a.T, axis=0), np.linspace(0, len(v) - 1, n - 60).astype(int)]))


class _Pieza:
    """Unos puntos fijos de una malla, donde estén en cada fotograma."""

    def __init__(self, o, dg, vale=None):
        self.o = o
        v, _ = choques._malla(o, dg)
        i = np.arange(len(v)) if vale is None else np.flatnonzero(vale(v))
        self.i = i[_salidos(v[i])] if len(i) else i
        self.n = len(v)
        self.blanda = any(m.type in ('ARMATURE', 'CLOTH', 'SOFT_BODY', 'HOOK', 'LATTICE', 'CURVE') for m in o.modifiers) or bool(
            getattr(o.data, 'shape_keys', None))
        m = np.linalg.inv(np.array(o.evaluated_get(dg).matrix_world)) if abs(o.evaluated_get(dg).matrix_world.determinant()) > 1e-15 else np.eye(4)
        self.local = v[self.i] @ m[:3, :3].T + m[:3, 3]

    def puntos(self, dg):
        if self.blanda:
            v, _ = choques._malla(self.o, dg)
            return v[self.i] if len(v) == self.n else v
        m = np.array(self.o.evaluated_get(dg).matrix_world)
        return self.local @ m[:3, :3].T + m[:3, 3]


def _mallas(o):
    return [x for x in [o] + list(o.children_recursive) if x.type == 'MESH' and not x.hide_render and len(x.data.polygons)]


def _es_rig(o):
    return o.type == 'ARMATURE' and 'bs_rig' in o


def _de_la_cabeza(arm):
    """Las mallas que lleva la cabeza de un personaje."""
    return [x for h in arm.children if h.parent_type == 'BONE' and h.parent_bone == 'head' for x in _mallas(h)]


class _Sujeto:
    """Lo que un plano quiere mostrar: entero, o la parte de un personaje que pide el tamaño (`medium`, de la cadera para
    arriba; `close`, la cabeza)."""

    def __init__(self, nombres, tamano, dg):
        self.nombres, self.piezas, self.suyos, self.rig, self.entero = nombres, [], set(), None, True
        for n in nombres:
            o = bpy.data.objects[n]
            if _es_rig(o):
                self.rig = self.rig or o
                ms, vale = _mallas(o), None
                if tamano == 'close' and _de_la_cabeza(o):
                    ms, self.entero = _de_la_cabeza(o), len(nombres) > 1
                elif tamano == 'medium':
                    cadera = (o.matrix_world @ o.data.bones['hips'].head_local).z
                    vale, self.entero = (lambda v, z=cadera: v[:, 2] >= z), len(nombres) > 1
                self.suyos |= {x.name for x in _mallas(o)}
            else:
                ms, vale = _mallas(o), None
                self.suyos |= {x.name for x in ms}
            if not ms:
                raise ValueError('of «%s»: no tiene ninguna malla que se vea' % n)
            self.piezas += [p for p in (_Pieza(x, dg, vale) for x in ms) if len(p.i)]

    def puntos(self, dg):
        return np.vstack([p.puntos(dg) for p in self.piezas])

    def hacia(self):
        """Hacia dónde mira el personaje en el fotograma actual, o None."""
        if self.rig is None:
            return None
        arm = self.rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
        pb = arm.pose.bones['root']
        return np.array((arm.matrix_world @ pb.matrix @ pb.bone.matrix_local.inverted()).to_3x3() @ Vector((0, -1, 0)))


def _tapado(s, dg, camara_, puntos, suyos):
    """(parte de los puntos que se ve desde ahí, lo que más tapa)."""
    origen, ven, tapan = Vector(camara_), 0, {}
    for p in puntos:
        v = Vector(p) - origen
        lejos, d, desde, falta = v.length, v.normalized(), origen, v.length
        for _ in range(12):
            toca, en, _, _, o, _ = s.ray_cast(dg, desde, d, distance=max(falta - 0.004 * lejos, 0.0))
            if not toca or o.name in suyos:
                ven += 1
                break
            if not (o.hide_render or o.display_type in ('WIRE', 'BOUNDS')):
                tapan[o.name] = tapan.get(o.name, 0) + 1
                break
            desde = en + d * 1e-4                    # algo que no sale en la imagen no tapa
            falta = lejos - (desde - origen).length
    return ven / max(len(puntos), 1), max(tapan, key=tapan.get) if tapan else None


def _vacio(s, dg, en, m, lente, aspecto, n=(9, 5)):
    """La parte de la imagen en la que no hay nada: el cielo, o lo que asoma detrás del borde de un decorado."""
    tx, ty = P.abertura(lente, aspecto)
    nada = 0
    for u in np.linspace(-0.96, 0.96, n[0]):
        for v in np.linspace(-0.96, 0.96, n[1]):
            nada += not s.ray_cast(dg, Vector(en), Vector((m @ np.array([u * tx, v * ty, -1.0])).tolist()).normalized())[0]
    return nada / (n[0] * n[1])


class _Referencia:
    """La cámara que ya tenía la escena: para dónde se armó el decorado, y cuánto vacío se ve desde ella."""

    def __init__(self, s, cam):
        r = s.render
        dg = bpy.context.evaluated_depsgraph_get()
        m = np.array(cam.evaluated_get(dg).matrix_world.normalized())
        self.ojo, atras = m[:3, 3], m[:3, 2]
        self.azimut = math.degrees(math.atan2(atras[0], -atras[1]))
        self.elevacion = math.degrees(math.asin(max(-1.0, min(1.0, atras[2]))))
        self.vacio = _vacio(s, dg, self.ojo, m[:3, :3], cam.data.lens * P.SENSOR / cam.data.sensor_width, r.resolution_x / r.resolution_y) \
            if cam.data.type == 'PERSP' else 1.0


# ----------------------------------------------------------------------------------- elegir y poner

class _Plano:
    """Un plano ya medido: de qué fotograma a cuál, y los puntos de lo que se ve en unos cuantos de ellos."""

    def __init__(self, s, p, f0, f1):
        from . import rig
        self.p, self.f0, self.f1 = p, f0, f1
        self.tamano, self.mueve = p.get('size', 'full'), p.get('move', 'still')
        paso = max(1, (f1 - f0) // 24) if self.mueve == 'still' else 2
        self.fs = sorted({*range(f0, f1 + 1, paso), f1})
        with rig.en_reposo():                        # las partes de un personaje se reconocen en reposo
            self.quien = _Sujeto(P.sujetos(p), self.tamano, bpy.context.evaluated_depsgraph_get())
        self.regiones, self.miran = [], []
        for f in self.fs:
            s.frame_set(f)
            self.regiones.append(self.quien.puntos(bpy.context.evaluated_depsgraph_get()))
            self.miran.append(self.quien.hacia())
        self.centros = np.array([(q.min(0) + q.max(0)) / 2 for q in self.regiones])
        self.linea = self._linea()

    def _linea(self):
        """Hacia dónde mira en cada fotograma medido; de una cosa, hacia dónde se mueve; None si está quieta."""
        if self.quien.rig is not None:
            return self.miran
        va = (self.centros[-1] - self.centros[0]) * [1, 1, 0]
        return [va / np.linalg.norm(va)] * len(self.fs) if np.linalg.norm(va) > 0.05 * np.ptp(self.regiones[0], axis=0).max() else None

    def camara(self, s, azimut, elevacion, lente):
        """La cámara del plano desde ahí: (lugares, ejes)."""
        r = s.render
        aspecto = r.resolution_x * r.pixel_aspect_x / (r.resolution_y * r.pixel_aspect_y)
        d = P.direccion(azimut, elevacion)
        i = len(self.fs) // 2
        lateral = float(self.linea[i] @ P.ejes(d)[:, 0]) if self.linea is not None else 0.0
        margen = P.aire(self.tamano, lateral, float(self.p.get('lead', 0.07)), self.quien.entero)
        self.aspecto = aspecto
        return P.camino(self.regiones, self.fs, self.f0, self.f1, d, lente, aspecto, margen, r.fps / r.fps_base, self.mueve,
                        float(self.p.get('push', 0.0)))

    def se_ve(self, s, en):
        """(cuánto se ve de lo que hay que ver, en el peor de tres momentos; qué lo tapa)."""
        peor = 1.0, None
        for i in sorted({0, len(self.fs) // 2, len(self.fs) - 1}):
            s.frame_set(self.fs[i])
            q = self.regiones[i]
            v = _tapado(s, bpy.context.evaluated_depsgraph_get(), en[self.fs[i] - self.f0], q[np.linspace(0, len(q) - 1, 40).astype(int)],
                        self.quien.suyos)
            if v[0] < peor[0]:
                peor = v
        return peor

    def asoma(self, s, en, m, lente, referencia):
        """Cuánto más vacío que desde la cámara de la escena se ve, en el peor de los dos extremos del plano."""
        if referencia is None:
            return 0.0
        dg = bpy.context.evaluated_depsgraph_get()
        return max(0.0, max(_vacio(s, dg, en[i], m[i], lente, self.aspecto) for i in {0, len(en) - 1}) - referencia.vacio - 0.03)


def _elegir(s, pl, antes, referencia):
    """Desde dónde se ve mejor: la cámara pedida o, si no se dijo de qué lado, del mismo que la anterior y sin nada en medio."""
    p = pl.p
    i = len(pl.fs) // 2
    mira = pl.linea[i] if pl.quien.rig is not None else np.array([0.0, -1.0, 0.0])
    base = math.degrees(math.atan2(mira[0], -mira[1]))
    pide, alto = p.get('angle'), p.get('height', 'eye')
    if pide is None:                                 # un plano general, o el de una cosa, desde donde se armó la escena
        pide = 'three-quarter' if pl.quien.rig is not None and pl.tamano != 'wide' else 'scene' if referencia else 25.0
    if pide == 'scene' and referencia is None:
        raise ValueError('angle "scene" es desde la cámara de la escena, y no hay ninguna: agrega una con build, o da los grados')
    exacto = not isinstance(pide, str)
    e = P.ALTURAS[alto] if isinstance(alto, str) else float(alto)
    if pide == 'scene':
        base, a, e = referencia.azimut, 0.0, referencia.elevacion if p.get('height') is None else e
    else:
        a = pide if exacto else P.ANGULOS[pide]
    if exacto:
        giros = [a]
    elif a in (0.0, 180.0):
        giros = [a, a + 12, a - 12, a + 24, a - 24]
    else:
        giros = [k * (a + c) for c in (0, -12, 12, -24, 24) for k in (1, -1)]
    lente = float(p.get('lens') or P.TAMANOS[pl.tamano][3])
    lentes = [lente] if p.get('lens') else [lente, lente * 0.72, lente * 0.5]
    alturas = [e] if exacto and p.get('height') is not None and not isinstance(alto, str) else [e, e + 10, e + 22]
    mejor = None
    for l in lentes:                                 # en un cuarto chico, una lente más abierta en vez de atravesar la pared
        for n, (el, g) in enumerate((el, g) for el in alturas for g in giros):
            en, m = pl.camara(s, base + g, el, l)
            otro_lado = False
            if pl.linea is not None and not exacto and a not in (0.0, 180.0):
                lado = P.lado(en[0], pl.centros[0], pl.linea[0])
                viejo = antes['lado'](pl) if antes else P.lado(referencia.ojo, pl.centros[0], pl.linea[0]) if referencia else 0.0
                otro_lado = lado * viejo < 0
            ve, tapa = pl.se_ve(s, en)
            asoma = pl.asoma(s, en, m, l, referencia)
            nota = min(ve, 0.93) - 0.25 * otro_lado - 1.5 * min(asoma, 0.4) - 0.004 * n - 0.05 * lentes.index(l)
            if mejor is None or nota > mejor[0] + 1e-9:
                mejor = nota, en, m, l, ve, tapa, base + g, el, asoma
            if ve >= 0.93 and not otro_lado and not asoma:
                return mejor
        if mejor[4] >= 0.93 and mejor[8] < 0.05:
            break
    return mejor


def _borrar(s):
    """Quita los planos de una vez anterior y vuelve a la cámara que había."""
    for m in [m for m in s.timeline_markers if m.name.startswith('Plano ') and (m.camera is None or 'bs_plano' in m.camera or 'bs_planos' in s)]:
        s.timeline_markers.remove(m)
    for o in [o for o in bpy.data.objects if 'bs_plano' in o]:
        camara.quitar(o)
        datos = o.data
        # desde 4.4 la cámara y su lente comparten una sola acción; antes, una cada una
        acciones = {x.animation_data.action.name for x in (o, datos) if x.animation_data and x.animation_data.action}
        bpy.data.objects.remove(o, do_unlink=True)
        bpy.data.cameras.remove(datos)
        for a in acciones:
            if not bpy.data.actions[a].users:
                bpy.data.actions.remove(bpy.data.actions[a])
    vieja = bpy.data.objects.get(s.get('bs_camara', ''))
    if vieja is not None:
        s.camera = vieja
    for k in ('bs_camara', 'bs_planos'):
        if k in s:
            del s[k]


def _claves(cosa, ruta, fotogramas, valores):
    """Una clave por fotograma, derechas entre una y otra."""
    v = np.asarray(valores, float).reshape(len(fotogramas), -1)
    varios = v.shape[1] > 1
    for c in range(v.shape[1]):
        cosa.keyframe_insert(ruta, frame=int(fotogramas[0]), **({'index': c} if varios else {}))
        fc = next(x for x in ops._fcurve_bag(cosa).fcurves if x.data_path == ruta and (not varios or x.array_index == c))
        fc.keyframe_points.clear()
        fc.keyframe_points.add(len(fotogramas))
        fc.keyframe_points.foreach_set('co', np.column_stack([fotogramas, v[:, c]]).ravel())
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
        fc.update()


def _poner(s, n, pl, en, m, lente, coleccion):
    cam = bpy.data.objects.new(NOMBRE % n, bpy.data.cameras.new(NOMBRE % n))
    ops._move_to(cam, coleccion)
    cam['bs_plano'] = n
    d = cam.data
    d.lens, d.sensor_width, d.sensor_fit, d.clip_start = lente, P.SENSOR, 'AUTO', 0.01
    fs = np.arange(pl.f0, pl.f1 + 1)
    giros, antes = [], None
    for x in m:
        antes = Matrix(x.tolist()).to_euler('XYZ', antes) if antes else Matrix(x.tolist()).to_euler('XYZ')
        giros.append(list(antes))
    cam.location, cam.rotation_euler = en[0], giros[0]
    if np.abs(en - en[0]).max() > 1e-6:
        _claves(cam, 'location', fs, en)
    if np.abs(np.array(giros) - giros[0]).max() > 1e-6:
        _claves(cam, 'rotation_euler', fs, giros)
    # nítido todo lo que se quiere ver; el fondo, lo que salga de esa lente y esa distancia
    hondo = [P.proyectar(q, en[f - pl.f0], m[f - pl.f0], lente, 1.0)[1] for q, f in zip(pl.regiones, pl.fs)]
    cerca, lejos = (np.array([np.percentile(h, x) for h in hondo]) for x in (3, 97))
    focos = [P.diafragma(max(a, 0.02), max(b, 0.021), lente) for a, b in zip(cerca, lejos)]
    n_ = float(pl.p.get('fstop') or max(f for _, f in focos))
    if n_ < 16 or pl.p.get('fstop'):
        d.dof.use_dof, d.dof.aperture_fstop, d.dof.focus_distance = True, n_, focos[0][0]
        fo = np.interp(fs, pl.fs, [x for x, _ in focos])
        if np.abs(fo - fo[0]).max() > 1e-4:
            _claves(d, 'dof.focus_distance', fs, fo)
    return cam


def _hacer(spec, avisos):
    from . import rig
    s = ops._scene()
    actual, original = s.frame_current, s.camera
    _borrar(s)
    referencia = s.camera or original
    s.frame_set(s.frame_start)
    ojo = _Referencia(s, referencia) if referencia is not None else None
    if s.camera is not None:
        s['bs_camara'] = s.camera.name
    fps = s.render.fps / s.render.fps_base
    lista = spec['shots']
    coleccion = ops._collection('Planos') if any('of' in p for p in lista) else None
    hechos, antes = [], None
    for i, p in enumerate(lista):
        f0, f1 = p['from'], (lista[i + 1]['from'] - 1 if i + 1 < len(lista) else s.frame_end)
        r = {'shot': i + 1, 'frames': [f0, f1], 'seconds': round((f1 - f0 + 1) / fps, 2)}
        if p.get('camera') is not None:
            cam, este = bpy.data.objects[p['camera']], None
            r['camera'] = cam.name
        else:
            pl = _Plano(s, p, f0, f1)
            _, en, m, lente, ve, tapa, azimut, elevacion, asoma = _elegir(s, pl, antes, ojo)
            cam = _poner(s, i + 1, pl, en, m, lente, coleccion)
            entra, cuando = P.dentro(pl.regiones, pl.fs, f0, en, m, lente, pl.aspecto)
            tx = P.abertura(lente, pl.aspecto)[0]
            r.update(camera=cam.name, size=pl.tamano, move=pl.mueve, lens=round(lente, 1), angle=round((azimut + 180) % 360 - 180, 1),
                     height=round(elevacion, 1), distance=round(float((en[0] - pl.centros[0]) @ m[0][:, 2]), 3), visible=round(ve, 2),
                     inFrame=round(entra, 2))
            if cam.data.dof.use_dof:
                r['fstop'] = round(cam.data.dof.aperture_fstop, 1)
            if ve < 0.8:
                avisos.append('shots[%d]: %s tapa %d %% de lo que se quiere ver: prueba otro angle o height' % (
                    i, '«%s»' % tapa if tapa else 'algo', round(100 * (1 - ve))))
            if asoma > 0.05:
                avisos.append('shots[%d]: detrás se ve dónde termina el decorado (%d %% de la imagen vacío): prueba otro angle, o "scene"' % (
                    i, round(100 * asoma)))
            if entra < 0.9:
                avisos.append('shots[%d]: en el fotograma %d, %d %% de lo que se quiere ver queda fuera: usa "move": "follow" o un size más '
                              'abierto' % (i, cuando, round(100 * (1 - entra))))
            este = {'ojo': en, 'quien': set(pl.quien.nombres), 'escala': 1.0 / (r['distance'] * tx),
                    'lado': lambda otro, e=en: P.lado(e[-1], otro.centros[0], otro.linea[0]) if otro.linea is not None else 0.0}
            if antes and antes['quien'] & este['quien']:
                va, vb = (antes['lado'](pl), P.lado(en[0], pl.centros[0], pl.linea[0])) if pl.linea is not None else (0.0, 0.0)
                mal = P.corte((antes['ojo'][-1], pl.centros[0], antes['escala']), (en[0], pl.centros[0], este['escala']), va, vb)
                if mal:
                    avisos.append('del plano %d al %d: %s' % (i, i + 1, mal))
        mano = p.get('handheld', spec.get('handheld'))
        if mano and p.get('camera') is None:
            bpy.context.view_layer.update()
            camara.poner(cam, camara.opciones(mano), fps, Vector(pl.centros[0]))
        marca = s.timeline_markers.new(NOMBRE % (i + 1), frame=f0)
        marca.camera = cam
        antes = este
        hechos.append(r)
    if hechos:
        s['bs_planos'] = json.dumps(hechos)
    s.frame_set(actual)
    camara.del_fotograma(s, actual)
    res = {'shots': hechos, 'seconds': round((s.frame_end - s.frame_start + 1) / fps, 2)}
    if spec.get('_sheet') and hechos and bpy.app.background:
        res['sheet'] = hoja(s, spec['_sheet'])
    if avisos:
        res['warnings'] = avisos
    ops._deshacer('shots')
    return res


def op_shots(spec):
    """Una cámara por plano y los cortes. El spec: skills/blender-model/references/planos.md."""
    s = ops._scene()
    cams = [o.name for o in s.objects if o.type == 'CAMERA' and 'bs_plano' not in o]
    errores, avisos = P.revisar(spec, [o.name for o in s.objects], cams, s.frame_start, s.frame_end, s.render.fps / s.render.fps_base)
    for i, p in enumerate(spec.get('shots') or [] if not errores else []):
        for x, donde in ((p.get('handheld'), 'shots[%d]' % i), (spec.get('handheld'), 'spec')):
            try:
                camara.opciones(x)
            except ValueError as e:
                errores.append('%s: %s' % (donde, e))
    validar.exigir(errores)
    return ops._o_nada('shots', _hacer, spec, avisos)


def hoja(s, path):
    """Una imagen con el principio, el medio y el final de cada plano, una fila por plano: para mirarlos sin dibujar nada."""
    hechos = json.loads(s.get('bs_planos', '[]'))
    if not hechos:
        raise ValueError('La escena no tiene planos: hazlos con `shots`')
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    r, sh = s.render, s.display.shading
    guarda = [(r, k, getattr(r, k)) for k in ('engine', 'resolution_percentage', 'filepath', 'use_motion_blur')]
    guarda += [(r.image_settings, 'file_format', r.image_settings.file_format)] + [(sh, k, getattr(sh, k)) for k in (
        'light', 'color_type', 'show_shadows', 'show_cavity')]
    actual, parte = s.frame_current, os.path.splitext(path)[0] + '_parte.png'
    filas = []
    try:
        ops._set_engine(s, 'workbench')
        r.resolution_percentage = max(1, round(100 * 400 / max(r.resolution_x, r.resolution_y)))
        r.use_motion_blur, r.image_settings.file_format, r.filepath = False, 'PNG', parte
        sh.light, sh.color_type, sh.show_shadows, sh.show_cavity = 'STUDIO', 'MATERIAL', True, True
        for x in hechos:
            a, b = x['frames']
            fila = []
            for f in (a, (a + b) // 2, b):
                s.frame_set(f)
                camara.del_fotograma(s, f)
                bpy.ops.render.render(write_still=True)
                fila.append(ops._load_pixels(parte))
            filas.append(np.concatenate([np.pad(q, ((3, 3), (3, 3), (0, 0)), constant_values=1.0) for q in fila], axis=1))
    finally:
        for x, k, v in guarda:
            setattr(x, k, v)
        s.frame_set(actual)
        camara.del_fotograma(s, actual)
        if os.path.exists(parte):
            os.remove(parte)
    todo = np.concatenate(filas[::-1], axis=0).astype(np.float32)        # las filas de Blender van de abajo hacia arriba
    im = bpy.data.images.new('bs_hoja', todo.shape[1], todo.shape[0], alpha=False)
    im.pixels.foreach_set(todo.ravel())
    im.filepath_raw, im.file_format = path, 'PNG'
    im.save()
    bpy.data.images.remove(im)
    return path


def op_sheet(args):
    return {'sheet': hoja(ops._scene(), args['path'])}


# ----------------------------------------------------------------------------------- el video

def video(archivos, wav, path, fps, fps_base, medidas):
    """Un MP4 (H.264, y AAC si hay sonido) con esas imágenes, tal como se ven. Lo hace Blender: no hace falta instalar nada."""
    path = os.path.abspath(path)
    s = bpy.data.scenes.new('bs_montaje')
    try:
        r, im = s.render, s.render.image_settings
        r.resolution_x, r.resolution_y, r.resolution_percentage = medidas[0], medidas[1], 100
        r.fps, r.fps_base = fps, fps_base
        s.frame_start, s.frame_end = 1, len(archivos)
        s.view_settings.view_transform, s.view_settings.look = 'Standard', 'None'     # los colores ya están puestos
        s.view_settings.exposure, s.view_settings.gamma = 0.0, 1.0
        if hasattr(im, 'media_type'):                # 5.0+
            im.media_type = 'VIDEO'
        im.file_format, im.color_mode = 'FFMPEG', 'RGB'
        f = r.ffmpeg
        f.format, f.codec, f.constant_rate_factor, f.ffmpeg_preset, f.gopsize = 'MPEG4', 'H264', 'HIGH', 'GOOD', max(1, round(fps / fps_base))
        f.audio_codec = 'AAC' if wav else 'NONE'
        if wav:
            f.audio_bitrate, f.audio_mixrate = 192, 48000
        se = s.sequence_editor_create()
        tiras = se.strips if hasattr(se, 'strips') else se.sequences         # hasta 4.4 se llamaban sequences
        t = tiras.new_image('imagen', archivos[0], 1, 1)
        for a in archivos[1:]:
            t.elements.append(os.path.basename(a))
        if wav:
            tiras.new_sound('sonido', wav, 2, 1)
        r.use_sequencer, r.use_compositing, r.use_file_extension, r.filepath = True, False, False, path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        bpy.ops.render.render(animation=True, scene=s.name)
    finally:
        sonidos = [x for x in bpy.data.sounds if wav and bpy.path.abspath(x.filepath) == wav]
        bpy.data.scenes.remove(s)
        for x in sonidos:
            bpy.data.sounds.remove(x)
    if not os.path.exists(path) or not os.path.getsize(path):
        raise RuntimeError('Blender no escribió el video %s' % path)
    c = bpy.data.movieclips.load(path)
    n, tam = c.frame_duration, list(c.size)
    bpy.data.movieclips.remove(c)
    if n != len(archivos) or tam != list(medidas):
        raise RuntimeError('El video quedó mal: %d fotogramas de %s, y tenían que ser %d de %s' % (n, tam, len(archivos), list(medidas)))
    return {'video': path, 'frames': n, 'seconds': round(n * fps_base / fps, 3), 'size': tam, 'sound': bool(wav),
            'bytes': os.path.getsize(path)}

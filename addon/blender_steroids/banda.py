"""`sound`: la banda sonora de la animación. Lee de la escena cuándo golpea cada cosa (`motion`), cuándo pisa cada personaje
(`rig`) y desde dónde lo ve la cámara; el sonido lo hace sonido.py. No cambia nada en la escena."""
import json
import math
import os

import bpy

from . import camara, ops, sonido as S, validar


def _golpes(o):
    """[(fotograma, velocidad)] de los movimientos de un objeto. El mismo golpe puede estar en dos canales (un plato cae en
    `location` y se mece en `rotation`): cuenta una vez. También cuando un personaje lo deja en algún sitio."""
    todos = sorted([(f, v) for r in json.loads(o.get('bs_motion', '{}')).values() for f, v in r.get('hits', [])]
                   + [tuple(x) for x in json.loads(o.get('bs_puesto', '[]'))])
    out = []
    for f, v in todos:
        if out and f - out[-1][0] < 0.1:
            out[-1] = (out[-1][0], max(v, out[-1][1]))
        else:
            out.append((f, v))
    return out


def _pasos(o, donde):
    """[(fotograma, velocidad, lado)] del clip que se está viendo."""
    if o.type != 'ARMATURE' or 'bs_pasos' not in o:
        raise ValueError('%s: step es para un esqueleto hecho con `rig`, que anota cuándo pisa. Si lo hizo una versión '
                         'anterior a 1.33, repite `rig`; si no tiene, da los fotogramas con at' % donde)
    ac = o.animation_data and o.animation_data.action
    ps = json.loads(o['bs_pasos']).get(ac.name if ac else '', [])
    return [(f, v, l) for f, l, v in ps]


def _medida(o):
    """El tamaño de un objeto, para el tono: su lado más largo."""
    return max(max(o.dimensions), 1e-3) if o.type in ('MESH', 'CURVE', 'FONT', 'SURFACE', 'META') else 0.2


class _Oido:
    """Dónde está cada cosa para la cámara, fotograma a fotograma."""

    def __init__(self, s):
        self.s, self.antes, self.camara = s, (s.frame_current, s.frame_subframe), s.camera
        self.planos = {p['camera']: p.get('distance') for p in json.loads(s.get('bs_planos', '[]'))}

    def ir(self, f):
        self.s.frame_set(int(math.floor(f)), subframe=f % 1)
        camara.del_fotograma(self.s, int(math.floor(f)))

    def lugar(self, p):
        """(pan de -1 a 1, distancia) de un punto del mundo."""
        cam = self.s.camera
        if cam is None or p is None:
            return 0.0, None
        v = cam.matrix_world.normalized().inverted() @ p
        # en el borde del cuadro suena casi a un lado; nunca del todo, que con audífonos molesta
        ancho = math.tan(cam.data.angle_x / 2) if cam.data.type == 'PERSP' else 0.5
        lejos = max(v.length, 0.1)
        if self.planos.get(cam.name):                # entre un plano general y uno de cerca el volumen no pega un salto: cambia un poco
            lejos = 3.0 * (lejos / self.planos[cam.name]) * self.planos[cam.name] ** 0.25
        return max(-1.0, min(1.0, 0.6 * v.x / (max(abs(v.z), 0.1) * ancho))), lejos

    def volver(self):
        self.s.camera = self.camara
        self.s.frame_set(self.antes[0], subframe=self.antes[1])


def _de_donde(o, lado=None):
    if o is None:
        return None
    o = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if lado:
        return o.matrix_world @ o.pose.bones['foot.' + lado].head
    return o.matrix_world.translation.copy()


def op_sound(args):
    """Escribe un WAV tan largo como la animación. El spec: skills/blender-model/references/sonido.md."""
    spec, destino = args.get('spec') or {}, os.path.abspath(args['path'])
    errores, avisos = S.revisar(spec, [o.name for o in bpy.data.objects])
    validar.exigir(errores)
    if not destino.lower().endswith('.wav'):
        raise ValueError('sound escribe un .wav, no %s' % (os.path.splitext(destino)[1] or 'un archivo sin extensión'))
    s = ops._scene()
    fps = s.render.fps / s.render.fps_base
    f0, f1 = args.get('frames') or (s.frame_start, s.frame_end)
    if f1 < f0:
        raise ValueError('frames: el final (%d) es menor que el inicio (%d)' % (f1, f0))
    largo = int(round((f1 - f0 + 1) / fps * S.HZ))
    oido, listas, roces = _Oido(s), [], []
    try:
        for i, p in enumerate(spec['tracks']):
            donde = 'tracks[%d]%s' % (i, ' «%s»' % p['object'] if p.get('object') else '')
            o = bpy.data.objects[p['object']] if p.get('object') else None
            if p['sound'] in S.ROCES:
                roces.append((i, p, o, []))
                continue
            if p.get('at'):
                ms = [(x[0], x[1] if len(x) > 1 else 1.0, None) for x in (x if isinstance(x, list) else [x] for x in p['at'])]
            elif p['sound'] == 'step':
                ms = _pasos(o, donde)
            else:
                ms = [m + (None,) for m in _golpes(o)]
                if not ms:
                    raise ValueError('%s no golpea nada: necesita un motion fall, rock o snap, que un personaje lo deje (put), o los fotogramas en at' % donde)
            dentro = sorted(m for m in ms if f0 <= m[0] < f1 + 1)
            if not dentro:
                avisos.append('%s: no suena nada entre los fotogramas %d y %d' % (donde, f0, f1))
            for f, v, lado in dentro:
                oido.ir(f)
                pan, lejos = oido.lugar(_de_donde(o, lado))
                listas.append([i, f, v, float(p.get('size') or (_medida(o) if o and p['sound'] != 'step' else 0.2)), pan, lejos, lado])
        if roces:
            for f in range(f0 - 1, f1 + 1):
                oido.ir(f)
                for _, _, o, r in roces:
                    r.append((_de_donde(o),) + oido.lugar(_de_donde(o)))
    finally:
        oido.volver()
    # lo que está al doble de la distancia de siempre suena 6 dB más bajo
    ds = sorted([x[5] for x in listas if x[5]] or [x[2] for r in roces for x in r[3] if x[2]])
    media = ds[len(ds) // 2] if ds else 1.0
    baja = lambda d: 20 * math.log10(media / d) if d else 0.0
    pistas, eventos = [], []
    for i, p in enumerate(spec['tracks']):
        mios = [x for x in listas if x[0] == i]
        semilla = int(p.get('seed', i))
        if mios:
            tope = max(x[2] for x in mios)
            gs = [((f - f0) / fps, v, t, pan, baja(d)) for _, f, v, t, pan, d, _ in mios]
            pistas.append(S.pista(p, gs, largo, semilla))
            for g, x in zip(gs, mios):
                eventos.append({'frame': round(x[1], 2), 'second': round(g[0], 3), 'object': p.get('object'), 'sound': p['sound'],
                                'db': round(p.get('gain', 0) + S.NIVEL.get(p['sound'], 0) + S.nivel(x[2], tope) + g[4], 1),
                                'pan': round(g[3], 2)})
    for i, p, o, r in roces:
        rapidez = [(b[0] - a[0]).length * fps for a, b in zip(r, r[1:])]
        tope = max(rapidez)
        if tope < 1e-3:
            raise ValueError('tracks[%d] «%s»: no se mueve, así que no hace ruido. Una pieza blanda no cambia de sitio: usa una '
                             'que vaya entera con el hueso (la mano)' % (i, o.name))
        y = S.roce(p['sound'], [v / tope for v in rapidez], fps, largo, int(p.get('seed', i)))
        t = S.np.arange(largo) / S.HZ * fps
        pan = S.np.interp(t, range(len(rapidez)), [x[1] for x in r[1:]])
        pistas.append(S.lados(pan) * y * S.db(p.get('gain', 0) + S.NIVEL[p['sound']]))
        eventos.append({'object': o.name, 'sound': p['sound'], 'maxSpeed': round(tope, 2), 'loudestFrame': f0 + rapidez.index(tope)})
    y = S.mezcla(pistas, largo, spec.get('room', 'room'), spec.get('ambience'), spec.get('ambienceLevel', -52), spec.get('level', -1.0))
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    S.guardar(destino, y)
    pico = float(abs(y).max())
    res = {'path': destino, 'seconds': round(largo / S.HZ, 3), 'frames': [f0, f1], 'fps': fps, 'rate': S.HZ,
           'peakDb': round(20 * math.log10(max(pico, 1e-9)), 1),
           'rmsDb': round(10 * math.log10(max(float((y ** 2).mean()), 1e-18)), 1), 'events': eventos}
    if avisos:
        res['warnings'] = avisos
    return res

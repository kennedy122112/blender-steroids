"""Cámara en mano: respira y se balancea sin parar, unas pocas ondas lentas en el lugar y en la mirada.

`ondas` es pura (se prueba con tests/test_camara.py). `poner` y `quitar` las cuelgan de una cámara con dos restricciones
que siguen a un vacío animado, así se suman a lo que la cámara ya haga: sus claves, un objetivo que sigue, un padre. El
vacío no está en ninguna colección: no aparece en la escena ni en lo que se exporta, y se va solo con su cámara.

La receta (ondas de ritmos que no encajan entre sí, más giro que viaje, medio grado como mucho) sigue a Seif Hashish, ver
AVISOS-DE-TERCEROS.md."""
import json
import math
import random

CLAVES = frozenset(('amount', 'speed', 'seed'))
GIRO = (0.5, 0.5, 0.2)              # grados como mucho: cabeceo, paneo y alabeo
VIAJE = (0.0025, 0.0025, 0.002)     # metros por cada metro hasta lo que mira
RITMOS = ((0.23, 0.58), (0.61, 0.3), (1.7, 0.12))      # Hz y qué parte pone: la respiración, el balanceo, el pulso
GIRA, MUEVE = 'bs_mano_giro', 'bs_mano_lugar'


def opciones(v):
    """`handheld` del spec, completo: {amount, speed, seed}; None si la cámara va firme."""
    if v is None or v is False:
        return None
    if v is True:
        v = {}
    elif isinstance(v, (int, float)):
        v = {'amount': v}
    elif not isinstance(v, dict):
        raise ValueError('handheld tiene que ser true, false, un número o { amount, speed, seed }, no %r' % (v,))
    o = {'amount': 1.0, 'speed': 1.0, 'seed': 0}
    o.update((k, x) for k, x in v.items() if k in CLAVES)
    for k, x in o.items():
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise ValueError('handheld: %s tiene que ser un número, no %r' % (k, x))
    if not 0 <= o['amount'] <= 10:
        raise ValueError('handheld: amount va de 0 (firme) a 10; 1 es una mano tranquila')
    if not 0 < o['speed'] <= 5:
        raise ValueError('handheld: speed va de más de 0 a 5; 1 es el ritmo normal')
    return o if o['amount'] else None


def ondas(o, distancia, fps):
    """{(canal, eje): [(amplitud, radianes por fotograma, fase), …]}. La misma `seed` da el mismo pulso: sirve para dos
    tomas que se continúan. La suma de las amplitudes es el tope: nunca se pasa."""
    azar = random.Random(o['seed'])
    res = {}
    for canal, topes in (('rotation_euler', [math.radians(g) for g in GIRO]), ('location', [v * distancia for v in VIAJE])):
        for eje, tope in enumerate(topes):
            res[canal, eje] = [(tope * parte * o['amount'],
                                2 * math.pi * hz * o['speed'] * azar.uniform(0.85, 1.15) / fps,
                                azar.uniform(0, 2 * math.pi)) for hz, parte in RITMOS]
    return res


def valor(ws, fotograma):
    return sum(a * math.sin(w * fotograma + f) for a, w, f in ws)


# ----------------------------------------------------------------------------------- en Blender

def del_fotograma(s, f):
    """Pone la cámara del plano de ese fotograma, si la escena tiene cortes (marcas con cámara), y la devuelve. Al reproducir
    lo hace Blender; al dibujar un fotograma suelto, no."""
    marcas = sorted((m for m in s.timeline_markers if m.camera is not None), key=lambda m: m.frame)
    if marcas:
        s.camera = next((m for m in reversed(marcas) if m.frame <= f), marcas[0]).camera
    return s.camera


def quitar(cam):
    """Deja la cámara firme. Devuelve lo que tenía, para volver a ponerlo."""
    import bpy
    for c in [c for c in cam.constraints if c.name in (GIRA, MUEVE)]:
        vacio = c.target
        cam.constraints.remove(c)
        if vacio is not None and not any(k.target == vacio for k in cam.constraints if hasattr(k, 'target')):
            cam.pop('bs_mano', None)
            accion = vacio.animation_data.action if vacio.animation_data else None
            bpy.data.objects.remove(vacio)
            if accion is not None and accion.users == 0:
                bpy.data.actions.remove(accion)
    tenia = cam.get('bs_handheld')
    if tenia is not None:
        del cam['bs_handheld']
    return json.loads(tenia) if tenia else None


def _distancia(cam, centro):
    """Hasta lo que mira: su objetivo, su foco o el centro de la escena. El viaje va en proporción: así una taza de
    cerca y una plaza de lejos se mueven igual en la imagen."""
    aqui = cam.matrix_world.translation
    sigue = next((c.target for c in cam.constraints if c.type == 'TRACK_TO' and c.target), None)
    foco = cam.data.dof
    if sigue is None and foco.use_dof:
        if foco.focus_object is None:
            return foco.focus_distance
        sigue = foco.focus_object
    return max(1e-3, ((sigue.matrix_world.translation if sigue else centro) - aqui).length)


def poner(cam, o, fps, centro):
    import bpy
    from . import ops
    quitar(cam)
    vacio = bpy.data.objects.new('bs_mano_' + cam.name, None)
    for (canal, eje), ws in ondas(o, _distancia(cam, centro), fps).items():
        vacio.keyframe_insert(canal, index=eje, frame=1)
        fc = next(c for c in ops._fcurve_bag(vacio).fcurves if c.data_path == canal and c.array_index == eje)
        for a, w, f in ws:
            m = fc.modifiers.new('FNGENERATOR')      # sin claves: vale para cualquier fotograma, y entre dos
            m.use_additive = True
            m.amplitude, m.phase_multiplier, m.phase_offset = a, w, f
    g = cam.constraints.new('COPY_ROTATION')
    g.name, g.target, g.mix_mode = GIRA, vacio, 'AFTER'      # gira sobre sus propios ejes, ya apuntada
    m = cam.constraints.new('COPY_LOCATION')
    m.name, m.target, m.use_offset = MUEVE, vacio, True
    cam['bs_mano'] = vacio                           # una restricción no cuenta como uso: sin esto, al guardar se pierde
    cam['bs_handheld'] = json.dumps(o)


def soltar(s):
    """Deja firmes todas las cámaras de la escena, para medir o apuntar sin el pulso. Devuelve {nombre: opciones}."""
    return {o.name: quitar(o) for o in s.objects if o.type == 'CAMERA'}


def retomar(s, en_mano):
    """Vuelve a poner lo que quitó `soltar`, con las distancias y los fps de ahora."""
    import bpy
    from . import ops
    en_mano = {n: o for n, o in en_mano.items() if o and n in s.objects}
    if not en_mano:
        return
    bpy.context.view_layer.update()
    centro, _ = ops._bounds([o for o in s.objects if o.type in ('MESH', 'FONT', 'CURVE') and not o.hide_render])
    for n, o in en_mano.items():
        poner(s.objects[n], o, s.render.fps / s.render.fps_base, centro)

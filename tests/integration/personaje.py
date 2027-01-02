"""
Prueba de integración de `rig` con Blender sin interfaz: el ejemplo (examples/brizna.json) con su esqueleto y
los casos que no tiene. Lo que importa se mide en las mallas ya deformadas, no con las cuentas del rig.

    python tests/integration/personaje.py [carpeta_de_trabajo]
"""
import json
import os
import shutil
import struct
from concurrent.futures import ThreadPoolExecutor

from comun import EJEMPLOS, check, cli, correr, fallas, png, ruta, script, spec

FIGURA = os.path.join(EJEMPLOS, 'brizna.json')
ESQUELETO = os.path.join(EJEMPLOS, 'brizna', 'esqueleto.json')
CLIPS = ['Agacharse', 'Caminar', 'Correr', 'Saltar', 'Saludar']


def cerca(a, b, tol=0.002):
    return a is not None and abs(a - b) <= tol


MALLAS = '''
import numpy as np
s = bpy.context.scene
arm = bpy.data.objects.get('EsqueletoBrizna')
def puntos(n):
    e = bpy.data.objects[n].evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = e.to_mesh()
    p = np.array([e.matrix_world @ v.co for v in me.vertices])
    e.to_mesh_clear()
    return p
def usar(n):
    ad = arm.animation_data
    ad.action = bpy.data.actions[n]
    if hasattr(ad, 'action_slot'):
        ad.action_slot = ad.action.slots[0]
def reposo():
    if arm:
        arm.data.pose_position = 'REST'
    bpy.context.view_layer.update()
    r = {o.name: puntos(o.name) for o in bpy.data.objects if o.type == 'MESH'}
    if arm:
        arm.data.pose_position = 'POSE'
    bpy.context.view_layer.update()
    return r
def cajas(r):
    return {n: p.min(0).tolist() + p.max(0).tolist() for n, p in r.items()}
'''

MEDIR = MALLAS + '''
quieto = reposo()
r = {'cajas': cajas(quieto)}
usar('Caminar')
suelo, y = [], []
for f in range(1, 50):
    s.frame_set(f)
    suelo.append(float(min(puntos(n)[:, 2].min() for n in ('BotaI', 'BotaD'))))
    y.append(float(puntos('Cabeza')[:, 1].mean()))
r['suelo'], r['avance'] = [min(suelo), max(suelo)], y[0] - y[48]
for n, fin in (('Correr', 15), ('Saltar', 42)):
    usar(n)
    v = []
    for f in range(1, fin):
        s.frame_set(f)
        v.append([float(puntos(b)[:, 2].min()) for b in ('BotaI', 'BotaD')] + [float(puntos('Cabeza')[:, 2].mean())])
    r[n] = v
usar('Agacharse')
s.frame_set(20)
r['botas'] = max(float(abs(puntos(n) - quieto[n]).max()) for n in ('BotaI', 'BotaD'))
r['baja'] = float((quieto['Cabeza'] - puntos('Cabeza'))[:, 2].mean())
p, q = puntos('PiernaI'), quieto['PiernaI']
abajo = q[:, 2] < q[:, 2].min() + 0.01
r['tobillo'] = float(np.linalg.norm(p[abajo].mean(0) - q[abajo].mean(0)))   # el extremo que va dentro de la bota
usar('Saludar')
choca, oreja = [], []
for f in range(1, 49):
    s.frame_set(f)
    # cuánto se mete la mano en la cabeza: en los ejes de la cabeza, que es casi un elipsoide
    m = bpy.data.objects['Cabeza'].evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.inverted()
    h = np.array([m @ Vector(v) for v in puntos('ManoI')])
    choca.append(float(((h / [0.22, 0.19, 0.19]) ** 2).sum(1).min()))
    oreja.append(float(np.linalg.norm(puntos('ManoI')[:, None] - puntos('OrejaI')[None], axis=2).min()))
r['choca'], r['oreja'] = min(choca), min(oreja)
s.frame_set(12)
r['mano'] = puntos('ManoI').mean(0).tolist()
def al_centro(a, b):
    return float(np.linalg.norm(a.mean(0) - b.mean(0)))
r['ojo'] = al_centro(puntos('OjoI'), puntos('Cabeza')) - al_centro(quieto['OjoI'], quieto['Cabeza'])
result = r
'''

CONTAR = MALLAS + '''
b = bpy.data.objects['BrazoI']
result = {'cajas': cajas(reposo()), 'n': [len(bpy.data.objects), len(bpy.data.actions), len(bpy.data.armatures),
          len(arm.animation_data.nla_tracks), len(arm.data.bones), len(b.vertex_groups), len(b.modifiers)]}
'''

# el centro de cada mitad de la pieza con espejo, a mitad de la pose
PIES = MALLAS + '''
s.frame_set(10)
p = puntos('Pies')
result = [[round(float(c), 5) for c in p[lado].mean(0)] for lado in (p[:, 0] > 0, p[:, 0] <= 0)]
'''

# las cajas de todas las piezas en tres momentos de cada clip, para comparar un archivo reabierto con el original
MOMENTOS = MALLAS + '''
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
ad = arm.animation_data
for t in ad.nla_tracks:
    t.mute = True
r = {'huesos': len(arm.data.bones), 'mallas': sorted(o.name for o in bpy.data.objects if o.type == 'MESH')}
for c in %r:
    # en FBX, «Esqueleto|Clip»; en GLB, Blender 4.2 los llama «Clip_Esqueleto»
    ad.action = next(a for a in bpy.data.actions if a.name in (c, c + '_' + arm.name)
                     or a.name.startswith(arm.name) and a.name.endswith('|' + c))
    if hasattr(ad, 'action_slot'):
        ad.action_slot = next(x for x in ad.action.slots if x.target_id_type == 'OBJECT')
    a, b = ad.action.frame_range
    r[c + ' dura'] = float(b - a)
    for u in (0.1, 0.45, 0.8):
        f = a + (b - a) * u
        s.frame_set(int(f), subframe=f %% 1)
        bpy.context.view_layer.update()
        r['%%s %%s' %% (c, u)] = cajas({o.name: puntos(o.name) for o in bpy.data.objects if o.type == 'MESH'})
result = r
''' % CLIPS


def leer(archivo, nombre, codigo):
    r = cli('exec', '--file', archivo, '--script', script(nombre, codigo))
    if not r.get('ok'):
        fallas.append({nombre: r.get('error')})
    return r.get('result') or {}


def corridas(a, b):
    """Lo más que se movió una pieza entre dos medidas de sus cajas."""
    return max((abs(x - y) for n in a for x, y in zip(a[n], (b or {}).get(n, [9] * 6))), default=9)


def ejemplo():
    base, con = ruta('brizna.blend'), ruta('brizna_rig.blend')
    r = cli('build', '--file', base, '--spec', FIGURA)
    check('el ejemplo se arma sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    r = cli('rig', '--file', base, '--spec', ESQUELETO, '--save', con)
    clips = {c['name']: c for c in r.get('clips') or []}
    check('une todas las piezas y hace los cinco clips', r.get('ok') and sorted(clips) == CLIPS and r['unbound'] == ['Piso']
          and len(r['bones']) == 19 and not r.get('warnings'), r)
    camina = clips.get('Caminar', {})
    check('el pie de apoyo toca el piso y no patina', [camina.get(k) for k in ('footMinZ', 'footMaxGap', 'footSlide')]
          == [0, 0, 0], camina)
    if not r.get('ok'):
        return
    check('avisa de lo que se mete bajo la ropa como unido, y de nada más', all(c['joined'] and 'Tunica' in (c['object'], c['into'])
          for x in clips.values() for c in x['collisions']) and clips['Agacharse']['collisions'], clips)
    otra_vez = shutil.copy(con, ruta('repetido.blend'))
    antes = leer(base, 'antes.py', MALLAS + 'result = cajas(reposo())')
    with ThreadPoolExecutor(3) as ex:
        ref = ex.submit(leer, con, 'momentos.py', MOMENTOS)
        m, *_ = [ex.submit(*t) for t in ((leer, con, 'medir.py', MEDIR), (reabrir, con, '.glb', ref), (reabrir, con, '.fbx', ref), (ligero, con, ref),
                                         (repetir, otra_vez, antes), (mano_en_la_cabeza, base), (toma, base))]
        m = m.result()
    check('unir las piezas no las mueve', antes and corridas(antes, m.get('cajas')) < 1e-5, corridas(antes, m.get('cajas')))
    check('las botas pisan justo el piso en toda la caminata', m.get('suelo') and max(map(abs, m['suelo'])) < 1e-4, m.get('suelo'))
    check('avanza lo que dice', cerca(m.get('avance'), camina['distance'], 1e-3), [m.get('avance'), camina['distance']])
    corre, salta = m.get('Correr') or [[9, 9, 9]], m.get('Saltar') or [[9, 9, 9]]
    vuela = lambda v: sum(min(x[:2]) > 0.002 for x in v)
    check('al correr y saltar las botas no atraviesan el piso, y hay fotogramas con las dos en el aire',
          min(min(x[:2]) for x in corre + salta) > -1e-4 and 1 <= vuela(corre) < 8 and 9 <= vuela(salta) <= 12, [corre, salta])
    s = clips['Saltar']
    check('el salto sube lo pedido, y la respuesta dice cuándo despega y cae', max(x[2] for x in salta) - salta[0][2] > 0.28
          and cerca(s['landingFrame'] - s['takeoffFrame'], 24 * s['airSeconds'], 0.05) and s['footMinZ'] == s['footSlide'] == 0
          and clips['Correr']['speed'] > 2 * camina['speed'], [s, clips['Correr']])
    check('al agacharse baja el cuerpo y las botas no se mueven', m.get('botas', 1) < 1e-4 and m.get('baja', 0) > 0.1, m)
    check('una pierna doblada sigue unida a su bota', m.get('tobillo', 1) < 0.01, m.get('tobillo'))
    check('al saludar la mano sube y no toca la cabeza ni la oreja', m.get('mano') and m['mano'][2] > 0.8
          and m.get('choca', 0) > 1 and m.get('oreja', 0) > 0.01, [m.get('mano'), m.get('choca'), m.get('oreja')])
    check('lo que cuelga de una pieza va con ella', abs(m.get('ojo', 1)) < 1e-4, m.get('ojo'))


def mano_en_la_cabeza(base):
    """El saludo que salió mal la primera vez: el brazo sube de más y la mano entra en la cabeza."""
    with open(ESQUELETO, encoding='utf-8') as f:
        e = json.load(f)
    e['poses'] = {'mal': {'upper_arm.L': {'side': 112, 'forward': 8}, 'forearm.L': {'side': 38}}}
    e['clips'] = [{'name': 'Mal', 'keys': [{'frame': 1}, {'frame': 12, 'pose': 'mal'}, {'frame': 24}]}]
    e.pop('active')
    f = ruta('mal.blend')
    r = cli('rig', '--file', base, '--spec', spec('mano.json', e), '--save', f)
    c = {(x['object'], x['into']): x for x in ((r.get('clips') or [{}])[0].get('collisions') or [])}
    x = c.get(('ManoI', 'Cabeza')) or {}
    check('avisa que la mano atraviesa la cabeza y en qué fotogramas', x.get('depth', 0) > 0.03 and not x['joined']
          and x['frames'][0][0] > 4 and x['frames'][0][1] < 21 and x['worst'] in range(9, 16)
          and any('ManoI' in a and 'Cabeza' in a for a in r.get('warnings') or []), r.get('error') or r.get('warnings'))
    r = cli('check', '--file', f, '--animation', '--objects', 'ManoI')
    c = [(x['object'], x['into']) for x in r.get('collisions') or []]
    check('check --animation encuentra lo mismo en el archivo', ('ManoI', 'Cabeza') in c, r.get('error') or c)


def toma(base):
    """Varios clips en uno (`sequence`), con un giro, y algo que cuelga de la cabeza y se mueve por ella (`follow`)."""
    with open(ESQUELETO, encoding='utf-8') as f:
        e = json.load(f)
    e['clips'] = [{'name': 'Caminar', 'walk': {'cycles': 1}}, {'name': 'Saltar', 'jump': {'height': 0.15}},
                  {'name': 'Toma', 'sequence': ['Caminar', {'pose': 'reposo', 'hold': 4, 'direction': [1, 0.1]}, 'Saltar', 'Caminar']}]
    e['active'] = 'Toma'
    e['parts']['Eje'] = 'head'
    f = ruta('toma.blend')
    cli('build', '--file', base, '--spec', spec('eje.json', {'objects': [
        {'name': 'Eje', 'type': 'empty', 'location': [0, 0, 1.14]}]}), '--save', f)
    r = cli('rig', '--file', f, '--spec', spec('toma.json', e), '--save', f)
    c = ((r.get('clips') or [{}])[-1])
    pasos = c.get('steps') or []
    check('la toma encadena los clips sin patinar, y al girar una bota no pisa la otra', r.get('ok') and len(pasos) == 4
          and c['footMinZ'] == c['footMaxGap'] == c['footSlide'] == 0
          and not any({'BotaI', 'BotaD'} == {x['object'], x['into']} for x in c['collisions']), r.get('error') or c)
    if not pasos:
        return
    pisa = c.get('footsteps') or []
    s = cli('sound', '--file', f, '--path', ruta('toma.wav'), '--spec', spec('suena.json', {'tracks': [
        {'object': r['rig'], 'sound': 'step'}, {'object': 'ManoI', 'sound': 'cloth'}]}))
    ev = [e for e in s.get('events') or [] if e['sound'] == 'step']
    cae = pasos[2]['landingFrame']
    check('los pasos suenan cuando pisa, y la caída del salto más fuerte', len(pisa) >= 6 and [p[0] for p in pisa if p[0] == cae] == [cae] * 2
          and [e['frame'] for e in ev] == [p[0] for p in pisa] and max(ev, key=lambda e: e['db'])['frame'] == cae, [pisa, s])
    r = cli('build', '--file', f, '--spec', spec('sigue.json', {'animation': [
        {'object': 'Eje', 'property': 'rotation', 'axis': 'x',
         'motion': {'kind': 'follow', 'leader': 'Cabeza', 'leaderAxis': 'z', 'frequency': 2.5, 'gain': 1}}]}), '--save', f)
    m = (r.get('motions') or [{}])[0]
    check('follow sigue a una pieza que llevan los huesos', m.get('maxAbs', 0) > 1 and m['frameRange'] == c['frames'],
          r.get('error') or m)
    v = leer(f, 'toma.py', MALLAS + '''
v = []
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f)
    p = puntos('Cabeza').mean(0)
    v.append([float(min(puntos(b)[:, 2].min() for b in ('BotaI', 'BotaD')))] + p.tolist())
result = v
''')
    paso = max((sum((a - b) ** 2 for a, b in zip(x[1:], y[1:])) ** 0.5 for x, y in zip(v, v[1:])), default=9)
    check('en Blender la cabeza no salta entre un clip y otro, y las botas no se hunden', len(v) == c['frames'][1]
          and paso < 0.09 and min(x[0] for x in v) > -1e-4, [len(v), paso, min(x[0] for x in v) if v else None])
    check('gira hacia donde se le dijo y sigue caminando hacia allá', cerca(pasos[1]['heading'], 95.7, 0.2)
          and v[-1][1] - v[pasos[2]['frames'][1]][1] > 0.4, [pasos, v[-1:]])


def repetir(con, antes):
    """build y rig otra vez, con el archivo a mitad de un clip: ni duplica ni mueve."""
    r = cli('build', '--file', con, '--spec', FIGURA, '--save', con)
    check('repetir build no crea nada ni avisa', r.get('ok') and not r.get('created') and not r.get('warnings'), r)
    uno = leer(con, 'contar1.py', CONTAR)
    r = cli('rig', '--file', con, '--spec', ESQUELETO, '--save', con)
    dos = leer(con, 'contar2.py', CONTAR)
    corre = [corridas(antes, x.get('cajas')) for x in (uno, dos)]
    check('repetir build y rig deja cada pieza en su sitio', r.get('ok') and r.get('created') is False and max(corre) < 1e-5,
          r.get('error') or corre)
    check('repetir no duplica clips, huesos, grupos ni modificadores', uno.get('n') and uno['n'] == dos.get('n')
          and uno['n'][1:] == [5, 1, 5, 19, 2, 1], [uno.get('n'), dos.get('n')])
    r = cli('rig', '--file', con, '--spec', spec('mal.json', {'joints': {'hips': [0, 0, 0.4]}, 'parts': {'Cabza': 'head'}}))
    check('un spec malo no toca la escena y dice qué falta', not r.get('ok') and r.get('sceneChanged') is False
          and 'falta «neck»' in r.get('error', '') and 'le faltan puntos' in r.get('error', ''), r)


def reabrir(con, ext, ref):
    """El personaje solo, exportado y abierto aparte: todas las piezas en su sitio, en todos los clips."""
    path = ruta('brizna' + ext)
    r = cli('export', '--file', con, '--path', path, '--objects', 'EsqueletoBrizna')
    check('exporta %s' % ext, r.get('ok'), r.get('error'))
    if ext == '.glb' and r.get('ok'):
        with open(path, 'rb') as f:
            datos = f.read()
        j = json.loads(datos[20:20 + struct.unpack('<I', datos[12:16])[0]])
        nombres = sorted(a['name'] for a in j.get('animations', []))
        check('el GLB lleva los cinco clips y la piel de las piezas blandas', nombres == CLIPS
              and sum('skin' in n for n in j['nodes']) == 5, [nombres, sum('skin' in n for n in j['nodes'])])
    otro = ruta('reabierto_%s.blend' % ext[1:])
    r = cli('import', '--file', otro, '--path', path)
    check('%s se vuelve a importar' % ext, r.get('ok'), r.get('error'))
    m = leer(otro, 'momentos_%s.py' % ext[1:], MOMENTOS)
    ref = ref.result()
    check('%s: el personaje va entero y solo, sin huesos de relleno' % ext, m.get('huesos') == 19
          and m.get('mallas') == [n for n in ref['mallas'] if n != 'Piso'], [m.get('huesos'), m.get('mallas')])
    # import centra el modelo en su base: el mismo corrimiento, chico, para todo y en todo momento
    k = CLIPS[0] + ' 0.1'
    corre = [a - b for a, b in zip((m.get(k) or {}).get('Cabeza', [9] * 6), ref[k]['Cabeza'])]
    check('%s: importado queda centrado y apoyado en el piso' % ext, max(map(abs, corre)) < 0.03 and cerca(corre[2], 0, 5e-4), corre)
    error = {}
    for k, piezas in ref.items():
        if k.endswith('dura'):
            error[k] = abs(m.get(k, 99) - piezas)
        elif isinstance(piezas, dict):
            error[k] = max(abs(a + c - b) for n in piezas if n != 'Piso'
                           for a, b, c in zip(piezas[n], (m.get(k) or {}).get(n, [9] * 6), corre))
    check('%s: los cinco clips llegan iguales, a menos de medio milímetro' % ext, error and max(error.values()) < 5e-4, error)


def ligero(con, ref):
    """`export -Game` de un personaje: con muchos menos triángulos se dobla igual, en todos los clips."""
    r = cli('export', '--file', con, '--path', ruta('ligero.glb'), '--objects', 'EsqueletoBrizna', '--game', '--collision')
    g = r.get('game') or {}
    check('personaje para juegos: menos de la mitad de triángulos y una cápsula', r.get('ok') and g['triangles']['after'] < 0.5 * g['triangles']['before']
          and g['collision']['shapes'] == ['EsqueletoBrizna_colision'], r)
    otro = ruta('ligero.blend')
    cli('import', '--file', otro, '--path', ruta('ligero.glb'))
    m, ref = leer(otro, 'momentos_ligero.py', MOMENTOS), ref.result()
    k = CLIPS[0] + ' 0.1'
    corre = [a - b for a, b in zip((m.get(k) or {}).get('Cabeza', [9] * 6), ref[k]['Cabeza'])]
    error = {k: max(abs(a + c - b) for n in piezas if n != 'Piso' for a, b, c in zip(piezas[n], (m.get(k) or {}).get(n, [9] * 6), corre))
             for k, piezas in ref.items() if isinstance(piezas, dict)}
    check('personaje para juegos: se mueve igual en los cinco clips, a 4 mm como mucho', error and max(error.values()) < 4e-3, error)


def casos():
    """Lo que el ejemplo no tiene: una pieza con espejo, un cortador, una pieza sin cortes, un personaje
    sin brazos ni cuello y FBX."""
    f = ruta('casos.blend')
    cli('build', '--file', f, '--spec', spec('casos.json', {'objects': [
        {'name': 'Torso', 'type': 'cube', 'size': [0.2, 0.15, 0.4], 'location': [0, 0, 0.65],
         'modifiers': [{'type': 'boolean', 'object': 'Corte', 'operation': 'difference'}]},
        {'name': 'Corte', 'type': 'cube', 'size': 0.08, 'location': [0, -0.075, 0.7], 'cutter': True},
        {'name': 'Pies', 'type': 'cube', 'size': [0.08, 0.2, 0.06], 'location': [0.08, -0.03, 0.03],
         'modifiers': [{'type': 'mirror', 'axis': 'X', 'mirrorObject': 'Torso'}]},
        {'name': 'Palo', 'type': 'cylinder', 'radius': 0.03, 'depth': 0.4, 'location': [0.08, 0, 0.26]}]}))
    e = {'joints': {'hips': [0, 0, 0.48], 'neck': [0, 0, 0.85], 'top': [0, 0, 1.1], 'hip.L': [0.08, 0, 0.46],
                    'knee.L': [0.08, -0.005, 0.27], 'ankle.L': [0.08, 0, 0.08], 'toe.L': [0.08, -0.12, 0.02]},
         'parts': {'Torso': 'chest', 'Pies': 'foot.L', 'Palo': ['thigh.L', 'shin.L']},
         'clips': [{'name': 'Paso', 'keys': [{'frame': 1}, {'frame': 10, 'pose': {
             'thigh.L': {'forward': 50}, 'chest': {'turn': 90}}}]}]}
    r = cli('rig', '--file', f, '--spec', spec('casos_rig.json', e), '--save', f)
    check('avisa que un cilindro sin cortes no se dobla', r.get('ok') and len(r.get('warnings') or []) == 1
          and '«Palo»' in r['warnings'][0], r.get('error') or r.get('warnings'))
    v = leer(f, 'casos.py', PIES + '''
t = puntos('Torso')
result = {'pies': result, 'n': len(t), 'hueco': t[abs(t[:, 2] - 0.7) < 0.045].mean(0).tolist()}
''')
    izq, der = v.get('pies') or [[0] * 3] * 2
    check('la mitad espejada va con el otro pie', izq[2] > 0.08 and all(cerca(a, b, 1e-4) for a, b in zip(der, [-0.08, -0.03, 0.03])),
          v)
    check('el hueco de un cortador gira con su pieza', v.get('n', 0) > 8 and v['hueco'][0] > 0.03
          and cerca(v['hueco'][1], 0, 1e-3), v)
    r = cli('build', '--file', f, '--spec', ruta('casos.json'), '--save', f)
    w = leer(f, 'casos2.py', PIES)
    check('tras repetir build el espejo sigue bien', r.get('ok') and w and w == v['pies'], [w, v])
    r = cli('export', '--file', f, '--path', ruta('casos.fbx'))
    check('exporta FBX', r.get('ok') and (r.get('bytes') or 0) > 10000, r)


CARA = MALLAS + '''
from mathutils.bvhtree import BVHTree
cab, partes = bpy.data.objects['Cabeza'], [o for o in bpy.data.objects if 'bs_cara' in o]
def arbol():
    e = cab.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = e.to_mesh()
    t = BVHTree.FromPolygons([v.co.copy() for v in me.vertices], [tuple(p.vertices) for p in me.polygons])
    e.to_mesh_clear()
    return t
def en_la_cabeza(o):
    m = np.array(cab.matrix_world.inverted())
    return puntos(o.name) @ m[:3, :3].T + m[:3, 3]
piel, r = arbol(), {'sobre': [], 'ojos': [], 'cierra': [], 'viaje': []}
n = 175                                              # los puntos de una rejilla: el primer ojo
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f)
    for o in partes:
        p = en_la_cabeza(o)
        cs = p[np.array([c.vertices for c in o.data.polygons])].mean(1)
        r['sobre'].append(min((Vector(c) - q).dot(u) for c in cs for q, u, _, _ in [piel.find_nearest(Vector(c))]))
        if o.name.endswith('Ojos'):
            r['ojos'].append(p[:n].mean(0).tolist())
            r['cierra'].append(float(np.ptp(p[:n, 2])))
    r['viaje'].append(float(puntos(partes[0].name)[:, 1].mean()))
r['sobre'] = min(r['sobre'])
r['boca'] = {o.name: [k.name for k in o.data.shape_keys.key_blocks] for o in partes}
r['n'] = [len(bpy.data.objects), len(bpy.data.actions), len(bpy.data.meshes), len(bpy.data.materials)]
r['lado'] = 1 if r['ojos'][0][0] > 0 else -1
result = r
'''


def caras():
    """`face`: sobre un personaje con esqueleto que camina, y sobre caras hechas de otra manera."""
    base, con = ruta('cara0.blend'), ruta('cara1.blend')
    cli('build', '--file', base, '--spec', FIGURA)
    with open(ESQUELETO, encoding='utf-8') as f:
        e = json.load(f)
    e['clips'] = [{'name': 'Caminar', 'walk': {'cycles': 2}}]
    cli('rig', '--file', base, '--spec', spec('cara_rig.json', e), '--save', base)
    pide = {'name': 'Cara', 'head': 'Cabeza', 'eyes': ['OjoI', 'OjoD'], 'highlights': ['BrilloI', 'BrilloD'], 'mouth': 'Sonrisa', 'brows': True,
            'play': [{'frame': 4, 'expression': 'scared', 'blend': 3}, {'frame': 16, 'expression': 'laugh', 'blend': 5},
                     {'frame': 28, 'expression': 'neutral', 'blend': 4}], 'blink': {'at': [40]},
            'look': [{'frame': 30, 'at': [3, 0, 1], 'blend': 0}, {'frame': 36, 'at': None, 'blend': 0}]}
    r = cli('face', '--file', base, '--spec', spec('cara.json', pide), '--save', con)
    check('cara: se arma con las piezas que ya había', r.get('ok') and r['eyes'] == 2 and r['objects'] == ['CaraOjos', 'CaraBoca']
          and not r.get('warnings'), r)
    if not r.get('ok'):
        return
    with ThreadPoolExecutor(3) as ex:
        m, antes, dos = (ex.submit(*t) for t in ((leer, con, 'cara.py', CARA), (leer, base, 'cara_antes.py', MALLAS + 'result = cajas(reposo())'),
                                                 (otra, con, pide)))
        m, antes, dos = m.result(), antes.result(), dos.result()
    ojo = antes.get('OjoI' if m.get('lado') == 1 else 'OjoD') or [9] * 6
    check('cara: nada se hunde en la piel, tampoco a mitad de un gesto', m.get('sobre', 0) > 5e-4, m.get('sobre'))
    alto = m.get('cierra') or [0] * 48
    check('cara: en neutral el ojo mide lo mismo que el original', cerca(alto[0], ojo[5] - ojo[2], 0.0015), [alto[0], ojo])
    check('cara: se asusta, ríe, parpadea y vuelve', alto[7] > 1.15 * alto[0] and alto[22] < 0.5 * alto[0] and cerca(alto[33], alto[0], 1e-4)
          and alto[39] < 0.35 * alto[0] and cerca(alto[-1], alto[0], 1e-4), [round(x / max(alto[0], 1e-9), 2) for x in alto])
    check('cara: mira hacia donde está la cosa, y vuelve al frente', m['ojos'][31][0] > m['ojos'][0][0] + 0.006
          and cerca(m['ojos'][36][0], m['ojos'][0][0], 1e-4), [m['ojos'][i] for i in (0, 31, 36)])
    check('cara: va con la cabeza al caminar', m['viaje'][0] - m['viaje'][-1] > 0.7, [m['viaje'][0], m['viaje'][-1]])
    check('cara: repetir no duplica nada, y queda en el mismo sitio', dos.get('n') == m['n'] and max(
        abs(a - b) for p, q in zip(m['ojos'], dos['ojos']) for a, b in zip(p, q)) < 1e-4, [m['n'], dos.get('n')])
    for ext in ('.glb', '.fbx'):
        p, otro = ruta('cara' + ext), ruta('cara_%s.blend' % ext[1:])
        cli('export', '--file', con, '--path', p, '--objects', 'EsqueletoBrizna')
        r = cli('import', '--file', otro, '--path', p)
        v = leer(otro, 'cara_%s.py' % ext[1:], """
result = {o.name.split('.')[0]: [sorted(k.name for k in o.data.shape_keys.key_blocks[1:]),
          bool(o.data.shape_keys.animation_data)] for o in bpy.data.objects if o.type == 'MESH' and o.data.shape_keys}
""")
        esta = v.get('CaraOjos') or [[], False]
        check('cara: el %s lleva las expresiones y su animación' % ext, r.get('ok') and {'scared', 'laugh', 'blink', 'look_left'} <= set(esta[0])
              and esta[1], [r.get('error'), v])
    # los dos ojos en un solo objeto, y sin nada más
    f = ruta('nico.blend')
    cli('build', '--file', f, '--spec', os.path.join(EJEMPLOS, 'nico.json'))
    r = cli('face', '--file', f, '--spec', spec('nico_cara.json', {'head': 'Cuerpo', 'eyes': 'Ojos', 'play': [{'frame': 1, 'expression': 'happy'}]}))
    check('cara: dos ojos en un solo objeto', r.get('ok') and r['eyes'] == 2 and r['objects'] == ['CaraCuerpoOjos'], r)
    f = ruta('pip.blend')
    cli('build', '--file', f, '--spec', os.path.join(EJEMPLOS, 'pip-farolero.json'))
    r = cli('face', '--file', f, '--spec', spec('pip_cara.json', {'head': 'Cabeza', 'eyes': ['OjoI', 'OjoD'], 'highlights': ['BrilloI', 'BrilloD'],
                                                                 'brows': True, 'play': [{'frame': 1, 'expression': 'sad', 'blend': 0}]}))
    check('cara: otro personaje, sin esqueleto', r.get('ok') and r['eyes'] == 2, r)
    r = cli('face', '--file', base, '--spec', spec('cara_mal.json', {'head': 'Cabeza', 'eyes': ['OjoX'], 'play': [{'frame': 1, 'expression': 'hapy'}]}))
    check('cara: un spec malo lo dice y no toca nada', not r['ok'] and r.get('sceneChanged') is False and '¿happy?' in r['error'], r)


def otra(con, pide):
    """Repetir `build` del personaje y `face`: la cara queda igual. Y si un ojo cambia de sitio, se avisa."""
    f = shutil.copy(con, ruta('cara2.blend'))
    r = cli('build', '--file', f, '--spec', FIGURA, '--save', f)
    check('cara: repetir build no la toca ni avisa', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    r = cli('build', '--file', f, '--spec', spec('cara_ojo.json', {'objects': [{'name': 'OjoI', 'scale': [1.5, 1, 1]}]}))
    check('cara: si cambia una pieza de la cara, avisa', '«OjoI»' in str(r.get('warnings')) and 'face' in str(r.get('warnings')), r)
    cli('face', '--file', f, '--spec', spec('cara2.json', pide), '--save', f)
    return leer(f, 'cara2.py', CARA)


AGARRA = MALLAS + """
from mathutils.bvhtree import BVHTree
def todo(n):
    o = bpy.data.objects[n]
    return np.vstack([puntos(x.name) for x in [o] + list(o.children_recursive) if x.type == 'MESH' and not x.hide_render])
r = {'n': [len(bpy.data.objects), len(bpy.data.actions), len(arm.data.bones), sum(len(o.constraints) for o in bpy.data.objects)]}
for n in %r:
    r[n] = []
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f)
    dg = bpy.context.evaluated_depsgraph_get()
    manos = {l: todo('Mano' + l) for l in 'ID'}
    for n in %r:
        p = todo(n)
        o, caras, k = bpy.data.objects[n], [], 0
        for x in [o] + list(o.children_recursive):
            caras += [[i + k for i in c.vertices] for c in x.data.polygons]
            k += len(x.data.vertices)
        t = BVHTree.FromPolygons(p.tolist(), caras)
        m = bpy.data.objects[n].evaluated_get(dg).matrix_world
        r[n].append([*m.translation, m.to_3x3().col[2].normalized().z, float(p[:, 2].min())] + [min(t.find_nearest(v)[3] for v in manos[l][::3]) for l in 'ID'])
result = r
"""


def manos():
    """`take` y `put`: el corto de la tapa, y una caja con las dos manos y un farol por el asa."""
    base = ruta('manos0.blend')
    cli('build', '--file', base, '--spec', FIGURA)
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(lambda f: f(base), (tapa, caja_y_farol)))


def en_brizna(n):
    return os.path.join(EJEMPLOS, 'brizna', n + '.json')


def llevada(v, a, b):
    """(lo más lejos que estuvo de cada mano, lo menos derecha, el salto más grande entre dos fotogramas) del a al b."""
    x = v[a - 1:b]
    return [max(y[5] for y in x), max(y[6] for y in x)], min(y[3] for y in x), max(
        sum((p - q) ** 2 for p, q in zip(y[:3], z[:3])) ** 0.5 for y, z in zip(x, x[1:]))


def tapa(base):
    f = shutil.copy(base, ruta('tapa.blend'))
    for n in ('corto-1-escenario', 'tapa-1-escenario'):
        cli('build', '--file', f, '--spec', en_brizna(n), '--save', f)
    r = cli('rig', '--file', f, '--spec', en_brizna('tapa-2-esqueleto'), '--save', f)
    c = (r.get('clips') or [{}])[-1]
    pasos = {p['clip']: p for p in c.get('steps') or []}
    check('manos: camina, toma la tapa, la lleva y cierra el balde', r.get('ok') and pasos['take Tapa']['grip'] == 'top'
          and c['footSlide'] == c['footMinZ'] == 0 and 'Tapa' not in r['unbound'], r.get('error') or c)
    if not pasos:
        return
    check('manos: nada choca, salvo el cuerpo consigo mismo al agacharse', all(a.startswith('clip «Tapar»: al agacharse') for a in r.get('warnings') or []),
          r.get('warnings'))
    r = cli('build', '--file', f, '--spec', en_brizna('tapa-3-animacion'), '--save', f)
    check('manos: animar lo demás después no avisa de nada', r.get('ok') and not r.get('warnings'), r)
    toma, deja = pasos['take Tapa']['takeFrame'], pasos['put Tapa']['putFrame']
    otro = shutil.copy(f, ruta('tapa2.blend'))
    with ThreadPoolExecutor(3) as ex:
        m, dos, suena, _ = [x.result() for x in [
            ex.submit(leer, f, 'agarra.py', AGARRA % (['Tapa'], ['Tapa'])), ex.submit(tapa_otra_vez, otro),
            ex.submit(cli, 'sound', '--file', f, '--path', ruta('tapa.wav'), '--spec', en_brizna('tapa-5-sonido')),
            ex.submit(tapa_exportada, f, toma, deja)]]
    v = m.get('Tapa') or [[9] * 7] * 400
    quieta = lambda x: max(abs(a - b) for p in x for a, b in zip(p[:3], x[0]))
    check('manos: antes de tomarla y después de dejarla está quieta en su sitio', quieta(v[:toma]) < 1e-5 and quieta(v[deja:]) < 1e-5
          and all(cerca(a, b, 1e-4) for a, b in zip(v[-1], pasos['put Tapa']['at'])) and cerca(v[-1][4], 0.23, 0.003), [v[0], v[-1]])
    lejos, derecha, salto = llevada(v, toma, deja)
    check('manos: la mano no la suelta, y va derecha y sin saltos', lejos[1] < 0.012 and derecha > 0.99999 and salto < 0.06, [lejos, derecha, salto])
    check('manos: repetir build y rig deja todo igual', dos.get('n') == m.get('n')
          and max(abs(a - b) for p, q in zip(v, dos.get('Tapa') or [[9] * 7]) for a, b in zip(p, q)) < 2e-4, [m.get('n'), dos.get('n')])
    golpe = [e for e in suena.get('events') or [] if e['object'] == 'Tapa']
    check('manos: al dejarla suena', len(golpe) == 1 and golpe[0]['frame'] == deja, suena.get('error') or golpe)


def tapa_otra_vez(f):
    """Todo de nuevo sobre el archivo hecho; y si después se mueve la tapa, avisa."""
    for n, cmd in (('corto-1-escenario', 'build'), ('tapa-1-escenario', 'build'), ('tapa-2-esqueleto', 'rig'), ('tapa-3-animacion', 'build')):
        cli(cmd, '--file', f, '--spec', en_brizna(n), '--save', f)
    r = cli('build', '--file', f, '--spec', spec('mueve.json', {'objects': [{'name': 'Tapa', 'location': [1.4, -0.35, 0]}]}))
    check('manos: si lo que va a tomar cambia de sitio, avisa', 'repite `rig`' in str(r.get('warnings')) and '«Tapa»' in str(r.get('warnings')), r)
    return leer(f, 'agarra2.py', AGARRA % (['Tapa'], ['Tapa']))


def tapa_exportada(f, toma, deja):
    """El personaje exportado lleva lo que toma, y en el archivo se mueve igual."""
    def uno(ext):
        p, otro = ruta('tapa' + ext), ruta('tapa_%s.blend' % ext[1:])
        cli('export', '--file', f, '--path', p, '--objects', 'EsqueletoBrizna')
        cli('import', '--file', otro, '--path', p)
        v = leer(otro, 'tapa_%s.py' % ext[1:], MALLAS + """
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
o = next(o for o in bpy.data.objects if o.name.split('.')[0] == 'Tapa')
a = next(a for a in bpy.data.actions if a.name in ('Tapar', 'Tapar_' + arm.name) or a.name.startswith(arm.name) and a.name.endswith('|Tapar'))
arm.animation_data.action = a
if hasattr(arm.animation_data, 'action_slot'):
    arm.animation_data.action_slot = next(x for x in a.slots if x.target_id_type == 'OBJECT')
result = {'tapa': [], 'hueso': []}
for f in %r:
    s.frame_set(f)
    result['tapa'].append(list(o.matrix_world.translation))
    result['hueso'].append(list((arm.matrix_world @ arm.pose.bones['lleva_Tapa'].matrix).translation))
""" % [toma - 5, (toma + deja) // 2, deja + 5])
        t = v.get('tapa') or [[0, 0, 0]] * 3
        check('manos: el %s lleva la tapa y se mueve con la toma' % ext, t[1][0] - t[0][0] > 0.2 and t[2][0] - t[1][0] > 0.2
              and all(cerca(a, b, 0.002) for p, q in zip(t, v['hueso']) for a, b in zip(p, q)), v)
    list(map(uno, ('.glb', '.fbx')))


def caja_y_farol(base):
    f = ruta('caja.blend')
    cli('build', '--file', base, '--spec', spec('cosas.json', {'objects': [
        {'name': 'Mesa', 'type': 'cube', 'size': [0.5, 0.4, 0.36], 'location': [1.0, -0.9, 0.18]},
        {'name': 'Caja', 'type': 'cube', 'size': [0.22, 0.18, 0.16], 'location': [0.2, -0.75, 0.08], 'rotation': [0, 0, 25]},
        {'name': 'Farol', 'type': 'cylinder', 'radius': 0.05, 'depth': 0.1, 'origin': 'bottom', 'location': [0.6, -1.6, 0]},
        {'name': 'Asa', 'type': 'torus', 'majorRadius': 0.04, 'minorRadius': 0.006, 'location': [0.6, -1.6, 0.13], 'rotation': [90, 0, 0],
         'parent': 'Farol'}]}), '--save', f)
    with open(ESQUELETO, encoding='utf-8') as x:
        e = json.load(x)
    va = lambda a: {'clip': 'Caminar', 'to': a}
    e['clips'] = [{'name': 'Caminar', 'walk': {}}, {'name': 'Mudanza', 'sequence': [
        va('Caja'), {'take': 'Caja'}, va('Mesa'), {'put': 'Caja', 'at': 'Mesa'}, va('Farol'), {'take': 'Farol', 'hand': 'L', 'handle': [0, 0, 0.17]},
        {'clip': 'Caminar', 'cycles': 1, 'direction': [-1, 0]}]}]
    e['active'] = 'Mudanza'
    r = cli('rig', '--file', f, '--spec', spec('mudanza.json', e), '--save', f)
    pasos = {p['clip']: p for p in (r.get('clips') or [{}])[-1].get('steps') or []}
    check('manos: la caja va con las dos y el farol con la que se pide', r.get('ok') and pasos['take Caja']['hands'] == ['L', 'R']
          and pasos['take Farol']['hands'] == ['L'], r.get('error') or pasos)
    if not pasos:
        return
    pasos_en_orden = r['clips'][-1]['steps']
    check('manos: ninguna de las dos cosas atraviesa nada', not [c for c in r['clips'][-1]['collisions'] if {'Caja', 'Farol', 'Asa'} & {c['object'], c['into']}
                                                                 and c['depth'] > 0.012], r['clips'][-1]['collisions'])
    m = leer(f, 'agarra3.py', AGARRA % (['Caja', 'Farol'], ['Caja', 'Farol']))
    lejos, derecha, salto = llevada(m['Caja'], pasos['take Caja']['takeFrame'], pasos['put Caja']['putFrame'])
    check('manos: las dos manos tocan la caja en todo el camino, y queda sobre la mesa', max(lejos) < 0.012 and derecha > 0.99999 and salto < 0.06
          and cerca(m['Caja'][-1][4], 0.36, 1e-4), [lejos, derecha, salto, m['Caja'][-1]])
    lejos, _, _ = llevada(m['Farol'], pasos['take Farol']['takeFrame'], len(m['Farol']))
    check('manos: el farol cuelga del asa y se va con el personaje', lejos[0] < 0.012 and m['Farol'][-1][4] > 0.2, [lejos, m['Farol'][-1]])
    cae = lambda despues: spec('cae.json', {'animation': [{'object': 'Caja', 'property': 'location', 'axis': 'z', 'motion': {
        'kind': 'fall', 'height': 1, 'bounce': 0.2, 'delay': despues}}]})
    r = cli('build', '--file', f, '--spec', cae(60))
    check('manos: si todavía está cayendo cuando la toma, avisa', 'que termine antes' in str(r.get('warnings')), r)
    r = cli('build', '--file', f, '--spec', cae(0.2), '--save', f)
    v = leer(f, 'cae.py', AGARRA % (['Caja'], ['Caja'])).get('Caja') or [[9] * 7]
    check('manos: puede caer antes de que la tome, y después va con él', r.get('ok') and not r.get('warnings') and v[0][2] > 0.9
          and max(abs(a - b) for p, q in zip(v[pasos['take Caja']['takeFrame'] - 1:], m['Caja'][pasos['take Caja']['takeFrame'] - 1:])
                  for a, b in zip(p, q)) < 1e-4, [r, v[0]])
    r = cli('rig', '--file', f, '--spec', ruta('mudanza.json'))
    check('manos: repetir rig con la caja animada la busca donde termina', [p.get('takeFrame') for p in (r.get('clips') or [{}])[-1].get('steps') or []]
          == [p.get('takeFrame') for p in pasos_en_orden], r.get('error') or r)
    e['clips'][1]['sequence'] = [{'take': 'Farol'}]
    r = cli('rig', '--file', f, '--spec', spec('lejos.json', e))
    check('manos: si está lejos lo dice y no toca nada', not r['ok'] and r.get('sceneChanged') is False and '"to": "Farol"' in r['error'], r)


PLANOS = MALLAS + """
from bpy_extras.object_utils import world_to_camera_view as ve
marcas = sorted((m for m in s.timeline_markers if m.camera), key=lambda m: m.frame)
r = {'cortes': [[m.frame, m.camera.name] for m in marcas], 'fuera': [], 'ojo': [], 'alto': [], 'camara': s.camera.name,
     'n': [len(bpy.data.objects), len(bpy.data.cameras), len(bpy.data.actions), len(marcas)]}
for f in range(s.frame_start, s.frame_end + 1):
    s.frame_set(f)
    cam = [m for m in marcas if m.frame <= f][-1].camera if marcas else s.camera
    q = [ve(s, cam, Vector(p)) for n in ('Cabeza', 'BotaI', 'BotaD') for p in puntos(n)[::9]]
    r['fuera'].append(sum(not (0 <= p.x <= 1 and 0 <= p.y <= 1 and p.z > 0) for p in q) / len(q))
    r['alto'].append(max(p.y for p in q) - min(p.y for p in q))
    r['ojo'].append(list(cam.matrix_world.translation))
result = r
"""


def planos():
    """`shots`: cámaras y cortes medidos con la cámara de Blender, y el MP4 de `render`."""
    base = ruta('planos0.blend')
    cli('build', '--file', base, '--spec', FIGURA)
    cli('build', '--file', base, '--spec', spec('cuarto.json', {'scene': {'fps': 24, 'resolution': [640, 360]}, 'objects': [
        {'name': 'Fondo', 'type': 'cube', 'size': [8, 0.1, 3], 'location': [0, 1.2, 1.5]},
        {'name': 'Columna', 'type': 'cylinder', 'radius': 0.25, 'depth': 3, 'location': [-1.1, -1.9, 1.5]},
        {'name': 'Ojo', 'type': 'camera', 'location': [0.4, -5, 1], 'lookAt': [0.4, 0, 0.6], 'active': True}]}), '--save', base)
    with open(ESQUELETO, encoding='utf-8') as x:
        e = json.load(x)
    e['clips'] = [{'name': 'Caminar', 'walk': {'cycles': 3, 'direction': [1, -0.2]}}]
    e['active'] = 'Caminar'
    cli('rig', '--file', base, '--spec', spec('planos_rig.json', e), '--save', base)
    quien = {'of': 'EsqueletoBrizna'}
    pide = {'shots': [dict(quien, **{'from': 1, 'size': 'wide'}), dict(quien, **{'from': 25, 'size': 'full', 'move': 'follow'}),
                      dict(quien, **{'from': 49, 'size': 'full', 'angle': -75, 'move': 'pan', 'push': 0.2})]}
    f = ruta('planos1.blend')
    r = cli('shots', '--file', base, '--spec', spec('planos.json', pide), '--save', f, '--sheet', ruta('hoja.png'))
    hechos = r.get('shots') or []
    check('planos: pone tres, y lo que se quiere ver se ve entero', r.get('ok') and not r.get('warnings') and len(hechos) == 3
          and all(x['visible'] > 0.9 and x['inFrame'] == 1 for x in hechos) and hechos[0]['lens'] == 35, r)
    if len(hechos) != 3:
        return
    check('planos: la hoja trae tres momentos de cada uno', png(ruta('hoja.png')) and png(ruta('hoja.png'))[0] > 1100, png(ruta('hoja.png')))
    otro = shutil.copy(f, ruta('planos2.blend'))
    with ThreadPoolExecutor(3) as ex:
        m, dos, _ = [x.result() for x in (ex.submit(leer, f, 'planos.py', PLANOS), ex.submit(planos_otra_vez, otro, base), ex.submit(pelicula, f))]
    check('planos: los cortes son marcas con cámara, en su fotograma', [c[0] for c in m.get('cortes') or []] == [1, 25, 49], m.get('cortes'))
    check('planos: en todos los fotogramas está dentro de la imagen', max(m['fuera']) == 0, [i + 1 for i, x in enumerate(m['fuera']) if x])
    check('planos: el general lo muestra más chico que el entero', max(m['alto'][:24]) < 0.8 * min(m['alto'][24:48]) and min(m['alto'][24:48]) > 0.6,
          [m['alto'][0], m['alto'][30]])
    ojo = m['ojo']
    pasos = [ojo[i + 1][0] - ojo[i][0] for i in range(24, 47)]
    check('planos: quieto, siguiéndolo y girando en el lugar', ojo[0] == ojo[23] and min(pasos) > 0.01 and max(pasos) - min(pasos) < 0.006
          and max(abs(a - b) for a, b in zip(ojo[48], ojo[71])) > 0.05, [ojo[0], ojo[23], pasos])
    check('planos: repetir no duplica nada', dos.get('n') == m['n'] and dos.get('ojo') == ojo, [m['n'], dos.get('n')])


def planos_otra_vez(f, base):
    cli('shots', '--file', f, '--spec', ruta('planos.json'), '--save', f)
    v = leer(f, 'planos2.py', PLANOS)
    g = ruta('planos3.blend')
    r = cli('shots', '--file', f, '--spec', spec('sin.json', {'shots': []}), '--save', g)
    w = leer(g, 'planos3.py', PLANOS)
    check('planos: sin planos vuelve la cámara de antes', r.get('ok') and w.get('camara') == 'Ojo' and w['n'][3] == 0 and w['n'][1] == v['n'][1] - 3, [r, w.get('n')])
    lados = {'shots': [{'from': 1, 'of': 'EsqueletoBrizna', 'angle': 45}, {'from': 25, 'of': 'EsqueletoBrizna', 'angle': -45},
                       {'from': 49, 'of': 'EsqueletoBrizna', 'angle': -50}]}
    r = cli('shots', '--file', base, '--spec', spec('lados.json', lados))
    avisos = ' '.join(r.get('warnings') or [])
    check('planos: avisa si se cruza la línea y si el corte es un salto', 'del plano 1 al 2: cruza la línea' in avisos
          and 'del plano 2 al 3: casi el mismo encuadre' in avisos, r)
    # desde el ángulo exacto que se pide, la columna queda en medio; si no se pide, busca otro
    detras = {'shots': [{'from': 1, 'of': 'EsqueletoBrizna', 'angle': -109, 'size': 'full', 'lens': 85}]}
    r = cli('shots', '--file', base, '--spec', spec('detras.json', detras))
    check('planos: si algo lo tapa lo dice', any('«Columna» tapa' in a for a in r.get('warnings') or []), r)
    r = cli('shots', '--file', base, '--spec', spec('mal_plano.json', {'shots': [{'from': 1, 'of': 'EsqueletoBrisna', 'size': 'hug'}]}))
    check('planos: un spec malo lo dice y no toca nada', not r['ok'] and r.get('sceneChanged') is False and '¿EsqueletoBrizna?' in r['error']
          and 'size es' in r['error'], r)
    return v


def pelicula(f):
    """El MP4: los fotogramas con el corte en su sitio, el sonido, y retomar."""
    v, suena = ruta('peli.mp4'), spec('peli_suena.json', {'tracks': [{'object': 'EsqueletoBrizna', 'sound': 'step'}]})
    orden = ('render', '--file', f, '--path', v, '--frames', '19-30', '--engine', 'workbench', '--percentage', '50')
    r = cli(*orden, '--sound', suena)
    x = r.get('video') or {}
    check('película: sale el MP4 entero y con su sonido', r.get('ok') and x.get('frames') == 12 and x['size'] == [320, 180] and x['sound']
          and x['seconds'] == 0.5 and len(r['soundEvents']) >= 1 and os.path.getsize(v) > 5000, r)
    t = leer(f, 'peli.py', """
import numpy as np
def foto(im):
    px = np.empty(len(im.pixels), np.float32)
    im.pixels.foreach_get(px)
    return px.reshape(180, 320, -1)[..., :3]
pngs = [foto(bpy.data.images.load(%r %% i)) for i in range(19, 31)]
c = bpy.data.images.load(%r)
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 320, 180, 100
sc.render.image_settings.file_format = 'PNG'
sc.view_settings.view_transform = 'Standard'
sc.timeline_markers.clear()
se = sc.sequence_editor_create()
m = (se.strips if hasattr(se, 'strips') else se.sequences).new_movie('m', %r, 1, 1)
dif = []
for i in (1, 6, 7, 12):
    sc.frame_set(i)
    sc.render.filepath = %r
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(%r, check_existing=False)
    dif.append(float(abs(foto(im) - pngs[i - 1]).mean()))
result = {'dif': dif, 'corte': [float(abs(a - b).mean()) for a, b in zip(pngs, pngs[1:])], 'dura': m.frame_final_duration}
""" % (os.path.join(ruta('peli_fotogramas'), 'f_%04d.png'), v, v, ruta('peli_x.png'), ruta('peli_x.png')))
    d = t.get('corte') or [0] * 11
    check('película: corta en el fotograma 25, y el video se ve igual que los fotogramas', d.index(max(d)) == 5 and max(d) > 3 * sorted(d)[-2]
          and max(t.get('dif') or [9]) < 0.02 and t.get('dura') == 12, t)
    r = cli(*orden, '--resume')
    check('película: retomar rehace el video sin volver a dibujar', r.get('ok') and r['rendered'] == 0 and r['kept'] == 12 and r['video']['sound'] is False, r)
    r = cli('render', '--file', f, '--path', ruta('impar.mp4'), '--resolution', '321x181', '--engine', 'workbench')
    check('película: un tamaño impar se dice antes de dibujar', not r['ok'] and 'pares' in r['error'], r)
    r = cli('render', '--file', f, '--path', ruta('una.png'), '--frame', '40', '--preview', '--percentage', '20')
    q = cli('render', '--file', f, '--path', ruta('ojo.png'), '--frame', '40', '--preview', '--percentage', '20', '--camera', 'Ojo')
    check('planos: un fotograma suelto usa la cámara de su plano, y -Camera manda', r.get('camera') == 'Plano 2' and q.get('camera') == 'Ojo', [r, q])


correr((ejemplo, casos, caras, manos, planos))

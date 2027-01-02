"""
Prueba de integración de los comandos que smoke.py no toca (check, contour, fit, walk, render, scene, info,
save) y de los tipos de objeto sin ejemplo, con Blender sin interfaz. Cada grupo parte de una escena de
medidas conocidas y va en su propio Blender, varios a la vez.

    python tests/integration/comandos.py [carpeta_de_trabajo [grupo,grupo...]]
"""
import array
import glob
import math
import os
import statistics
import wave

from comun import CLI, EJEMPLOS, check, cli, correr, png, resultados, ruta, script, spec


def cerca(a, b, tol=0.002):
    return a is not None and abs(a - b) <= tol


MEDIR = '''
import bmesh
result = {}
for o in bpy.data.objects:
    if o.type != 'MESH':
        continue
    bm = bmesh.new(); bm.from_mesh(o.data)
    zs = [(o.matrix_world @ v.co).z for v in o.data.vertices]
    result[o.name] = {'v': len(bm.verts), 'f': len(bm.faces), 'vol': bm.calc_volume(signed=True),
                      'dim': list(o.dimensions), 'zmin': min(zs), 'zmax': max(zs)}
    bm.free()
'''


def tipos():
    s = spec('tipos.json', {'objects': [
        {'name': 'Rejilla', 'type': 'grid', 'size': [2, 3], 'xSegments': 4, 'ySegments': 5},
        {'name': 'Esfera', 'type': 'uv_sphere', 'radius': 0.5, 'segments': 64, 'rings': 32},
        {'name': 'Ico', 'type': 'ico_sphere', 'radius': 0.5, 'subdivisions': 4},
        {'name': 'Cono', 'type': 'cone', 'radius': 0.3, 'depth': 1, 'segments': 64, 'origin': 'bottom'},
        {'name': 'Aro', 'type': 'circle', 'radius': 0.4, 'segments': 24},
        {'name': 'Disco', 'type': 'circle', 'radius': 0.4, 'segments': 24, 'fill': True},
        {'name': 'Mona', 'type': 'monkey'},
        # las dos últimas caras, al revés a propósito: se tienen que orientar solas
        {'name': 'Tetra', 'type': 'mesh', 'vertices': [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
         'faces': [[0, 2, 1], [0, 1, 3], [1, 3, 2], [0, 2, 3]]},
        {'name': 'Ala', 'type': 'membrane', 'root': [0, 0, 1], 'tip': [1, 0, 1.5],
         'fingers': [[1.2, 0, 1], [0.8, 0, 0.6], [0.3, 0, 0.5]], 'thickness': 0.01, 'bones': 0.02},
        {'name': 'Cola', 'type': 'tube', 'curve': [[0, 0, 0], [0.5, 0, 0], [1, 0, 1]], 'steps': 8, 'radius': 0.05}]})
    r = cli('build', '--file', ruta('tipos.blend'), '--spec', s, '--save', ruta('tipos.blend'))
    check('tipos: construye los que no tienen ejemplo, sin avisos', r.get('ok') and not r.get('warnings'),
          r.get('error') or r.get('warnings'))
    m = cli('exec', '--file', ruta('tipos.blend'), '--script', script('medir.py', MEDIR)).get('result') or {}

    def pieza(nombre, prueba):
        try:
            bien = bool(prueba(m[nombre]))
        except (KeyError, TypeError):
            bien = False
        check('tipos: ' + nombre, bien, m.get(nombre))
    esfera = 4 / 3 * math.pi * 0.5 ** 3
    pieza('Rejilla', lambda d: d['v'] == 30 and d['f'] == 20 and cerca(d['dim'][0], 2) and cerca(d['dim'][1], 3))
    pieza('Esfera', lambda d: cerca(d['dim'][2], 1) and cerca(d['vol'], esfera, 0.01))
    pieza('Ico', lambda d: cerca(d['dim'][2], 1, 0.01) and cerca(d['vol'], esfera, 0.02))
    pieza('Cono', lambda d: cerca(d['vol'], math.pi * 0.09 / 3, 0.002) and cerca(d['zmin'], 0) and cerca(d['zmax'], 1))
    pieza('Aro', lambda d: d['v'] == 24 and d['f'] == 0)
    pieza('Disco', lambda d: d['v'] == 24 and d['f'] == 1)
    pieza('Mona', lambda d: d['v'] > 400)
    pieza('Tetra', lambda d: cerca(d['vol'], 1 / 6, 1e-4))
    pieza('Ala', lambda d: cerca(d['dim'][0], 1.2, 0.05) and d['vol'] > 0)
    antes = (m.get('Cola') or {}).get('v')
    s = spec('cola.json', {'objects': [{'name': 'Cola', 'type': 'tube', 'steps': 20, 'radius': 0.05,
                                        'curve': [[0, 0, 0], [0.5, 0, 0], [1, 0, 1]]}]})
    cli('build', '--file', ruta('tipos.blend'), '--spec', s, '--save', ruta('tipos2.blend'))
    m = cli('exec', '--file', ruta('tipos2.blend'), '--script', ruta('medir.py')).get('result') or {}
    despues = (m.get('Cola') or {}).get('v')
    check('tipos: cambiar steps rehace el tubo', antes and despues and despues > antes, [antes, despues])


def armado():
    s = spec('armado.json', {'objects': [
        {'name': 'Caja', 'type': 'cube', 'size': 1, 'origin': 'bottom'},
        {'name': 'Tapa', 'type': 'cube', 'size': [0.5, 0.5, 0.1], 'location': [0, 0, 1.05]},
        {'name': 'Flota', 'type': 'cube', 'size': 0.2, 'location': [2, 0, 2]},
        {'name': 'Adentro', 'type': 'cube', 'size': 0.2, 'location': [0, 0, 0.5]},
        {'name': 'Cruza', 'type': 'cube', 'size': 0.4, 'location': [0.5, 0, 0.5]},
        # abierto por arriba: lo que está en el hueco se ve, así que no está enterrado
        {'name': 'Vaso', 'type': 'lathe', 'profile': [[0, 0], [0.5, 0], [0.5, 1], [0.45, 1], [0.45, 0.05], [0, 0.05]],
         'location': [-3, 0, 0]},
        {'name': 'Hielo', 'type': 'cube', 'size': 0.2, 'location': [-3, 0, 0.5]},
        # sin grosor: la fruta de un cuenco se ve; la correa bajo un abrigo abierto por abajo y por el cuello, no
        {'name': 'Cuenco', 'type': 'lathe', 'profile': [[0, 0], [0.5, 0], [1, 0.1], [1.2, 0.5]], 'cap': False,
         'location': [-8, 0, 0]},
        {'name': 'Fruta', 'type': 'cube', 'size': 0.2, 'origin': 'bottom', 'location': [-8, 0, 0.002]},
        {'name': 'Abrigo', 'type': 'lathe', 'profile': [[0.5, 0], [0.3, 1], [0.1, 1.2]], 'cap': False,
         'location': [-12, 0, 0]},
        {'name': 'Correa', 'type': 'torus', 'majorRadius': 0.3, 'minorRadius': 0.03, 'location': [-12, 0, 0.5]},
        {'name': 'Oculta', 'type': 'cube', 'size': 0.2, 'location': [3, 0, 3], 'hideRender': True}]})
    r = cli('build', '--file', ruta('armado.blend'), '--spec', s, '--save', ruta('armado.blend'))
    check('check: escena de prueba', r.get('ok'), r.get('error'))
    r = cli('check', '--file', ruta('armado.blend'))
    check('check: encuentra las piezas que flotan y solo esas', [f['object'] for f in r.get('floating', [])] == ['Flota', 'Hielo'], r)
    check('check: encuentra las piezas encerradas en otra, no lo que se ve dentro de un cuenco',
          {(b['object'], b['inside']) for b in r.get('buried', [])} == {('Adentro', 'Caja'), ('Correa', 'Abrigo')}, r)
    check('check: encuentra las que se cruzan',
          [{c['a'], c['b']} for c in r.get('intersecting', [])] == [{'Caja', 'Cruza'}], r)
    r = cli('check', '--file', ruta('armado.blend'), '--objects', 'Tapa')
    check('check: con --objects solo habla de esas', r.get('ok') and not r['floating'] and not r['buried']
          and not r['intersecting'], r)


def contornos():
    def uno(nombre, imagen, *args):
        p = ruta('contorno_%s.png' % nombre)
        img = os.path.join(EJEMPLOS, imagen)
        r = cli('contour', '--image', img, '--preview', p, *args)
        check('contour %s: vista previa del tamaño de la imagen' % nombre, r.get('ok') and png(p) == png(img),
              r.get('error') or [png(p), png(img)])
        return r
    r = uno('engrane', os.path.join('siluetas', 'engrane.png'), '--height', 0.1, '--coefficients')
    lazos = r.get('loops') or []
    check('contour engrane: tiene contorno y agujero', len(lazos) >= 2 and all(l.get('method') for l in lazos), lazos)
    r = uno('jarron', os.path.join('siluetas', 'jarron.png'), '--lathe', '--height', 0.3)
    zs = [z for _, z in r.get('profile') or [[0, 0]]]
    check('contour jarrón: el perfil mide lo pedido', cerca(max(zs) - min(zs), 0.3, 0.003), [min(zs), max(zs)])
    r = uno('lumo', os.path.join('lumo', 'frente.png'), '--strokes')
    check('contour lumo: encuentra las partes finas', len(r.get('strokes') or []) >= 4, r.get('strokes'))
    r = cli('contour', '--image', ruta('no-existe.png'))
    check('contour: una imagen que falta da un error claro', not r.get('ok') and 'no-existe.png' in r.get('error', ''), r)


def ajuste():
    def figura(ancho, z):
        return {'materials': [{'name': 'Gris', 'color': '#808080'}], 'objects': [
            {'name': 'Cuerpo', 'type': 'cube', 'size': [1, 0.6, 1.2], 'location': [0, 0, 0.6], 'material': 'Gris'},
            {'name': 'Cabeza', 'type': 'uv_sphere', 'radius': 0.4, 'location': [0, 0, z], 'scale': [ancho, 1, 1],
             'material': 'Gris'}]}
    cli('build', '--file', ruta('ref.blend'), '--spec', spec('ref.json', figura(1.0, 1.5)), '--save', ruta('ref.blend'))
    r = cli('render', '--file', ruta('ref.blend'), '--path', ruta('ref.png'), '--view', 'front', '--engine', 'workbench',
            '--resolution', '400x400', '--transparent')
    check('fit: render de referencia', png(ruta('ref.png')) == (400, 400), r.get('error'))
    mal = spec('mal.json', figura(1.45, 1.65))
    cli('build', '--file', ruta('mal.blend'), '--spec', mal, '--save', ruta('mal.blend'))
    partes = spec('partes.json', [{'name': 'Cabeza', 'params': 'sx z'}])
    r = cli('fit', '--file', ruta('mal.blend'), '--reference', ruta('ref.png'), '--view', 'front', '--parts', partes,
            '--budget', 120, '--save', ruta('bien.blend'))
    cab = (r.get('parts') or {}).get('Cabeza') or {}
    check('fit: mejora la silueta', r.get('ok') and r['iouEnd'] > r['iouStart'] + 0.02 and r['iouEnd'] > 0.97,
          r.get('error') or [r.get('iouStart'), r.get('iouEnd')])
    check('fit: recupera el ancho y la altura de verdad', cab and cerca(cab['scale'][0], 1.0, 0.06)
          and cerca(cab['location'][2], 1.5, 0.04), cab)
    import json
    r = cli('build', '--file', ruta('parche.blend'), '--spec', mal, '--patch', script('fit.json', json.dumps(r)),
            '--save', ruta('parche.blend'))
    r = cli('exec', '--file', ruta('parche.blend'), '--script',
            script('leer_cabeza.py', "o = bpy.data.objects['Cabeza']\nresult = [o.scale.x, o.location.z]"))
    check('fit: build --patch aplica el resultado', cab and cerca(r['result'][0], cab['scale'][0])
          and cerca(r['result'][1], cab['location'][2]), r)


def caminata():
    s = spec('robot.json', {'objects': [
        {'name': 'PieI', 'type': 'cube', 'size': [0.12, 0.25, 0.06], 'location': [-0.1, -0.03, 0.03]},
        {'name': 'PieD', 'type': 'cube', 'size': [0.12, 0.25, 0.06], 'location': [0.1, -0.03, 0.03]},
        {'name': 'PiernaI', 'type': 'cube', 'size': [0.08, 0.08, 0.3], 'location': [-0.1, 0, 0.2]},
        {'name': 'PiernaD', 'type': 'cube', 'size': [0.08, 0.08, 0.3], 'location': [0.1, 0, 0.2]},
        {'name': 'Torso', 'type': 'cube', 'size': [0.4, 0.2, 0.4], 'location': [0, 0, 0.55]},
        {'name': 'Cabeza', 'type': 'cube', 'size': 0.2, 'location': [0, 0, 0.85]}]})
    cli('build', '--file', ruta('robot.blend'), '--spec', s, '--save', ruta('robot.blend'))
    w = spec('caminata.json', {'cycle': 16, 'cycles': 2, 'angle': 20, 'lift': 0.03, 'legs': [
        {'pivot': [-0.1, 0, 0.35], 'parts': ['PieI', 'PiernaI'], 'foot': 'PieI'},
        {'pivot': [0.1, 0, 0.35], 'parts': ['PieD', 'PiernaD'], 'foot': 'PieD'}],
        'body': {'pivot': [0, 0, 0.35], 'parts': ['Torso']}, 'head': {'pivot': [0, 0, 0.75], 'parts': ['Cabeza']}})
    r = cli('walk', '--file', ruta('robot.blend'), '--spec', w, '--save', ruta('camina.blend'))
    check('walk: arma el ciclo pedido', r.get('ok') and r.get('frames') == [1, 32] and cerca(r.get('footMinZ'), 0),
          r.get('error') or r)
    m = cli('exec', '--file', ruta('camina.blend'), '--script', script('paso.py', '''
s = bpy.context.scene
pies = [bpy.data.objects[n] for n in ('PieI', 'PieD')]
suelo, y, giro = [], [], []
for f in range(1, 33):
    s.frame_set(f)
    suelo.append(min((p.matrix_world @ v.co).z for p in pies for v in p.data.vertices))
    y.append(bpy.data.objects['Torso'].matrix_world.translation.y)
    giro.append([round(a, 4) for o in bpy.data.objects if o.name.startswith('bs_walk_') and o.name != 'bs_walk_raiz'
                 for a in o.rotation_euler])
result = {'min': min(suelo), 'max': max(suelo), 'avance': (y[0] - y[16]) , 'ciclo': giro[0] == giro[16],
          'mueve': giro[0] != giro[4]}
''')).get('result') or {}
    check('walk: el pie de apoyo pisa el suelo en todos los fotogramas', cerca(m.get('min'), 0) and cerca(m.get('max'), 0), m)
    check('walk: el ciclo se repite y avanza lo que dice', m.get('ciclo') and m.get('mueve')
          and cerca(m.get('avance'), (r.get('distance') or 0) / 2, 0.02), [m, r.get('distance')])
    r = cli('walk', '--file', ruta('robot.blend'), '--spec',
            spec('sin_pieza.json', {'legs': [{'pivot': [0, 0, 0], 'parts': ['NoEsta']}]}))
    check('walk: una pieza que falta da un error con su nombre', not r.get('ok') and 'NoEsta' in r.get('error', ''), r)


def choques():
    """check --animation: una bola de 0.4 cruza una caja de 1 m, en una recta con medidas conocidas."""
    f = ruta('choques.blend')
    bola = [{'frame': 1, 'value': [-1, 0, 0.5]}, {'frame': 41, 'value': [1, 0, 0.5]}]        # 5 cm por fotograma
    r = cli('build', '--file', f, '--spec', spec('choques.json', {
        'scene': {'frames': [1, 41]}, 'objects': [
            {'name': 'Piso', 'type': 'cylinder', 'radius': 20, 'depth': 0.1, 'location': [0, 0, -0.05]},
            {'name': 'Caja', 'type': 'cube', 'size': 1, 'location': [0, 0, 0.5]},
            {'name': 'Guardada', 'type': 'cube', 'size': 0.1, 'location': [0, 0.4, 0.9]},
            {'name': 'Lejos', 'type': 'cube', 'size': 0.3, 'location': [0, 1.5, 0.5]},
            {'name': 'Bola', 'type': 'uv_sphere', 'radius': 0.2, 'location': [-1, 0, 0.5]},
            {'name': 'Antena', 'type': 'cylinder', 'radius': 0.02, 'depth': 0.2, 'location': [-1, 0, 0.75], 'parent': 'Bola'}],
        'animation': [{'object': 'Bola', 'property': 'location', 'keys': bola, 'interpolation': 'linear'}]}), '--save', f)
    check('check --animation: escena de prueba', r.get('ok'), r.get('error'))
    r = cli('check', '--file', f, '--animation')
    c = r.get('collisions') or []
    check('check --animation: solo la bola con la caja, sin lo que va con ella ni lo que ya estaba dentro',
          [(x['object'], x['into'], x['joined']) for x in c] == [('Bola', 'Caja', False)], r.get('error') or c)
    # entra cuando su frente pasa de -0.5 (x = -0.7, fotograma 7) y sale por el otro lado en el 35. Lo más hondo
    # es 0.5: cuando un polo de la bola pasa por el centro de la caja (x = ±0.2, fotogramas 17 y 25)
    check('check --animation: dice los fotogramas y la hondura', c and len(c[0]['frames']) == 1 and c[0]['frames'][0][0] in (7, 8)
          and c[0]['frames'][0][1] in (34, 35) and 0.46 < c[0]['depth'] <= 0.5 and min(abs(c[0]['worst'] - 17), abs(c[0]['worst'] - 25)) <= 1, c)
    r = cli('check', '--file', f, '--animation', '--frames', '1-6')
    check('check --animation --frames: antes de llegar no hay choque', r.get('ok') and r['moves'] and r['collisions'] == [], r)


def suena(f, mov):
    """El sonido del ejemplo de caídas: cada golpe suena cuando ocurre, y del lado en que se ve."""
    wav, pide = ruta('caidas.wav'), lambda *p: spec('suena%d.json' % len(resultados), {'room': 'none', 'tracks': list(p)})
    r = cli('sound', '--file', f, '--path', wav, '--spec', pide({'object': 'Pelota', 'sound': 'wood'}, {'object': 'Libro', 'sound': 'cloth'},
                                                               {'object': 'Taza', 'sound': 'ceramic', 'at': [100]}))
    ev = {n: [e for e in r.get('events') or [] if e['object'] == n] for n in ('Pelota', 'Libro', 'Taza')}
    golpes = mov['Pelota', 'location[z]']['hits']
    check('sonido: suena en los golpes que dio build, más bajo cuanto más suaves', r.get('ok') and not r.get('warnings')
          and [e['frame'] for e in ev['Pelota']][:len(golpes)] == [round(h[0], 2) for h in golpes[:len(ev['Pelota'])]]
          and ev['Pelota'][0]['db'] > ev['Pelota'][-1]['db'] and ev['Libro'][0]['maxSpeed'] > 0.9, r)
    x = leer_wav(wav)
    cae = int((golpes[0][0] - 1) / 30 * 48000)
    check('sonido: el archivo dura lo que la animación, y antes del primer golpe está casi callado', len(x) == 120 * 1600
          and r['seconds'] == 4 and max(x[cae:cae + 960]) > 3 * max(x[:cae - 48]) and abs(max(x) - 10 ** (-1 / 20)) < 0.01, [len(x), r.get('seconds')])
    lados = cli('exec', '--file', f, '--script', script('lados.py', '''
from bpy_extras.object_utils import world_to_camera_view as ve
s = bpy.context.scene
s.frame_set(100)
result = ve(s, s.camera, bpy.data.objects['Taza'].matrix_world.translation).x - 0.5
''')).get('result', 0)
    check('sonido: viene del lado en que se ve', ev['Taza'] and abs(lados) > 0.05 and ev['Taza'][0]['pan'] * lados > 0, [lados, ev['Taza']])
    r = cli('sound', '--file', f, '--path', ruta('no.wav'), '--spec', pide({'object': 'Mesa', 'sound': 'wood'}))
    check('sonido: lo que no golpea lo dice, y no deja archivo', not r['ok'] and 'no golpea nada' in r['error'] and not os.path.exists(ruta('no.wav')), r)


def leer_wav(p):
    """El lado más fuerte de cada muestra, de 0 a 1."""
    with wave.open(p) as w:
        v = array.array('h', w.readframes(w.getnframes()))
    return [max(abs(a), abs(b)) / 32767 for a, b in zip(v[::2], v[1::2])]


def caidas():
    """El ejemplo de caídas, medido en las mallas: nada atraviesa la mesa, todo termina en su sitio, y la curva toca
    el piso en el instante del golpe."""
    f = ruta('caidas.blend')
    r = cli('build', '--file', f, '--spec', os.path.join(EJEMPLOS, 'caidas.json'), '--save', f)
    mov = {(m['object'], m['channel']): m for m in r.get('motions') or []}
    pelota = mov.get(('Pelota', 'location[z]'), {}).get('hits') or [[0, 0]]
    tarda = math.sqrt(2 * 0.45 / 9.81)
    check('caídas: el ejemplo se arma sin avisos y da el fotograma y la fuerza del golpe', r.get('ok') and not r.get('warnings')
          and cerca(pelota[0][0], 1 + 30 * tarda, 0.01) and cerca(pelota[0][1], 9.81 * tarda, 0.001), [r.get('error'), r.get('warnings'), pelota])
    m = cli('exec', '--file', f, '--script', script('caidas.py', '''
import numpy as np
s, r = bpy.context.scene, {}
def bajo(n):
    e = bpy.data.objects[n].evaluated_get(bpy.context.evaluated_depsgraph_get())
    return min((e.matrix_world @ v.co).z for v in e.data.vertices)
ps = {n: [] for n in ('Pelota', 'Plato', 'Tapa')}
giro, libro = [], []
for f in range(1, 121):
    s.frame_set(f)
    for n in ps:
        ps[n].append(bajo(n))
    giro.append(bpy.data.objects['Taza'].rotation_euler.x)
    libro.append(bpy.data.objects['Libro'].matrix_world.translation.y)
ps['Tapa'] = ps['Tapa'][53:]              # abierta, su canto queda detrás del cofre; cerrada no se hunde en él
r['min'], r['fin'] = {n: min(v) for n, v in ps.items()}, {n: v[-1] for n, v in ps.items()}
r['taza'] = [max(map(abs, giro[:53])), max(map(abs, giro[53:])), abs(giro[-1])]
r['libro'] = [libro[0], libro[-1]]
s.frame_set(int(%r), subframe=%r)
r['golpe'] = bajo('Pelota')
result = r
''' % (pelota[0][0], pelota[0][0] % 1))).get('result') or {}
    fin, mini = m.get('fin') or {}, m.get('min') or {}
    check('caídas: nada atraviesa la mesa y todo queda apoyado', mini and mini['Pelota'] > -1e-3 and mini['Plato'] > -1e-3
          and mini['Tapa'] > 0.1209 and abs(fin['Pelota']) < 1e-3 and abs(fin['Plato']) < 1e-3, m)
    check('caídas: la curva llega a la mesa en el instante del golpe', abs(m.get('golpe', 9)) < 1e-3, m.get('golpe'))
    check('caídas: la taza tiembla con el portazo, no antes, y se calma', m.get('taza') and m['taza'][0] == 0
          and m['taza'][1] > 0.005 and m['taza'][2] < 0.0005, m.get('taza'))
    check('caídas: el libro se desliza y frena en su sitio', m.get('libro') and cerca(m['libro'][1], 0.12, 1e-4)
          and cerca(m['libro'][0], 0.12 + 1.1 ** 2 / (2 * 0.35 * 9.81), 1e-3), m.get('libro'))
    suena(f, mov)
    r = cli('check', '--file', f, '--animation')
    malos = [c for c in r.get('collisions') or [] if not c['joined']]
    check('caídas: en el ejemplo nada se atraviesa', r.get('ok') and not malos, r.get('error') or malos)
    # sin esqueleto, el archivo lleva una sola animación con todo a la vez: cada cosa con su movimiento y no el de otra
    mira = script('caidas_mira.py', '''
s, r = bpy.context.scene, {}
usa = [o.animation_data.action for o in bpy.data.objects if o.animation_data and o.animation_data.action]
a, b = min(x.frame_range[0] for x in usa), max(x.frame_range[1] for x in usa)
piezas = ('Pelota', 'Plato', 'Tapa', 'Taza', 'Libro')
for u in (0, 0.05, 0.1, 0.2, 0.43, 0.9):
    f = a + (b - a) * u
    s.frame_set(int(f), subframe=f % 1)
    dg = bpy.context.evaluated_depsgraph_get()
    m = {n: bpy.data.objects[n].evaluated_get(dg).matrix_world for n in piezas + ('Mesa',)}
    for n in piezas:                               # respecto de la mesa, que no se mueve
        r['%s %s' % (n, u)] = [c for q in ((0, 0, 0), (0, 0.1, 0.05)) for c in m[n] @ Vector(q) - m['Mesa'].translation]
result = r
''')
    ref = cli('exec', '--file', f, '--script', mira).get('result') or {}

    def viaja(ext):
        g = ruta('caidas_%s.blend' % ext)
        r = cli('export', '--file', f, '--path', ruta('caidas.' + ext))
        cli('import', '--file', g, '--path', ruta('caidas.' + ext))
        m = cli('exec', '--file', g, '--script', mira)
        otra = m.get('result') or {}
        error = {k: max(abs(a - b) for a, b in zip(ref[k], otra.get(k, [9] * 6))) for k in ref}
        check('caídas: en %s se mueve todo junto y cada cosa a su manera' % ext, r.get('ok') and error and max(error.values()) < 0.003,
              [r.get('error'), m.get('error'), {k: round(v, 4) for k, v in error.items() if v >= 0.003}])
    viaja('fbx')
    viaja('glb')
    n = script('caidas_n.py', "result = [len(k.keyframe_points) for o in bpy.data.objects if o.animation_data "
                              "for k in ops._fcurve_bag(o).fcurves]")
    antes = cli('exec', '--file', f, '--script', n).get('result')
    cli('build', '--file', f, '--spec', os.path.join(EJEMPLOS, 'caidas.json'), '--save', f)
    check('caídas: repetir build no suma claves', antes and antes == cli('exec', '--file', f, '--script', n).get('result'), antes)


SUPERFICIES = ('plaster', 'wood', 'cloth', 'leather', 'ceramic', 'enamel', 'brass', 'metal', 'stone')

# planos vistos desde arriba sin perspectiva, con sol: lo que cambia dentro de cada uno es del material
DESDE_ARRIBA = '''
import numpy as np
def foto(nombre, cols, filas, lado, px=48, muestras=12):
    s = bpy.context.scene
    ops._set_engine(s, 'cycles')
    s.cycles.samples, s.cycles.use_denoising = muestras, False
    s.view_settings.view_transform = 'Standard'
    c = bpy.data.objects.new('c', bpy.data.cameras.new('c'))
    s.collection.objects.link(c)
    c.data.type, c.data.ortho_scale = 'ORTHO', lado * max(cols, filas)
    c.location = (lado * (cols - 1) / 2, lado * (filas - 1) / 2, 0.6)
    s.camera = c
    s.render.resolution_x, s.render.resolution_y, s.render.resolution_percentage = px * cols, px * filas, 100
    s.render.image_settings.file_format, s.render.filepath = 'PNG', nombre
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(nombre)
    a = np.array(im.pixels).reshape(px * filas, px * cols, 4)[..., :3]
    m = px // 6                                        # sin los bordes
    return [[a[f * px + m:(f + 1) * px - m, k * px + m:(k + 1) * px - m] for k in range(cols)] for f in range(filas)]
'''


def superficies():
    """Materiales con `surface`: cada uno varía de verdad en la imagen, no se estira ni resbala, y se puede cambiar,
    repetir, quitar y exportar."""
    f = ruta('superficies.blend')
    nombres = SUPERFICIES + ('liso',)
    sol = {'name': 'Sol', 'type': 'light', 'light': 'sun', 'energy': 3, 'rotation': [35, 10, 0]}
    datos = {'removeDefaults': True, 'scene': {'world': {'color': '#808080', 'strength': 0.6}},
             'materials': [{'name': n, 'surface': n} for n in SUPERFICIES] + [{'name': 'liso', 'color': '#b98a58', 'roughness': 0.5}],
             'objects': [sol] + [{'name': 'P_' + n, 'type': 'plane', 'size': 0.2, 'location': [0.2 * (i % 5), 0.2 * (i // 5), 0],
                                  'material': n} for i, n in enumerate(nombres)]}
    r = cli('build', '--file', f, '--spec', spec('superficies.json', datos), '--save', f)
    check('surface: construye las nueve sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    v = cli('exec', '--file', f, '--script', script('sup_foto.py', DESDE_ARRIBA + '''
t = foto(%r, 5, 2, 0.2)
result = [[float(x.mean((0, 1)).max()), float((x - x.mean((0, 1))).std())] for fila in t for x in fila]
''' % ruta('superficies.png'))).get('result') or []
    d = dict(zip(nombres, v))
    check('surface: las nueve varían en la imagen más que un color liso', v and all(d[n][1] > 1.3 * d['liso'][1] and d[n][0] > 0.05
          for n in SUPERFICIES), d)

    contar = script('sup_contar.py', '''
result = {m.name: [len(m.node_tree.nodes), ops._mat_info(m)] for m in bpy.data.materials}
''')
    antes = cli('exec', '--file', f, '--script', contar).get('result') or {}
    cli('build', '--file', f, '--spec', ruta('superficies.json'), '--save', f)
    otra = cli('exec', '--file', f, '--script', contar).get('result') or {}
    check('surface: repetir build deja los mismos nodos', antes and antes == otra, [antes, otra])
    r = cli('build', '--file', f, '--spec', spec('sup_cambia.json', {'materials': [
        {'name': 'wood', 'color': '#3f6f8f'}, {'name': 'brass', 'surface': None}, {'name': 'stone', 'surface': {'type': 'stone', 'wear': 0}}]}),
        '--save', f)
    otra = cli('exec', '--file', f, '--script', contar).get('result') or {}
    check('surface: cambiar solo el color conserva la madera, y null la quita', r.get('ok') and otra
          and otra['wood'][0] == antes['wood'][0] and otra['wood'][1]['color'] == '#3f6f8f' and otra['wood'][1]['surface'] == {'type': 'wood'}
          and otra['brass'][0] == 2 and 'surface' not in otra['brass'][1] and otra['brass'][1]['metallic'] == 1, [r, otra])

    # el mismo punto de la misma madera: suelta, agrandada con scale y movida por un modificador (como un esqueleto)
    iguales = cli('exec', '--file', ruta('sup_iguales.blend'), '--script', script('sup_iguales.py', DESDE_ARRIBA + '''
from blender_steroids import superficies
ops.op_build({'materials': [{'name': 'M', 'surface': 'wood'}], 'objects': [%s,
    {'name': 'Uno', 'type': 'plane', 'size': 0.2, 'material': 'M'},
    {'name': 'Escalada', 'type': 'plane', 'size': 0.05, 'scale': 4, 'location': [0.2, 0, 0], 'material': 'M'},
    {'name': 'Movida', 'type': 'plane', 'size': 0.2, 'location': [0.4, 0.5, 0], 'material': 'M'},
    {'name': 'Otra', 'type': 'plane', 'size': 0.2, 'location': [0.6, 0, 0], 'material': 'M'}]})
o = bpy.data.objects['Movida']
o.add_rest_position_attribute, o[superficies.REPOSO] = True, 1.0
m = o.modifiers.new('mueve', 'DISPLACE')
m.direction, m.strength, m.mid_level = 'Y', -0.5, 0.0
nt = bpy.data.materials['M'].node_tree
azar = next(n for n in nt.nodes if n.type == 'OBJECT_INFO')
otro = next(l.to_node for l in nt.links if l.from_node == azar)
for l in [l for l in nt.links if l.from_node == azar]:
    nt.links.remove(l)
otro.inputs[0].default_value = 0.3
a, b, c, d = foto(%r, 4, 1, 0.2, 64, 48)[0]
nt.links.new(azar.outputs['Random'], otro.inputs[0])
e = foto(%r, 4, 1, 0.2, 64, 48)[0]
dif = lambda p, q: float(abs(p - q).mean())
result = [dif(a, b), dif(a, c), dif(a, d), dif(e[0], e[3])]
''' % (sol, ruta('sup_iguales.png'), ruta('sup_azar.png')))).get('result') or [9, 9, 9, 0]
    check('surface: no se estira con scale ni resbala al deformar la pieza', max(iguales[:3]) < 0.4 * iguales[3], iguales)
    check('surface: dos objetos iguales no llevan la misma veta', iguales[3] > 0.02, iguales)

    import json
    import struct
    r = cli('export', '--file', f, '--path', ruta('superficies.glb'))
    with open(ruta('superficies.glb'), 'rb') as g:
        b = g.read()
    j = json.loads(b[20:20 + struct.unpack('<I', b[12:16])[0]])
    pbr = next((m['pbrMetallicRoughness'] for m in j['materials'] if m['name'] == 'wood'), {})
    lineal = [((c / 255 + 0.055) / 1.055) ** 2.4 for c in (0x3f, 0x6f, 0x8f)]
    check('surface: el GLB lleva el color y la rugosidad de base, y lo avisa', any('wood' in w for w in r.get('warnings') or [])
          and all(cerca(x, y) for x, y in zip(pbr.get('baseColorFactor', [0] * 4), lineal)) and cerca(pbr.get('roughnessFactor'), 0.5), [r, pbr])
    brillo = next((m.get('extensions', {}).get('KHR_materials_sheen', {}) for m in j['materials'] if m['name'] == 'cloth'), {})
    check('surface: el GLB lleva el brillo de la tela con su intensidad', all(cerca(x, 0.25) for x in brillo.get('sheenColorFactor', [9])), brillo)
    r = cli('exec', '--file', f, '--script', script('sup_exporta.py', '''
n = lambda: {m.name: len(m.node_tree.nodes) for m in bpy.data.materials}
antes = n()
ops.op_export({'path': %r})
result = [antes == n(), max(antes.values())]
''' % ruta('sup_exec.glb')))
    check('surface: exportar desde un script no le quita nada a la escena', r.get('result', [0])[0] and r['result'][1] > 20, r)
    r = cli('exec', '--file', f, '--script', script('sup_muestras.py', '''
s, result = bpy.context.scene, []
for motor in ('eevee', 'cycles'):
    ops._set_engine(s, motor)
    ops._muestras(s, 7)
    result.append(s.eevee.taa_render_samples if motor == 'eevee' else s.cycles.samples)
'''))
    check('render --samples vale en EEVEE y en Cycles', r.get('result') == [7, 7], r)


def escena_foto(nombre):
    s = spec(nombre + '.json', {'removeDefaults': True, 'scene': {'resolution': [320, 180], 'frames': [1, 3]},
                           'materials': [{'name': 'Rojo', 'color': '#ff0000'}], 'objects': [
        {'name': 'Bola', 'type': 'uv_sphere', 'radius': 0.5, 'material': 'Rojo'},
        {'name': 'Luz', 'type': 'light', 'light': 'sun', 'energy': 3, 'rotation': [40, 0, 20]},
        {'name': 'Cam', 'type': 'camera', 'frame': ['Bola'], 'view': 'front'}],
        'animation': [{'object': 'Bola', 'property': 'location',
                       'keys': [{'frame': 1, 'value': [0, 0, 0]}, {'frame': 3, 'value': [0.5, 0, 0]}]}]})
    f = ruta(nombre + '.blend')
    cli('build', '--file', f, '--spec', s, '--save', f)
    return f


# lo que se ve de verdad en una imagen: el color de un punto (x, y de 0 a 1)
PIXEL = '''
def px(ruta, x, y):
    im = bpy.data.images.load(ruta)
    w, h = im.size
    i = (int(y * (h - 1)) * w + int(x * (w - 1))) * 4
    return [round(v, 3) for v in im.pixels[i:i + 4]]
'''


def renders():
    f = escena_foto('foto')
    antes = os.path.getmtime(f)
    casos = [
        ('cycles', (320, 180), ['--engine', 'cycles', '--samples', 1]),
        ('preview', (160, 90), ['--preview']),
        ('resolution y percentage', (100, 60), ['--engine', 'workbench', '--resolution', '200x120', '--percentage', 50]),
        ('view ortho', (320, 180), ['--engine', 'workbench', '--view', 'right', '--ortho']),
        ('retro', (640, 360), ['--engine', 'workbench', '--retro', '--retro-width', 160, '--retro-scale', 4]),
        ('transparent', (320, 180), ['--engine', 'workbench', '--transparent']),
    ]
    for nombre, tam, args in casos:
        p = ruta('r_%s.png' % nombre.replace(' ', '_'))
        r = cli('render', '--file', f, '--path', p, *args)
        check('render ' + nombre, r.get('ok') and png(p) == tam and tuple(r.get('size') or ()) == tam,
              r.get('error') or [png(p), r.get('size')])
    r = cli('render', '--file', f, '--path', ruta('nada.png'), '--camera', 'NoHay')
    check('render: una cámara que no existe da un error', not r.get('ok') and 'NoHay' in r.get('error', ''), r)
    check('render: no cambia el archivo', os.path.getmtime(f) == antes)
    r = cli('exec', '--file', f, '--script', script('pixeles.py', PIXEL + 'result = [px(%r, 0.5, 0.5), px(%r, 0.02, 0.02)]'
                                                    % ((ruta('r_transparent.png'),) * 2)))
    centro, esquina = r.get('result') or ([0] * 4, [1] * 4)
    check('render: la bola sale roja y opaca, y el fondo transparente', centro[0] > 0.3 and centro[0] > 2 * centro[1]
          and centro[3] > 0.99 and esquina[3] < 0.01, r)


def animacion():
    f = escena_foto('anim')
    r = cli('render', '--file', f, '--path', ruta('anim.png'), '--engine', 'workbench', '--animation', '--frames', '1-3')
    cuadros = sorted(glob.glob(ruta('anim_*.png')))
    check('render animation: un archivo por fotograma', r.get('ok') and len(cuadros) == 3, r.get('error') or cuadros)
    m = cli('exec', '--file', f, '--script', script('pixeles_anim.py', PIXEL + 'result = [px(%r, 0.5, 0.5), px(%r, 0.5, 0.5)]'
                                                    % (cuadros[0], cuadros[-1]))).get('result')
    check('render animation: los fotogramas son distintos', m and m[0] != m[1], m)


def secuencia():
    """Una animación que se estima, se corta sola, se retoma, se daña y se arregla: al final es igual a la dibujada de una vez."""
    f = escena_foto('secuencia')

    def dibuja(nombre, *mas):
        return cli('render', '--file', f, '--path', ruta(nombre), '--engine', 'workbench', '--resolution', '160x90', '--percentage', 100,
                   '--frames', '1-12', '--animation', *mas)

    def horas():
        return {p: os.stat(p).st_mtime_ns for p in glob.glob(ruta('sec_*.png'))}
    cuadro = lambda i: ruta('sec_%04d.png' % i)
    r = dibuja('sec.png', '--resume')
    check('secuencia: retomar sin nada dibujado lo dice', not r.get('ok') and 'nada que retomar' in r.get('error', ''), r)
    r = dibuja('sec.png', '--estimate')
    check('secuencia: -Estimate dibuja tres y dice cuánto falta', r.get('ok') and len(horas()) == 3 and r['remaining'] == 9
          and not r['complete'] and r['secondsPerFrame'] > 0 and 'etaMinutes' in r and r['diskNeededMB'] >= 0, r)
    antes = horas()
    r = dibuja('sec.png', '--resume', '--max-minutes', 0.00001)
    check('secuencia: -MaxMinutes para después de uno', r.get('ok') and r['rendered'] == 1 and r['kept'] == 3 and r['remaining'] == 8, r)
    r = dibuja('sec.png', '--resume')
    check('secuencia: -Resume termina sin rehacer los que ya estaban', r.get('ok') and r['complete'] and r['kept'] == 4
          and r['suspicious'] == [] and len(horas()) == 12 and all(horas()[p] == t for p, t in antes.items()), r)
    # un archivo cortado y un destello (otra imagen, entera, en lugar de la suya)
    with open(cuadro(5), 'rb+') as g:
        g.truncate(os.path.getsize(cuadro(5)) // 2)
    cli('exec', '--file', f, '--script', script('sec_blanco.py', '''
im = bpy.data.images.new('b', 160, 90)
im.pixels = [0.9, 0.2, 0.2, 1.0] * (160 * 90)
im.filepath_raw, im.file_format = %r, 'PNG'
im.save()
''' % cuadro(9)))
    r = dibuja('sec.png', '--resume')
    check('secuencia: rehace el archivo cortado y señala el destello', r.get('ok') and r['rendered'] == 1
          and [x['frame'] for x in r['suspicious']] == [9], r)
    r = dibuja('sec.png', '--redraw', '9')
    check('secuencia: -Redraw arregla solo ese', r.get('ok') and r['rendered'] == 1 and r['kept'] == 11 and r['suspicious'] == [], r)
    dibuja('entera.png')
    m = cli('exec', '--file', f, '--script', script('sec_iguales.py', '''
import numpy as np
def px(p):
    return np.array(bpy.data.images.load(p).pixels)
result = [float(abs(px(%r %% i) - px(%r %% i)).max()) for i in range(1, 13)]
''' % (ruta('sec_%04d.png'), ruta('entera_%04d.png')))).get('result')
    check('secuencia: la cortada y retomada es igual a la dibujada de una vez', m and max(m) < 0.02, m)
    antes = horas()
    cli('build', '--file', f, '--spec', spec('sec_cambio.json', {'materials': [{'name': 'Rojo', 'color': '#00ff00'}]}), '--save', f)
    r = dibuja('sec.png', '--resume')
    check('secuencia: si la escena cambió no mezcla ni toca nada', not r.get('ok') and 'cambiaron' in r.get('error', '')
          and horas() == antes, r)
    r = dibuja('foto.jpg', '--frames', '1-2')
    check('secuencia: con jpg la respuesta nombra los archivos que hay', r.get('ok') and r['pattern'].endswith('_####.jpg')
          and os.path.exists(ruta('foto_0002.jpg')), r)
    r = dibuja('retro.png', '--frames', '1-2', '--retro', '--retro-width', 80, '--retro-scale', 2)
    check('secuencia: retro procesa cada fotograma', r.get('ok') and png(ruta('retro_0002.png')) == (160, 90), r)
    r = cli('render', '--file', f, '--path', ruta('uno.png'), '--resume')
    check('secuencia: -Resume sin -Animation es un error claro', not r.get('ok') and '-Animation' in r.get('error', ''), r)


def corte():
    """Matar a Blender a mitad de la animación, como un apagón, y seguir."""
    import json
    import signal
    import subprocess
    import time
    f = escena_foto('corte')
    orden = ['render', '--file', f, '--path', ruta('corte.png'), '--engine', 'cycles', '--samples', 64, '--resolution', '160x90',
             '--animation', '--frames', '1-2000']

    def registro():
        try:
            with open(ruta('corte_render.json'), encoding='utf-8') as g:
                return json.load(g)
        except (OSError, ValueError):
            return {}
    p = subprocess.Popen(CLI + [str(x) for x in orden], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    limite = time.time() + 90
    while time.time() < limite and len(registro().get('done', [])) < 3:
        time.sleep(0.3)
    otro = cli(*orden, '--resume')
    pid = registro().get('pid')
    check('corte: no deja que dos Blender dibujen lo mismo a la vez', pid and 'Otro Blender' in otro.get('error', ''), otro)
    if pid:
        os.kill(pid, signal.SIGTERM if os.name == 'nt' else signal.SIGKILL)
    p.wait(60)
    hechos = registro().get('done', [])
    r = cli(*orden, '--resume', '--max-minutes', 0.02)
    check('corte: después de matar a Blender, sigue donde quedó', len(hechos) >= 3 and r.get('ok') and r['kept'] == len(hechos)
          and r['rendered'] >= 1 and r['remaining'] == 2000 - r['kept'] - r['rendered'], [len(hechos), r])


def lectura():
    s = spec('leer.json', {'removeDefaults': True, 'scene': {'fps': 30, 'frames': [1, 90], 'resolution': [800, 600]},
                           'materials': [{'name': 'Azul', 'color': '#3366cc', 'roughness': 0.25}], 'objects': [
        {'name': 'Base', 'type': 'cube', 'size': [2, 1, 0.5], 'material': 'Azul', 'collection': 'Grupo'},
        {'name': 'Hijo', 'type': 'uv_sphere', 'radius': 0.2, 'location': [0, 0, 1], 'parent': 'Base',
         'modifiers': [{'type': 'subsurf', 'levels': 1}]}, {'name': 'Cam', 'type': 'camera'}]})
    f = ruta('leer.blend')
    cli('build', '--file', f, '--spec', s, '--save', f)
    r = cli('info', '--file', f)
    check('info: lo que hay en el archivo', r.get('ok') and r['fps'] == 30 and r['frames'] == [1, 90]
          and r['resolution'] == [800, 600] and r['camera'] == 'Cam' and r['counts']['meshes'] == 2, r)
    r = cli('scene', '--file', f)
    todo = str(r)
    check('scene: nombra los objetos y el color del material', r.get('ok')
          and all(x in todo for x in ('Base', 'Hijo', 'Cam', 'Azul', '#3366cc')), r)
    r = cli('scene', '--file', f, '--object', 'Hijo')
    check('scene --object: padre y modificador', r.get('ok') and 'Base' in str(r) and 'SUBSURF' in str(r).upper(), r)
    r = cli('scene', '--file', f, '--object', 'Nadie')
    check('scene --object: uno que no existe da error', not r.get('ok') and 'Nadie' in r.get('error', ''), r)
    r = cli('save', '--file', f, '--path', ruta('copia.blend'))
    check('save: guarda en otra ruta', r.get('ok') and os.path.exists(ruta('copia.blend')), r)
    r = cli('build', '--file', f, '--spec', ruta('no-hay.json'))
    check('build: un spec que falta da un error claro', not r.get('ok') and 'no-hay.json' in r.get('error', ''), r)
    r = cli('render', '--file', f)
    check('argumentos que faltan: error en JSON con el uso', not r.get('ok') and r.get('usage'), r)


MANO = '''
s = bpy.context.scene
c = bpy.data.objects['Camara']
def pose(f):
    s.frame_set(int(f), subframe=f % 1)
    return c.evaluated_get(bpy.context.evaluated_depsgraph_get()).matrix_world.copy()
def firme():
    mudas = [k for k in c.constraints if k.name.startswith('bs_mano')]
    for k in mudas: k.mute = True
    m = pose(1)
    for k in mudas: k.mute = False
    return m
quieta = firme()
giros, viajes = [], []
for f in [1 + i / 2 for i in range(400)]:
    m = pose(f)
    giros.append([math.degrees(x) for x in (quieta.to_3x3().inverted() @ m.to_3x3()).to_euler()])
    viajes.append((m.translation - quieta.translation).length)
import json as _j
result = {'giro': [max(abs(g[i]) for g in giros) for i in range(3)], 'viaje': max(viajes),
          'salto': max(abs(a[0] - b[0]) for a, b in zip(giros, giros[1:])), 'base': [x for fila in quieta for x in fila],
          'restricciones': [k.name for k in c.constraints], 'vacios': sum(o.name.startswith('bs_mano') for o in bpy.data.objects),
          'en_escena': [o.name for o in s.objects if o.name.startswith('bs_mano')], 'padre': c.parent.name if c.parent else None,
          'segundo': giros[48], 'lens': c.data.lens, 'mueve_lens': [k.co[0] for k in ops._fcurve_bag(c.data).fcurves[0].keyframe_points]
          if ops._fcurve_bag(c.data) else []}
'''


def luz():
    """La tetera del ejemplo: cámara en mano medida en su matriz, y una bola cromada para ver lo que se refleja."""
    f = ruta('tetera.blend')
    ejemplo = os.path.join(EJEMPLOS, 'tetera-cromada.json')
    r = cli('build', '--file', f, '--spec', ejemplo, '--save', f)
    check('luz: el ejemplo se arma sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))

    def mano(archivo):
        return cli('exec', '--file', archivo, '--script', script('mano.py', MANO)).get('result') or {}

    def igual(a, b):
        return a and b and max(abs(x - y) for x, y in zip(a, b)) < 1e-5

    def cambia(nombre, datos):
        g = ruta(nombre + '.blend')
        r = cli('build', '--file', f, '--spec', spec(nombre + '.json', datos), '--save', g)
        return r, mano(g)
    m = mano(f)
    check('luz: la cámara en mano se mueve sin parar, suave y menos de medio grado, y no deja nada en la escena',
          m.get('giro') and all(0.4 * t < g <= t + 1e-3 for g, t in zip(m['giro'], (0.5, 0.5, 0.2))) and 0 < m['viaje'] < 0.006
          and m['salto'] < 0.08 and m['vacios'] == 1 and m['en_escena'] == [], m)
    r, n = cambia('mano_fps', {'scene': {'fps': 48}, 'animation': [{'object': 'Camara', 'property': 'data.lens', 'keys': [
        {'frame': 1, 'value': 60}, {'frame': 20, 'value': 70}, {'frame': 40, 'value': 80}]}]})
    check('luz: otro build no la corre de lugar ni le quita a quién sigue, y conserva el pulso', r.get('ok')
          and igual(m.get('base'), n.get('base')) and n['restricciones'] == m['restricciones'] and n['vacios'] == 1
          and 'bs_track' in n['restricciones'] and n['salto'] < m['salto'] * 0.7, [r.get('error'), m, n])
    r, n = cambia('mano_no', {'objects': [{'name': 'Camara', 'type': 'camera', 'handheld': False}]})
    check('luz: handheld false la deja firme donde estaba, sin restos', r.get('ok') and max(n.get('giro') or [9]) < 1e-3
          and igual(m.get('base'), n.get('base')) and n['vacios'] == 0 and n['restricciones'] == ['bs_track'], n)
    claves = lambda ks: {'animation': [{'object': 'Camara', 'property': 'data.lens', 'interpolation': 'linear',
                                        'keys': [{'frame': k, 'value': 50 + k} for k in ks]}]}
    g = ruta('zoom.blend')
    cli('build', '--file', f, '--spec', spec('zoom1.json', claves([1, 20, 40])), '--save', g)
    cli('build', '--file', g, '--spec', spec('zoom2.json', claves([1, 30])), '--save', g)
    n = mano(g)
    check('luz: repetir un zoom reemplaza sus claves', n.get('mueve_lens') == [1, 30], n.get('mueve_lens'))
    r = cli('export', '--file', f, '--path', ruta('tetera.glb'))
    with open(ruta('tetera.glb'), 'rb') as h:
        check('luz: el pulso no viaja como un objeto en el GLB', r.get('ok') and b'bs_mano' not in h.read(), r)


def reflejos():
    """Una bola cromada entre una caja roja y un piso: qué se ve en ella, y una barra que cruza la imagen."""
    f = ruta('cromo.blend')
    base = {'removeDefaults': True, 'scene': {'engine': 'eevee', 'samples': 16, 'resolution': [320, 200], 'fps': 24, 'frames': [1, 9],
                                             'viewTransform': 'Standard', 'world': {'color': '#000000', 'strength': 0.5}},
            'materials': [{'name': 'Cromo', 'color': '#ffffff', 'metallic': 1, 'roughness': 0.05},
                          {'name': 'Roja', 'color': '#ff0000', 'emission': '#ff0000', 'emissionStrength': 1},
                          {'name': 'Blanca', 'color': '#000000', 'emission': '#ffffff', 'emissionStrength': 1}],
            'objects': [
                {'name': 'Bola', 'type': 'uv_sphere', 'radius': 0.5, 'segments': 64, 'rings': 32, 'smooth': True, 'material': 'Cromo'},
                {'name': 'Caja', 'type': 'cube', 'size': 0.8, 'location': [-1.1, 0, 0], 'material': 'Roja'},
                {'name': 'Barra', 'type': 'cube', 'size': [0.1, 0.1, 0.5], 'location': [0, 0, 0.9], 'material': 'Blanca'},
                {'name': 'Camara', 'type': 'camera', 'lens': 50, 'location': [0, -5, 0.2], 'lookAt': [0, 0, 0.2]}],
            'animation': [{'object': 'Barra', 'property': 'location', 'interpolation': 'linear', 'keys': [
                {'frame': 1, 'value': [-1.2, 0, 0.9]}, {'frame': 9, 'value': [1.2, 0, 0.9]}]}]}
    cli('build', '--file', f, '--spec', spec('cromo.json', base), '--save', f)
    casos = {'nada': {}, 'rayos': {'reflections': True}, 'estudio': {'world': {'hdri': 'studio', 'strength': 1}},
             'giro': {'world': {'hdri': 'studio', 'strength': 1, 'turn': 90}},
             'fondo': {'world': {'hdri': 'studio', 'strength': 1, 'background': '#00ff00'}},
             'blur': {'motionBlur': True}, 'expo': {'exposure': -1}}
    for n, escena in casos.items():
        cli('build', '--file', f, '--spec', spec('c_%s.json' % n, {'scene': escena}), '--save', ruta('c_%s.blend' % n))
        r = cli('render', '--file', ruta('c_%s.blend' % n), '--path', ruta('c_%s.png' % n), '--frame', 5)
        if not r.get('ok'):
            check('reflejos: dibuja ' + n, False, r.get('error'))
    m = cli('exec', '--file', f, '--script', script('cromo.py', '''
import numpy as np
result = {}
for n in %r:
    im = bpy.data.images.load(%r %% n)
    w, h = im.size
    p = np.array(im.pixels).reshape(h, w, 4)[..., :3]
    # la bola: centro (0, 0, 0), a 5 m; en píxeles, con lens 50 y sensor 36
    k = 50 / 36 * w / 5
    cx, cy, r = w / 2, h / 2 - 0.2 * k, 0.5 * k
    y, x = np.mgrid[0:h, 0:w]
    bola = p[(x - cx) ** 2 + (y - cy) ** 2 < (0.93 * r) ** 2]
    fila = p[int(h / 2 + 0.7 * k)].mean(1)
    result[n] = {'rojo': float((bola[:, 0] - bola[:, 1:].max(1) > 0.2).mean()), 'luz': float(bola.mean()),
                 'esquina': p[2, w - 3].tolist(), 'caja': p[int(cy), int(cx - 1.1 * k)].tolist(),
                 'barra': float((fila > 0.05).sum() / k), 'pico': float(fila.max())}
''' % (sorted(casos), ruta('c_%s.png')))).get('result') or {}
    v = lambda n, k: m[n][k]
    check('reflejos: con reflections la bola refleja la caja de al lado; sin él, no', m and v('nada', 'rojo') < 0.005 < 0.02 < v('rayos', 'rojo'), m)
    check('reflejos: el estudio de Blender se ve en el metal, y turn lo gira', m and v('estudio', 'luz') > v('nada', 'luz') + 0.05
          and v('giro', 'luz') > 0.05 and abs(v('giro', 'luz') - v('estudio', 'luz')) > 0.002, m)
    check('reflejos: background cambia lo que ve la cámara y no lo que se refleja', m and v('fondo', 'esquina')[1] > 0.95
          and v('fondo', 'esquina')[0] < 0.05 and abs(v('fondo', 'luz') - v('estudio', 'luz')) < 0.01, m)
    # la barra corre 0.3 m por fotograma: con medio fotograma de obturador, la mancha crece 0.15 (un píxel mide 0.02)
    check('reflejos: motionBlur estira lo que se mueve lo que corresponde', m
          and abs(v('blur', 'barra') - v('nada', 'barra') - 0.15) < 0.03 and v('blur', 'pico') < v('nada', 'pico') - 0.1, m)
    check('reflejos: exposure oscurece', m and v('expo', 'caja')[0] < v('nada', 'caja')[0] - 0.15, m)
    r = cli('exec', '--file', ruta('c_fondo.blend'), '--script', script('fondo_no.py', '''
s = bpy.context.scene
antes = s.world.node_tree.nodes['bs_hdri'].image.packed_file is not None
from blender_steroids import secuencia
a = secuencia.firma(s, [1, 5])
ops.op_build({'scene': {'reflections': True}})
b = secuencia.firma(s, [1, 5])
ops.op_build({'scene': {'world': {'hdri': None, 'background': None, 'color': '#102030'}}})
nt = s.world.node_tree
sale = next(n for n in nt.nodes if n.type == 'OUTPUT_WORLD').inputs['Surface'].links[0].from_node
result = {'dentro': antes, 'firma': a != b, 'sale': sale.name, 'color': bool(sale.inputs['Color'].links),
          'restos': [n.name for n in nt.nodes if n.name in ('bs_hdri', 'bs_mezcla', 'bs_fondo')]}
''')).get('result') or {}
    check('reflejos: el estudio va dentro del archivo, y null vuelve al color de siempre', r == {'dentro': True, 'firma': True,
          'sale': 'Background', 'color': False, 'restos': []}, r)



def calcos():
    # algo pintado en una pieza que se inclina: la placa plana la atraviesa, y la mitad que arranca adentro (o más
    # cerca de la cara de atrás) también tiene que quedar encima, del lado que se pide y en una sola capa
    def calco(nombre, lado, **mas):
        return dict({'name': nombre, 'type': 'outline', 'points': [[-0.02, -0.14], [0.02, -0.14], [0.02, 0.14], [-0.02, 0.14]],
                     'plane': 'XY', 'thickness': 0.002, 'location': [0, 0, 0.2],
                     'attach': dict({'to': 'Oreja', 'side': lado, 'offset': 0.002, 'wrap': True, 'project': 'view'}, **mas)})
    datos = {'removeDefaults': True, 'objects': [
        {'name': 'Oreja', 'type': 'tube', 'points': [[0, -0.12, 0], [0, 0.12, 0.4]], 'radius': 0.05, 'segments': 32, 'smooth': True},
        calco('Delante', 'front'), calco('Detras', 'back'), calco('Horneado', 'front', wrap='bake'),
        dict(calco('Reflejado', 'back', wrap='bake'), scale=[-1, 1, 1]),
        {'name': 'Mancha', 'type': 'decal', 'size': [0.03, 0.05], 'attach': {'to': 'Oreja', 'at': [0, 0, 0.25], 'offset': 0.002}}]}
    r = cli('build', '--file', ruta('calcos.blend'), '--spec', spec('calcos.json', datos))
    check('calcos: build', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    m = cli('exec', '--file', ruta('calcos.blend'), '--script', script('calcos.py', '''
dg = bpy.context.evaluated_depsgraph_get()
oreja = bpy.data.objects['Oreja'].evaluated_get(dg)
inv = bpy.data.objects['Oreja'].matrix_world.inverted()
result = {}
for n, y in (('Delante', -1), ('Detras', 1), ('Horneado', -1), ('Reflejado', 1), ('Mancha', -1)):
    o = bpy.data.objects[n]
    me = o.evaluated_get(dg).to_mesh()
    alto = []                                            # cuánto sobresale cada punto de la cara que se ve desde ese lado
    for v in me.vertices:
        p = o.matrix_world @ v.co
        ok, loc, _, _ = oreja.ray_cast(inv @ Vector((p.x, y, p.z)), Vector((0, -y, 0)))
        if ok:
            alto.append((p.y - loc.y) * y)
    z = [round(v.co.z, 5) for v in o.data.vertices]
    # dos tapas en el mismo sitio se mezclan en manchas en Cycles: caras con el mismo centro
    centros = [tuple(round(x, 5) for x in p.center) for p in me.polygons if p.area > 1e-9]
    result[n] = [len(alto), round(min(alto), 4), round(max(alto), 4), len(set(z)), len(centros) - len(set(centros))]
''')).get('result') or {}
    for n in ('Delante', 'Detras', 'Horneado', 'Reflejado', 'Mancha'):
        x = m.get(n) or [0, -1, 9, 9]
        check('calcos: %s entero sobre la superficie inclinada' % n, x[0] > 100 and 0.001 < x[1] and x[2] < 0.004, m)
    check('calcos: sin la capa de atrás (se pelearía con la de adelante)', (m.get('Delante') or [0] * 4)[3] == 1, m)
    check('calcos: un decal queda con una sola tapa', (m.get('Mancha') or [9] * 5)[4] == 0, m)


def bordes():
    """Cantos rozados, mugre en los pliegues y luz que atraviesa: cada cosa donde toca, y nada queda al cambiar de idea."""
    f = ruta('bordes.blend')
    roja = {'type': 'paint', 'under': '#00ff00', 'edges': 1.5, 'dirt': 0}
    datos = {'removeDefaults': True, 'scene': {'world': {'color': '#ffffff', 'strength': 1}},
             'materials': [{'name': 'Roja', 'color': '#c01010', 'surface': roja}, {'name': 'Cal', 'color': '#c0c0c0', 'surface': {'type': 'plaster', 'dirt': 2}},
                           {'name': 'Hoja', 'surface': 'leaf'}, {'name': 'Cera', 'surface': 'wax'}],
             'objects': [{'name': 'Cubo', 'type': 'cube', 'size': 0.2, 'location': [0, 0, -0.1], 'material': 'Roja'},
                         {'name': 'Chapa', 'type': 'cube', 'size': [0.2, 0.2, 0.004], 'location': [0.2, 0, -0.002], 'material': 'Roja'},
                         {'name': 'Bola', 'type': 'uv_sphere', 'radius': 0.1, 'segments': 64, 'rings': 32, 'location': [0.4, 0, -0.1], 'material': 'Roja', 'smooth': True},
                         {'name': 'Suelo', 'type': 'plane', 'size': 0.2, 'location': [0.6, 0, 0], 'material': 'Cal'},
                         {'name': 'Poste', 'type': 'cube', 'size': 0.1, 'location': [0.6, 0, 0.05], 'material': 'Cal'},
                         {'name': 'Lamina', 'type': 'plane', 'size': 0.2, 'location': [0.8, 0, 0], 'material': 'Hoja'}]}
    r = cli('build', '--file', f, '--spec', spec('bordes.json', datos), '--save', f)
    check('bordes: construye sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    v = cli('exec', '--file', f, '--script', script('bordes_foto.py', DESDE_ARRIBA + '''
import math
foto(%r, 5, 1, 0.2, 96, 24)
verde = lambda a: float((a[..., 1] > a[..., 0]).mean())
img = bpy.data.images.load(%r, check_existing=False)
px = np.array(img.pixels).reshape(96, 480, 4)[..., :3]
pieza = lambda i: px[:, 96 * i:96 * (i + 1)]
def reparto(i):
    a = pieza(i); m = np.ones(a.shape[:2], bool); m[5:-5, 5:-5] = False
    return [verde(a[m]), verde(a[20:-20, 20:-20])]
suelo = pieza(3).mean(-1)
junto, lejos = np.r_[suelo[19:22, 30:66].ravel(), suelo[-22:-19, 30:66].ravel()].mean(), np.r_[suelo[3:9].ravel(), suelo[-9:-3].ravel()].mean()
# la lámina, con una sola luz por detrás
s = bpy.context.scene
s.world.node_tree.nodes['Background'].inputs[1].default_value = 0
l = bpy.data.objects.new('l', bpy.data.lights.new('l', 'SUN')); l.data.energy = 3; l.rotation_euler = (math.pi, 0, 0); s.collection.objects.link(l)
luz = foto(%r, 5, 1, 0.2, 48, 12)[0][4]
result = [reparto(0), reparto(1), reparto(2), float(junto / lejos), luz.mean((0, 1)).tolist()]
''' % (ruta('bordes.png'), ruta('bordes.png'), ruta('hoja.png')))).get('result') or [[0, 1], [0, 1], [1, 1], 9, [0, 0, 0]]
    check('bordes: la pintura salta en los cantos y no en lo plano', v[0][0] > 0.35 and v[0][1] < 0.1, v)
    check('bordes: una chapa fina no parece toda canto, ni una bola', v[1][1] < 0.1 and v[2][1] < 0.1, v)
    check('bordes: la mugre se junta donde se tocan dos piezas', v[3] < 0.8, v)
    check('bordes: la luz atraviesa la hoja, y sale verde', v[4][1] > 0.1 and v[4][1] > 1.3 * v[4][0] > 0 and v[4][1] > 2 * v[4][2], v)
    contar = script('bordes_contar.py', '''
def sale(m):
    o = next(n for n in m.node_tree.nodes if n.type == 'OUTPUT_MATERIAL')
    return [l[0].from_node.type if l else None for l in (o.inputs['Surface'].links, o.inputs['Thickness'].links if 'Thickness' in o.inputs else ())]
result = {m.name: [len(m.node_tree.nodes), sale(m), round(ops._principled(m).inputs['Subsurface Weight'].default_value, 3),
                   [n.samples for n in m.node_tree.nodes if n.type == 'AMBIENT_OCCLUSION']] for m in bpy.data.materials}
result['grosor'] = {o.name: o.get('bs_grosor') for o in bpy.data.objects}
''')
    antes = cli('exec', '--file', f, '--script', contar).get('result') or {}
    cli('build', '--file', f, '--spec', ruta('bordes.json'), '--save', f)
    otra = cli('exec', '--file', f, '--script', contar).get('result') or {}
    check('bordes: repetir build deja lo mismo', antes and antes == otra, [antes, otra])
    check('bordes: con muestras para que EEVEE también los encuentre', antes and min(antes['Roja'][3] + antes['Cal'][3]) >= 16, antes)
    cli('build', '--file', f, '--spec', spec('bordes2.json', {'materials': [{'name': 'Hoja', 'surface': 'wood'}, {'name': 'Cera', 'surface': 'wood'},
                                                                             {'name': 'Cal', 'surface': None}]}), '--save', f)
    otra = cli('exec', '--file', f, '--script', contar).get('result') or {}
    check('bordes: al cambiar de material no queda nada del anterior', antes and antes['Hoja'][1][0] == 'MIX_SHADER' and antes['Cera'][2] == 1
          and otra['Hoja'][1] == ['BSDF_PRINCIPLED', None] and otra['Cera'][2] == 0 and otra['Hoja'][0] == otra['Cera'][0] and otra['Cal'][0] == 2, [antes, otra])
    cli('build', '--file', f, '--spec', ruta('bordes.json'), '--save', f)
    r = cli('export', '--file', f, '--path', ruta('bordes.glb'), '--game', '--texture', '256', '--objects', 'Cubo,Lamina')
    check('bordes: en la versión para juegos van en imágenes, y avisa de la luz que no viaja', r.get('ok')
          and r['game']['texture']['materials'] == ['Hoja', 'Roja'] and any('Hoja' in w and 'atraviesa' in w for w in r.get('warnings') or []), r)


def agarre():
    # la mano de verdad, con las mallas de Blender: toca lo que agarra sin meterse, y es una sola pieza cerrada
    piezas = [('Palo', {'type': 'cylinder', 'radius': 0.013, 'depth': 0.3}), ('Bola', {'type': 'uv_sphere', 'radius': 0.04}),
              ('Perla', {'type': 'uv_sphere', 'radius': 0.008}), ('Bandeja', {'type': 'cube', 'size': [0.3, 0.3, 0.02]})]
    objetos = [{'name': 'Suelta', 'type': 'hand', 'at': [-1, 0, 0], 'arm': [-1, 0.3, 0], 'curl': 0}]
    for i, (n, d) in enumerate(piezas):
        objetos += [dict(d, name=n, location=[i, 0, 0.5]),
                    {'name': 'Mano' + n, 'type': 'hand', 'holds': n, 'arm': [i, 0.4, 0.45], 'hand': 'left' if i % 2 else 'right'}]
    r = cli('build', '--file', ruta('agarre.blend'), '--spec', spec('agarre.json', {'removeDefaults': True, 'objects': objetos}))
    check('agarre: build', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    h = r.get('hands') or {}
    check('agarre: elige según el tamaño', [(h.get('Mano' + n) or {}).get('grip') for n, _ in piezas] == ['wrap', 'wrap', 'pinch', 'support'], h)
    m = cli('exec', '--file', ruta('agarre.blend'), '--script', script('agarre.py', '''
from mathutils.bvhtree import BVHTree
dg = bpy.context.evaluated_depsgraph_get()
result = {}
for o in bpy.data.objects:
    if not o.name.startswith('Mano'):
        continue
    c = bpy.data.objects[o.name[4:]]
    bm = bmesh.new(); bm.from_mesh(c.data); bm.transform(c.matrix_world)
    t = BVHTree.FromBMesh(bm)
    d = []
    for v in o.data.vertices:
        q, n, _, x = t.find_nearest(v.co)
        d.append(-x if (v.co - q).dot(n) < -0.01 * x else x)
    b2 = bmesh.new(); b2.from_mesh(o.data)
    visto, partes = set(), 0
    for v in b2.verts:
        if v.index in visto: continue
        partes += 1; pila = [v]; visto.add(v.index)
        while pila:
            for e in pila.pop().link_edges:
                for w in e.verts:
                    if w.index not in visto: visto.add(w.index); pila.append(w)
    result[o.name] = [round(min(d), 4), sum(1 for e in b2.edges if e.is_boundary), partes]
''')).get('result') or {}
    for n, _ in piezas:
        x = m.get('Mano' + n) or [9, 9, 9]
        check('agarre: Mano%s toca sin meterse, en una pieza' % n, -0.004 < x[0] < 0.002 and x[1:] == [0, 1], m)
    r = cli('build', '--file', ruta('agarre.blend'), '--spec', spec('agarre2.json', {'objects': [
        {'name': 'Palo', 'type': 'cylinder', 'radius': 0.03, 'depth': 0.3}, {'name': 'ManoPalo', 'type': 'hand', 'holds': 'Palo', 'arm': [0, 0.4, 0.45]}]}), '--save', ruta('agarre.blend'))
    ancho = lambda x: ((x.get('hands') or {}).get('ManoPalo') or {}).get('objectSize', [0])[0]
    check('agarre: si cambia lo que agarra, se vuelve a cerrar', r.get('ok') and cerca(ancho(r), 0.06, 0.002)
          and len(r['hands']['ManoPalo']['touching']) == 5, r)


# una bola de dos colores, otra gastada, un parche pegado a la bola y una caja muy simple
JUEGO = {'removeDefaults': True, 'scene': {'world': {'color': '#808080', 'strength': 0.6}},
         'materials': [{'name': 'Madera', 'surface': 'wood'}, {'name': 'Rojo', 'color': '#c03020'}, {'name': 'Azul', 'color': '#2040c0'}],
         'objects': [{'name': 'Sol', 'type': 'light', 'light': 'sun', 'energy': 3, 'rotation': [35, 10, 0]},
                     {'name': 'Bola', 'type': 'uv_sphere', 'radius': 0.1, 'segments': 96, 'rings': 64, 'location': [0, 0, 0.1],
                      'material': 'Rojo', 'smooth': True},
                     {'name': 'Parche', 'type': 'decal', 'size': [0.06, 0.06], 'material': 'Azul',
                      'attach': {'to': 'Bola', 'side': 'front', 'at': [0, -0.1, 0.1], 'offset': 0.001}},
                     {'name': 'Gastada', 'type': 'uv_sphere', 'radius': 0.1, 'segments': 64, 'rings': 48, 'location': [0.3, 0, 0.1],
                      'material': 'Madera', 'smooth': True},
                     {'name': 'Caja', 'type': 'cube', 'size': 0.1, 'location': [0.6, 0, 0.05], 'material': 'Azul'}]}


def juego():
    """`export -Game`: más ligero sin que se note, el desgaste en imágenes, copias para lejos y formas de choque."""
    import json
    import struct
    f = ruta('juego.blend')
    r = cli('build', '--file', f, '--spec', spec('juego.json', JUEGO), '--save', f)
    check('juego: build', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    with open(f, 'rb') as g:
        antes = g.read()

    def dentro(p):
        with open(p, 'rb') as g:
            b = g.read()
        return json.loads(b[20:20 + struct.unpack('<I', b[12:16])[0]])

    r = cli('export', '--file', f, '--path', ruta('suelta.glb'), '--objects', 'Caja')
    check('export: una pieza suelta, por su nombre', r.get('ok') and [n['name'] for n in dentro(ruta('suelta.glb'))['nodes']] == ['Caja'], r)
    r = cli('export', '--file', f, '--path', ruta('juego.glb'), '--game', '--texture', '512', '--lods', '2', '--collision')
    g = r.get('game') or {}
    t = g.get('triangles') or {}
    check('juego: muchos menos triángulos, sin apartarse más que lo que no se nota', r.get('ok') and t['after'] < 0.4 * t['before']
          and 0 < g['maxErrorMm'] < 0.7, r)
    if not r.get('ok'):
        return
    with open(f, 'rb') as h:
        check('juego: el .blend queda igual', h.read() == antes)
    j = dentro(ruta('juego.glb'))
    mat = {m['name']: m for m in j['materials']}
    pbr = mat.get('Madera', {}).get('pbrMetallicRoughness', {})
    check('juego: el desgaste viaja en imágenes, y lo liso sigue liso', 'baseColorTexture' in pbr and 'metallicRoughnessTexture' in pbr
          and 'normalTexture' in mat['Madera'] and 'baseColorFactor' in mat['Rojo']['pbrMetallicRoughness'] and len(j['images']) == 3, mat)
    lods = g.get('lods') or []
    check('juego: cada copia pesa menos y dice desde dónde vale', len(lods) == 2 and t['after'] > lods[0]['triangles'] > lods[1]['triangles']
          and lods[0]['fromMeters'] < lods[1]['fromMeters'] and all(os.path.getsize(x['path']) == x['bytes'] for x in lods)
          and r['bytes'] > lods[0]['bytes'] > lods[1]['bytes'], lods)
    check('juego: las copias llevan los mismos nombres', lods and all(sorted(m['name'] for m in dentro(x['path'])['materials']) == sorted(mat)
          and sorted(n['name'] for n in dentro(x['path'])['nodes']) == ['Bola', 'Caja', 'Gastada', 'Parche'] for x in lods), lods)
    c = g.get('collision') or {}
    check('juego: una forma de choque por pieza, sin la que queda dentro', sorted(c.get('shapes', [])) ==
          ['Bola_colision', 'Caja_colision', 'Gastada_colision'] and c['triangles'] < 200, c)

    mira = '''
from mathutils.bvhtree import BVHTree
import numpy as np
result = {}
for o in bpy.data.objects:
    if o.type == 'MESH':
        m = o.data
        v = np.array([o.matrix_world @ x.co for x in m.vertices])
        bm = bmesh.new(); bm.from_mesh(m)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        n = np.array([x.vector for x in m.corner_normals])
        result[o.name] = {'tam': np.ptp(v, axis=0).round(4).tolist(), 'centro': ((v.min(0) + v.max(0)) / 2).round(4).tolist(),
                          'abiertas': sum(1 for e in bm.edges if e.is_boundary), 'caras': len(bm.faces)}
if 'Bola' in result and 'Parche' in result:
    a = bpy.data.objects['Bola']
    arbol = BVHTree.FromPolygons([a.matrix_world @ x.co for x in a.data.vertices], [p.vertices for p in a.data.polygons])
    p = bpy.data.objects['Parche']
    d = []
    for c in p.data.polygons:
        for q in [p.matrix_world @ c.center] + [p.matrix_world @ p.data.vertices[i].co for i in c.vertices]:
            x, n, _, l = arbol.find_nearest(q)
            d.append(l if (q - x).dot(n) > 0 else -l)
    result['encima'] = min(d)
'''
    def abrir(nombre, archivo, codigo):
        b = ruta(nombre + '_abierto.blend')
        cli('import', '--file', b, '--path', archivo)
        x = cli('exec', '--file', b, '--script', script(nombre + '_mira.py', codigo))
        return x.get('result') or {'error': x}
    m = abrir('juego', ruta('juego.glb'), mira)
    check('juego: al abrirlo cada pieza mide lo mismo y sigue cerrada', all(max(abs(a - b) for a, b in zip(m.get(n, {}).get('tam', [9] * 3), [l] * 3)) < 0.0008
          and m[n]['abiertas'] == 0 for n, l in (('Bola', 0.2), ('Gastada', 0.2), ('Caja', 0.1))) and m['Caja']['caras'] == 12, m)
    check('juego: lo que va pegado a la piel no queda debajo de ella', m.get('encima', -1) > 0, m)
    m = abrir('choque', ruta('juego_colision.glb'), mira)
    check('juego: las formas de choque son cerradas y del tamaño de la pieza', len(m) == 3 and all(x['abiertas'] == 0 for x in m.values())
          and all(0.18 < x['tam'][0] <= 0.2001 for n, x in m.items() if 'Caja' not in n), m)

    # la madera de la escena y la del archivo, vistas desde arriba: los mismos tonos en los mismos sitios
    ver = DESDE_ARRIBA + '''
for o in list(bpy.data.objects):
    if o.type == 'MESH' and o.name != 'Gastada' or o.type == 'LIGHT':
        o.hide_render = True
w = bpy.data.worlds.new('w'); w.use_nodes = True
w.node_tree.nodes['Background'].inputs[0].default_value = (1, 1, 1, 1)
bpy.context.scene.world = w
o = bpy.data.objects['Gastada']
o.parent = None
bpy.context.view_layer.update()
d = o.matrix_world.to_3x3().to_4x4()
d.translation = (0, 0, 0.1)
o.matrix_world = d
t = foto(%r, 1, 1, 0.16, 96, 32)[0][0]
result = t[::2, ::2, 1].ravel().round(4).tolist()
'''
    a, b = (cli('exec', '--file', x, '--script', script(n + '.py', ver % ruta(n + '.png'))) for x, n in
            ((f, 'jv1'), (ruta('juego_abierto.blend'), 'jv2')))
    va, vb = a.get('result') or [0, 1], b.get('result') or [0, 1, 2]
    igual = len(va) == len(vb) and statistics.pstdev(va) > 0.01
    parecido = statistics.correlation(va, vb) if igual else 0
    medias = [statistics.fmean(x) for x in (va, vb)]
    check('juego: la veta se ve igual que en Blender', parecido > 0.7 and cerca(*medias, 0.03), [parecido, medias, a.get('error'), b.get('error')])

    r = cli('export', '--file', f, '--path', ruta('juego.fbx'), '--game', '--texture', '256', '--objects', 'Gastada')
    sueltas = ((r.get('game') or {}).get('texture') or {}).get('files') or []
    check('juego: en FBX las imágenes van también sueltas', r.get('ok') and len(sueltas) == 3 and all(png(x) == (256, 256) for x in sueltas), r)
    r = cli('export', '--file', f, '--path', ruta('tope.glb'), '--game', '--triangles', '600', '--texture', '0')
    g = r.get('game') or {}
    check('juego: respeta el tope, avisa si se nota y sin imágenes va liso', r.get('ok') and g['triangles']['after'] <= 600
          and 'texture' not in g and 'images' not in dentro(ruta('tope.glb')), r)
    malos = [cli('export', '--file', f, '--path', ruta('x.glb'), '--lods', '2'), cli('export', '--file', f, '--path', ruta('x.obj'), '--game'),
             cli('export', '--file', f, '--path', ruta('x.glb'), '--game', '--texture', '500'),
             cli('export', '--file', f, '--path', ruta('x.glb'), '--game', '--lods', '9')]
    check('juego: lo que no vale se dice antes de escribir nada', all(x.get('ok') is False for x in malos) and not os.path.exists(ruta('x.glb')), malos)


correr((juego, bordes, agarre, calcos, renders, ajuste, lectura, luz, reflejos, animacion, secuencia, corte, caminata, choques, caidas, superficies, tipos, contornos, armado))

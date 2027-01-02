"""
Prueba de integración con Blender de verdad (sin interfaz): construye los ejemplos, lee las curvas de
animación, exporta GLB y lo abre aparte, y revisa idempotencia, reemplazo malla/curva y que un error no
estropee el archivo. Solo biblioteca estándar; necesita Blender (BLENDER_STEROIDS_BLENDER o el de
siempre). Cada grupo usa sus propios archivos y corren varios a la vez.

    python tests/integration/smoke.py [carpeta_de_trabajo [grupo,grupo...]]

Sale con código 1 si algo falla e imprime un resumen en JSON.
"""
import json
import math
import os
import struct

from comun import REPO, check, cli, correr, ruta, script


def glb_json(path):
    with open(path, 'rb') as f:
        b = f.read()
    n = struct.unpack('<I', b[12:16])[0]
    return json.loads(b[20:20 + n])


LEER = '''
import json, math
def curva(o, path, idx):
    ad = o.animation_data
    try:
        from bpy_extras.anim_utils import action_get_channelbag_for_slot
        fcs = action_get_channelbag_for_slot(ad.action, ad.action_slot).fcurves
    except Exception:
        fcs = ad.action.fcurves
    return [fc for fc in fcs if fc.data_path == path and fc.array_index == idx][0]
s = bpy.context.scene
fps = s.render.fps / s.render.fps_base
'''


def base():
    # 1. los ejemplos construyen sin errores
    for ej in ('mesa-con-taza', 'pip-farolero', 'siluetas', 'libelula', 'pendulo-y-resorte', 'mesa-gastada', 'repisa', 'caidas'):
        r = cli('build', '--file', ruta(ej + '.blend'), '--spec', os.path.join(REPO, 'examples', ej + '.json'))
        check('build ' + ej, r.get('ok'), r.get('error'))

    # 2. libélula: curvas horneadas = fórmula, GLB con su animación y abierto por separado
    r = cli('exec', '--file', ruta('libelula.blend'), '--script', script('alas.py', LEER + '''
err = 0.0
for n, A, off, fase in (('BisagraDA', 32, -5, 0), ('BisagraIA', 32, 5, 180), ('BisagraDT', 28, -5, 90)):
    fc = curva(bpy.data.objects[n], 'rotation_euler', 1)
    err = max(err, max(abs(math.degrees(fc.evaluate(f)) - (off + A * math.sin(2 * math.pi * 6 * (f - 1) / fps
              + math.radians(fase)))) for f in range(1, 121)))
result = {'errorGrados': err, 'claves': len(curva(bpy.data.objects['BisagraDA'], 'rotation_euler', 1).keyframe_points)}
'''))
    res = r.get('result') or {}
    check('alas = fórmula (< 1e-5°)', r.get('ok') and res.get('errorGrados', 1) < 1e-5, r.get('error') or res)
    check('alas con 120 claves', res.get('claves') == 120, res)
    r = cli('export', '--file', ruta('libelula.blend'), '--path', ruta('libelula.glb'))
    check('export GLB', r.get('ok'), r.get('error'))
    if r.get('ok'):
        j = glb_json(ruta('libelula.glb'))
        canales = sum(len(a['channels']) for a in j.get('animations', []))
        muestras = {j['accessors'][smp['input']]['count'] for a in j.get('animations', []) for smp in a['samplers']}
        check('GLB con 6 canales animados', canales == 6, canales)
        check('GLB con 120 muestras por canal', muestras == {120}, sorted(muestras))
        r = cli('import', '--file', ruta('reimport.blend'), '--path', ruta('libelula.glb'))
        check('GLB se vuelve a importar', r.get('ok'), r.get('error'))

    # 3. péndulo: período medido en las curvas contra la teoría (serie de la integral elíptica)
    r = cli('exec', '--file', ruta('pendulo-y-resorte.blend'), '--script', script('pendulo.py', LEER + '''
fc = curva(bpy.data.objects['Eje'], 'rotation_euler', 1)
a = [fc.evaluate(f) for f in range(1, 151)]
c = [f - a[f - 1] / (a[f] - a[f - 1]) for f in range(1, 150) if a[f - 1] > 0 >= a[f]]
result = {'periodo': (c[1] - c[0]) / fps}
'''))
    L, g, a0 = 0.7, 9.81, math.radians(30)
    k = math.sin(a0 / 2)
    teorico = 2 * math.pi * math.sqrt(L / g) * (1 + k ** 2 / 4 + 9 * k ** 4 / 64)
    periodo = (r.get('result') or {}).get('periodo')
    check('período del péndulo (±1 %)', periodo and abs(periodo - teorico) / teorico < 0.01, [periodo, teorico])

    # 4. idempotencia y objetos ajenos intactos
    cli('exec', '--file', ruta('libelula.blend'), '--save', ruta('libelula.blend'), '--script', script('ajeno.py', '''
o = bpy.data.objects.new('Ajeno', None); bpy.context.scene.collection.objects.link(o); o.location = (5, 6, 7)
result = True
'''))
    r1 = cli('build', '--file', ruta('libelula.blend'), '--spec', os.path.join(REPO, 'examples', 'libelula.json'),
             '--save', ruta('libelula.blend'))
    check('repetir build no crea nada', r1.get('ok') and not r1.get('created'), r1.get('created'))
    r = cli('exec', '--file', ruta('libelula.blend'), '--script', script('cuenta.py', LEER + '''
o = bpy.data.objects
result = {'objetos': len(o), 'ajeno': list(o['Ajeno'].location),
          'claves': len(curva(o['BisagraDA'], 'rotation_euler', 1).keyframe_points),
          'base': json.loads(o['Libelula']['bs_motion_base'])['location[z]']}
'''))
    res = r.get('result') or {}
    check('objeto ajeno intacto', res.get('ajeno') == [5.0, 6.0, 7.0], res)
    check('sin claves duplicadas ni reposo corrido', res.get('claves') == 120 and abs(res.get('base', 0) - 0.6) < 1e-6, res)   # float32 de Blender

    # 5. reemplazo malla <-> curva conservando lo que lleva el objeto
    ala = os.path.join(REPO, 'examples', 'libelula', 'ala.png')


    def spec_ala(salida):
        o = {'name': 'Pieza', 'type': 'outline', 'image': ala, 'width': 0.5, 'thickness': 0.01, 'material': 'Rojo',
             'modifiers': [{'type': 'solidify', 'thickness': 0.002}]}
        if salida:
            o['output'] = salida
        return {'materials': [{'name': 'Rojo', 'color': '#d6453d'}],
                'objects': [o, {'name': 'Hijo', 'type': 'cube', 'size': 0.05, 'location': [0.3, 0, 0.2], 'parent': 'Pieza'}],
                'animation': [{'object': 'Pieza', 'property': 'location', 'axis': 'z',
                               'motion': {'kind': 'oscillate', 'frequency': 1, 'amplitude': 0.1}}]}


    VER = '''
import json
o = bpy.data.objects['Pieza']
result = {'tipo': o.type, 'hijos': [c.name for c in o.children], 'mat': [m.name for m in o.data.materials],
          'mods': [m.type for m in o.modifiers], 'motion': 'bs_motion' in o, 'source': 'bs_source' in o,
          'anim': bool(o.animation_data and o.animation_data.action),
          'hijoZ': round(bpy.data.objects['Hijo'].matrix_world.translation.z, 4),
          'nombres': sorted(x.name for x in bpy.data.objects)}
'''
    for paso, salida, tipo in (('malla', None, 'MESH'), ('curva', 'curve', 'CURVE'), ('malla de nuevo', None, 'MESH')):
        with open(ruta('pieza.json'), 'w', encoding='utf-8') as f:
            json.dump(spec_ala(salida), f)
        r = cli('build', '--file', ruta('pieza.blend'), '--spec', ruta('pieza.json'), '--save', ruta('pieza.blend'))
        check('reemplazo: build %s' % paso, r.get('ok'), r.get('error'))
        v = (cli('exec', '--file', ruta('pieza.blend'), '--script', script('ver.py', VER)).get('result') or {})
        bien = (v.get('tipo') == tipo and v.get('hijos') == ['Hijo'] and v.get('mat') == ['Rojo'] and v.get('motion')
                and v.get('source') and v.get('anim') and v.get('nombres') == ['Hijo', 'Pieza'] and 'SOLIDIFY' in v.get('mods', []))
        check('reemplazo: %s conserva hijo, material, modificador, animación y fuente' % paso, bien, v)

    # 12. una entrada inválida no estropea el archivo
    antes = os.path.getmtime(ruta('pieza.blend'))
    with open(ruta('malo.json'), 'w', encoding='utf-8') as f:
        json.dump({'objects': [{'name': 'Otra', 'type': 'cube'}],
                   'animation': [{'object': 'Pieza', 'property': 'location', 'axis': 'z',
                                  'motion': {'kind': 'oscillate', 'frequency': 30, 'amplitude': 1}}]}, f)
    r = cli('build', '--file', ruta('pieza.blend'), '--spec', ruta('malo.json'), '--save', ruta('pieza.blend'))
    check('entrada inválida da error', not r.get('ok') and 'aliasing' in (r.get('error') or ''), r.get('error'))
    check('el archivo no se tocó', os.path.getmtime(ruta('pieza.blend')) == antes)


def farol():
    # 6. farol: franjas de color, estrella por color pegada al cuerpo aunque cuelgue de la bisagra,
    #    péndulo, borla con follow y luz con dos ruidos sumados
    r = cli('build', '--file', ruta('farol.blend'), '--spec', os.path.join(REPO, 'examples', 'farol.json'))
    check('build farol sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    o = r.get('outlines') or {}
    check('farol: cada franja cumple la tolerancia', all(o.get(n, {}).get('targetMet') for n in
                                                          ('Borla', 'TapaInf', 'AroInf', 'Cuerpo', 'TapaSup', 'Alambre')), o)
    est = (o.get('Estrella') or {}).get('loops') or [{}]
    check('farol: estrella de 10 vértices', len(est) == 1 and est[0].get('vertices') == 10, est)
    mot = {m['object']: m for m in r.get('motions', [])}
    check('farol: la luz suma dos ruidos', (mot.get('Luz') or {}).get('kind') == 'noise+noise', mot.get('Luz'))
    r = cli('exec', '--file', ruta('farol.blend'), '--script', script('estrella.py', '''
s = bpy.context.scene
s.frame_set(1)
b = bpy.data.objects['Bisagra']
b.animation_data_clear(); b.rotation_euler = (0, 0, 0)
bpy.context.view_layer.update()
e = bpy.data.objects['Estrella'].matrix_world.translation
result = {'estrella': [round(e.x, 4), round(e.y, 4), round(e.z, 4)]}
'''))
    e = (r.get('result') or {}).get('estrella') or [9, 9, 9]
    check('farol: estrella al frente del cuerpo (attach con padre)', abs(e[0]) < 0.01 and -0.26 < e[1] < -0.2
          and abs(e[2] - 1.042) < 0.01, e)


def regadera():
    # 7. regadera: cuerpo desde dos vistas (sin el pico ni el asa), asa y pico como trazos que se meten en el
    #    cuerpo, y la comparación ortográfica con las dos vistas (con -Objects el piso no cuenta)
    r = cli('build', '--file', ruta('regadera.blend'), '--spec', os.path.join(REPO, 'examples', 'regadera.json'))
    check('build regadera sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    o = r.get('outlines') or {}
    c = o.get('Cuerpo') or {}
    check('regadera: el cuerpo mide como el dibujo', c.get('targetMet') and all(
        abs(a_ - b_) < 0.002 for a_, b_ in zip(c.get('size') or [0, 0, 0], (0.1875, 0.1252, 0.2201))), c)
    asa = [t for t in (o.get('Asa') or {}).get('strokes', []) if t['index'] == 0]
    check('regadera: el asa entra al cuerpo por las dos puntas',
          asa and sorted(asa[0]['attached']) == ['end', 'start'] and asa[0]['iou'] > 0.95, asa)
    pico = [t for t in (o.get('Pico') or {}).get('strokes', []) if t['index'] == 1]
    check('regadera: el pico sale en la dirección del dibujo', pico and pico[0]['iou'] > 0.95
          and pico[0]['startDirection'][0] * 0.6727 + pico[0]['startDirection'][1] * 0.7399 > 0.99, pico)
    r = cli('compare', '--file', ruta('regadera.blend'), '--reference', os.path.join(REPO, 'examples', 'regadera', 'frente.png'),
            '--view', 'front', '--reference', os.path.join(REPO, 'examples', 'regadera', 'lado.png'), '--view', 'right',
            '--objects', 'Cuerpo,Asa,Pico,Flor', '--ortho', '--engine', 'workbench', '--path', ruta('regadera_cmp.png'))
    ious = [v.get('silhouetteIoU') or 0 for v in r.get('views', [])]
    check('regadera: calza con las dos vistas (ortográfica)', len(ious) == 2 and min(ious) > 0.95, r.get('error') or ious)


def pajaro():
    # 8. pájaro: fondo con degradado y panza clara, patas que nacen de la rama (trazo con ramas), ala y ojos
    #    por color en su lugar (inView), alas curvadas al cuerpo que aletean (wrap bake) y vuelve a construir igual
    ALAS = """
r = {}
for n in ('AlaI', 'AlaD'):
    o = bpy.data.objects[n]
    r[n] = {'mods': [m.type for m in o.modifiers], 'verts': len(o.data.vertices)}
# el ancho del cuerpo (de frente) altura por altura: un quiebre es un escalón todo alrededor
ancho = {}
for v in bpy.data.objects['Cuerpo'].data.vertices:
    z = round(v.co.z, 6)
    ancho[z] = max(ancho.get(z, 0), v.co.y)
zs = sorted(z for z in ancho if 0.032 < z < 0.07)
ang = [math.degrees(math.atan2(ancho[b] - ancho[a], b - a)) for a, b in zip(zs, zs[1:])]
r['quiebre'] = round(max(abs(b - a) for a, b in zip(ang, ang[1:])), 1)
s = bpy.context.scene
h = bpy.data.objects['HombroI']
s.frame_set(1)
r['rot1'] = round(math.degrees(h.rotation_euler.x), 2)
s.frame_set(5)
r['rot5'] = round(math.degrees(h.rotation_euler.x), 2)
result = r
"""
    r = cli('build', '--file', ruta('pajaro.blend'), '--spec', os.path.join(REPO, 'examples', 'pajaro.json'))
    check('build pájaro sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    o = r.get('outlines') or {}
    check('pájaro: cuerpo desde dos vistas', (o.get('Cuerpo') or {}).get('targetMet'), o.get('Cuerpo'))
    ramas = (o.get('Rama') or {}).get('strokes', [])
    check('pájaro: la pata nace de la rama', any(t.get('parent') == 0 for t in ramas), ramas)
    check('pájaro: ala y ojos en su lugar de la vista', all('at' in (o.get(n) or {}) for n in ('AlaI', 'OjoI', 'Panza'))
          and all((o.get(n) or {}).get('regions') == 1 for n in ('OjoI', 'OjoD', 'BrilloI', 'BrilloD')),
          {n: o.get(n) for n in ('AlaI', 'OjoI', 'BrilloI')})
    a1 = (cli('exec', '--file', ruta('pajaro.blend'), '--script', script('alas_pajaro.py', ALAS)).get('result') or {})
    check('pájaro: las alas dibujadas encima no ensanchan el cuerpo', a1.get('quiebre', 99) < 8
          and min((o.get('Cuerpo') or {}).get('coveredPercent') or [0]) > 5, [a1, o.get('Cuerpo')])
    check('pájaro: alas curvadas sin modificadores y aleteando', a1.get('AlaI', {}).get('mods') == []
          and a1.get('AlaI', {}).get('verts', 0) > 400 and abs(a1.get('rot1', 9)) < 0.01 and abs(a1.get('rot5', 0)) > 5, a1)
    r = cli('build', '--file', ruta('pajaro.blend'), '--spec', os.path.join(REPO, 'examples', 'pajaro.json'))
    a2 = (cli('exec', '--file', ruta('pajaro.blend'), '--script', script('alas_pajaro.py', ALAS)).get('result') or {})
    check('pájaro: construir otra vez deja las alas igual', r.get('ok') and a2.get('AlaI') == a1.get('AlaI'), [a1, a2])
    r = cli('compare', '--file', ruta('pajaro.blend'), '--reference', os.path.join(REPO, 'examples', 'pajaro', 'perfil.png'),
            '--view', 'front', '--reference', os.path.join(REPO, 'examples', 'pajaro', 'frente.png'), '--view', 'right',
            '--ortho', '--engine', 'workbench', '--frame', '1', '--path', ruta('pajaro_cmp.png'))
    ious = [v.get('silhouetteIoU') or 0 for v in r.get('views', [])]
    check('pájaro: calza con las dos vistas (ortográfica)', len(ious) == 2 and min(ious) > 0.95, r.get('error') or ious)


def lumo():
    # 9. personaje (Lumo): cabeza con brillos en los ojos, brazos y patas cortos con punta redonda, orejas de canto
    #    que toman su profundidad de la otra vista, cara pegada como un calco, y un error que dice de qué objeto es
    LUMO = """
r = {}
o = bpy.data.objects['Cara']
r['cara'] = sorted(m.type for m in o.modifiers)
r['sub'] = max([m.levels for m in o.modifiers if m.type == 'SUBSURF'] or [0])
ys = [(bpy.data.objects['Orejas'].matrix_world @ v.co).y for v in bpy.data.objects['Orejas'].data.vertices]
r['orejas_y'] = [round(min(ys), 4), round(sum(ys) / len(ys), 4), round(max(ys), 4)]
s = bpy.context.scene
h = bpy.data.objects['HombroI']
s.frame_set(1)
r['rot1'] = round(math.degrees(h.rotation_euler.y), 2)
s.frame_set(5)
r['rot5'] = round(math.degrees(h.rotation_euler.y), 2)
result = r
"""
    r = cli('build', '--file', ruta('lumo.blend'), '--spec', os.path.join(REPO, 'examples', 'lumo.json'))
    check('build personaje sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    o = r.get('outlines') or {}
    c = o.get('Cuerpo') or {}
    check('personaje: cabeza y torso desde dos vistas', c.get('targetMet') and c.get('viewsMismatchPercent', 99) < 2, c)
    prof = {n: [t.get('depthFrom') for t in (o.get(n) or {}).get('strokes', []) if t['index'] in (o.get(n) or {}).get('picked', [])]
            for n in ('Orejas', 'Patas', 'BrazoI')}
    check('personaje: orejas y patas con profundidad de la otra vista', all(x is not None for n in ('Orejas', 'Patas') for x in prof[n])
          and prof['BrazoI'] == [None], prof)
    check('personaje: los brillos de los ojos por color', (o.get('Brillos') or {}).get('regions') == 2, o.get('Brillos'))
    l1 = cli('exec', '--file', ruta('lumo.blend'), '--script', script('lumo.py', LUMO)).get('result') or {}
    check('personaje: la cara subdividida y con las normales del cuerpo', l1.get('sub', 0) >= 1
          and 'DATA_TRANSFER' in l1.get('cara', []) and 'SHRINKWRAP' in l1.get('cara', []), l1)
    check('personaje: orejas de canto e inclinadas hacia atrás', l1.get('orejas_y', [0, 0, 1])[1] > 0.002
          and l1['orejas_y'][2] - l1['orejas_y'][0] < 0.03, l1)
    check('personaje: los brazos saludan desde el hombro', abs(l1.get('rot1', 9)) < 0.01 and abs(l1.get('rot5', 0)) > 5, l1)
    r = cli('compare', '--file', ruta('lumo.blend'), '--reference', os.path.join(REPO, 'examples', 'lumo', 'frente.png'),
            '--view', 'front', '--reference', os.path.join(REPO, 'examples', 'lumo', 'lado.png'), '--view', 'right',
            '--ortho', '--engine', 'workbench', '--frame', '1', '--path', ruta('lumo_cmp.png'))
    ious = [v.get('silhouetteIoU') or 0 for v in r.get('views', [])]
    check('personaje: calza con las dos vistas (ortográfica)', len(ious) == 2 and min(ious) > 0.95, r.get('error') or ious)
    with open(ruta('fantasma.json'), 'w', encoding='utf-8') as f:
        json.dump({'objects': [{'name': 'Fantasma', 'type': 'outline', 'image': os.path.join(REPO, 'examples', 'lumo', 'frente.png'),
                                'color': '#00ff00', 'colorTolerance': 0.02}]}, f)
    r = cli('build', '--file', ruta('fantasma.blend'), '--spec', ruta('fantasma.json'))
    check('un error de build dice de qué objeto es', not r.get('ok') and '«Fantasma»' in (r.get('error') or ''), r.get('error'))
    with open(ruta('tipeo.json'), 'w', encoding='utf-8') as f:
        json.dump({'objects': [{'name': 'Caja', 'type': 'cube', 'sise': 0.2, 'materail': 'X'}], 'animacion': []}, f)
    r = cli('build', '--file', ruta('tipeo.blend'), '--spec', ruta('tipeo.json'))
    avisos = ' | '.join(r.get('warnings') or [])
    check('una clave mal escrita avisa con la correcta', r.get('ok') and '¿size?' in avisos and '¿material?' in avisos
          and '¿animation?' in avisos, avisos)

    with open(ruta('tipeos.json'), 'w', encoding='utf-8') as f:
        json.dump({'scene': {'resolucion': [64, 64]}, 'materials': [{'name': 'Rojo', 'roughnes': 0.1}],
                   'objects': [{'name': 'Caja', 'type': 'cube', 'radius': 3, 'material': 'Rojo'},
                               {'name': 'Tapa', 'type': 'cube', 'size': 0.2, 'attach': {'to': 'Caja', 'side': 'top', 'ofset': 1}}],
                   'animation': [{'object': 'Caja', 'property': 'rotation',
                                  'motion': {'kind': 'oscillate', 'frequency': 1, 'amplitude': 5, 'fase': 9}}]}, f)
    r = cli('build', '--file', ruta('tipeos.blend'), '--spec', ruta('tipeos.json'))
    avisos = r.get('warnings') or []
    check('avisa en cada sección: escena, material, tipo, attach y motion', r.get('ok') and len(avisos) == 5
          and all(any(k in a for a in avisos) for k in ('¿resolution?', '¿roughness?', '«radius»', '¿offset?', '«fase»')),
          r.get('error') or avisos)
    with open(ruta('mitad.py'), 'w', encoding='utf-8') as f:
        f.write("""
antes = [o.name for o in bpy.data.objects]
try:
    ops.op_build({'removeDefaults': True, 'materials': [{'name': 'Nuevo'}], 'objects': [
        {'name': 'A', 'type': 'cube', 'parent': 'Nadie'}, {'name': 'B', 'type': 'cube'}],
        'animation': [{'object': 'B', 'motion': {'kind': 'oscillate', 'amplitude': 1}}]})
    error = ''
except Exception as e:
    error = str(e)
result = {'error': error, 'igual': antes == [o.name for o in bpy.data.objects] and 'Nuevo' not in bpy.data.materials}
""")
    r = cli('exec', '--file', ruta('mitad.blend'), '--script', ruta('mitad.py'))
    res = r.get('result') or {}
    check('un spec con errores los dice todos y no toca la escena', res.get('igual') and '2 errores' in res.get('error', '')
          and '«A»' in res['error'] and 'necesita frequency' in res['error'], r.get('error') or res)


def menta():
    # 10. figura de vinilo (Menta): patas cortas bajo un cuerpo redondo, partes elegidas por posición (near),
    #     un brazo casi horizontal que toma su profundidad de la otra vista y un pompón detectado como bola
    MENTA = """
r = {}
dg = bpy.context.evaluated_depsgraph_get()
for n in ('BrazoAdelante', 'BrazoSaluda', 'Pompon'):
    o = bpy.data.objects[n]
    me = o.evaluated_get(dg).to_mesh()
    vs = [o.matrix_world @ v.co for v in me.vertices]
    r[n] = [round(min(v.x for v in vs), 4), round(max(v.x for v in vs), 4), round(min(v.y for v in vs), 4),
            round(max(v.y for v in vs), 4), round(min(v.z for v in vs), 4), round(max(v.z for v in vs), 4)]
    o.evaluated_get(dg).to_mesh_clear()
result = r
"""
    r = cli('build', '--file', ruta('menta.blend'), '--spec', os.path.join(REPO, 'examples', 'menta.json'))
    check('build figura de vinilo sin avisos', r.get('ok') and not r.get('warnings'), r.get('error') or r.get('warnings'))
    o = r.get('outlines') or {}
    bolas = (o.get('Pompon') or {}).get('blobs', [])
    check('vinilo: el pompón sale como bola', len(bolas) == 1 and abs(bolas[0]['radius'] - 0.0166) < 0.001, bolas)
    patas = [t for t in (o.get('Patas') or {}).get('strokes', []) if t['index'] in (o.get('Patas') or {}).get('picked', [])]
    check('vinilo: patas cortas medidas y con profundidad', len(patas) == 2 and all(t['iou'] > 0.9 and t.get('depthFrom') is not None
                                                                                  for t in patas), patas)
    m1 = cli('exec', '--file', ruta('menta.blend'), '--script', script('menta.py', MENTA)).get('result') or {}
    # el brazo estirado llega adelante hasta donde lo dibuja la vista de costado (-0.345 del alto 1.12 → -0.077 m)
    check('vinilo: el brazo horizontal llega a su punta de costado', abs(m1.get('BrazoAdelante', [0] * 6)[2] + 0.077) < 0.004, m1)
    check('vinilo: near elige el brazo que saluda (a la derecha)', m1.get('BrazoSaluda', [0] * 6)[1] > 0.07, m1)
    r = cli('compare', '--file', ruta('menta.blend'), '--reference', os.path.join(REPO, 'examples', 'menta', 'frente.png'),
            '--view', 'front', '--reference', os.path.join(REPO, 'examples', 'menta', 'lado.png'), '--view', 'right',
            '--ortho', '--engine', 'workbench', '--frame', '1', '--path', ruta('menta_cmp.png'))
    ious = [v.get('silhouetteIoU') or 0 for v in r.get('views', [])]
    check('vinilo: calza con las dos vistas (ortográfica)', len(ious) == 2 and min(ious) > 0.95, r.get('error') or ious)


def nico():
    # 11. figura sobre su base (Nico): la base de otro color fuera de la figura (exclude), botas por color
    #     (views con color y pickFront), y el cuerpo pintado desde las vistas: pelo arriba, atrás y a los
    #     costados de la cara, la cara de piel y el impermeable amarillo
    NICO = """
import bmesh
o = bpy.data.objects['Cuerpo']
bm = bmesh.new()
bm.from_mesh(o.data)
mats = [m.name for m in o.data.materials]

def material_en(cond, clave):
    caras = [f for f in bm.faces if cond(f)]
    f = max(caras, key=clave)
    return mats[f.material_index]
alto = max(v.co.z for v in bm.verts)
r = {'nuca': material_en(lambda f: abs(f.calc_center_median().x) < 0.004 and f.calc_center_median().z > 0.6 * alto,
                         lambda f: f.calc_center_median().y),
     'cara': material_en(lambda f: abs(f.calc_center_median().x) < 0.004 and 0.58 * alto < f.calc_center_median().z < 0.68 * alto,
                         lambda f: -f.calc_center_median().y),
     'pecho': material_en(lambda f: abs(f.calc_center_median().x) < 0.004 and 0.3 * alto < f.calc_center_median().z < 0.42 * alto,
                          lambda f: -f.calc_center_median().y),
     'mats': mats}
# debajo y alrededor de los ojos (negros, parecidos al pelo) el cuerpo es de piel: si no, asoma un borde dentado
ojos = [bpy.data.objects['Ojos'].matrix_world @ v.co for v in bpy.data.objects['Ojos'].data.vertices]
r['bajoOjos'] = sorted({mats[f.material_index] for f in bm.faces if f.calc_center_median().y < 0 and
                        any((f.calc_center_median().x - p.x) ** 2 + (f.calc_center_median().z - p.z) ** 2 < 0.0005 ** 2 for p in ojos)})
# los anillos de la cara siguen una curva suave: sin costuras de lado a lado donde cambia el color
frente, cuantos = {}, {}
for v in bm.verts:
    z = round(v.co.z, 6)
    if 0.62 * alto < z < 0.86 * alto:
        cuantos[z] = cuantos.get(z, 0) + 1
        frente[z] = min(v.co.y, frente.get(z, 0))
# (solo los anillos enteros: en el borde del pelo hay vértices a otras alturas)
paso = sorted(z for z in frente if cuantos[z] >= 150)
ang = [math.degrees(math.atan2(frente[b] - frente[a], b - a)) for a, b in zip(paso, paso[1:])]
r['costura'] = round(max(abs(b - a) for a, b in zip(ang, ang[1:])), 2)
bm.free()
result = r
"""
    r = cli('build', '--file', ruta('nico.blend'), '--spec', os.path.join(REPO, 'examples', 'nico.json'))
    avisos = r.get('warnings') or []
    check('build figura sobre base sin avisos', r.get('ok') and not avisos, r.get('error') or avisos)
    o = r.get('outlines') or {}
    pintado = (o.get('Cuerpo') or {}).get('painted') or {}
    check('figura: el cuerpo pintado con los tres materiales', all(pintado.get(n, 0) > 1000 for n in ('Piel', 'Pelo', 'Impermeable')),
          pintado)
    botas = [(o.get(n) or {}).get('size') for n in ('BotaA', 'BotaB')]
    check('figura: las botas por su color, una en cada lado', all(b and 0.013 < b[0] < 0.018 for b in botas), botas)
    n1 = cli('exec', '--file', ruta('nico.blend'), '--script', script('nico.py', NICO)).get('result') or {}
    check('figura: pelo en la nuca, piel en la cara, impermeable en el pecho',
          (n1.get('nuca'), n1.get('cara'), n1.get('pecho')) == ('Pelo', 'Piel', 'Impermeable'), n1)
    check('figura: piel, no pelo, alrededor de los ojos', n1.get('bajoOjos') == ['Piel'], n1)
    check('figura: la cara sin costuras', n1.get('costura', 99) < 8, n1)
    r = cli('compare', '--file', ruta('nico.blend'), '--reference', os.path.join(REPO, 'examples', 'nico', 'frente.png'),
            '--view', 'front', '--reference', os.path.join(REPO, 'examples', 'nico', 'lado.png'), '--view', 'right',
            '--ortho', '--engine', 'workbench', '--path', ruta('nico_cmp.png'))
    ious = [v.get('silhouetteIoU') or 0 for v in r.get('views', [])]
    check('figura: calza con las dos vistas (ortográfica)', len(ious) == 2 and min(ious) > 0.95, r.get('error') or ious)


correr((base, farol, regadera, pajaro, lumo, menta, nico))

"""
Prueba de integración con un Blender abierto (con ventana): la conexión en vivo y la vuelta atrás de un
build que falla a mitad. Abre su propio Blender, con la configuración de fábrica y en otro puerto, y lo
cierra al terminar: no toca el que tenga abierto el usuario. En un servidor sin pantalla: xvfb-run.

    python tests/integration/vivo.py [carpeta_de_trabajo]
"""
import json
import os
import socket
import subprocess
import sys
import time

from comun import EJEMPLOS, REPO, check, cli, fallas, png, ruta, script, spec, terminar

sys.path.insert(0, os.path.join(REPO, 'addon', 'blender_steroids'))     # el paquete entero importa bpy
import puente  # noqa: E402


def puerto_libre():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


PUERTO = puerto_libre()
os.environ['BLENDER_STEROIDS_PORT'] = str(PUERTO)      # para blender-cli y para el Blender de la prueba

# falla a mitad: pasa la revisión del spec, pero la propiedad animada no existe
MAL = [{'object': 'Nuevo', 'property': 'noexiste', 'keys': [{'frame': 1, 'value': 1}]}]
NUEVO = {'name': 'Nuevo', 'type': 'sphere'}
VENTANA = '''
w = bpy.context.window_manager.windows[0]
def op(f, *a, **k):
    with bpy.context.temp_override(window=w, screen=w.screen):
        return f(*a, **k)
def modo(m):
    bpy.context.view_layer.objects.active = bpy.data.objects['A']
    bpy.data.objects['A'].select_set(True)
    if bpy.data.objects['A'].mode != m:
        op(bpy.ops.object.mode_set, mode=m)
    op(bpy.ops.ed.undo_push, message='prueba')
'''
ESTADO = '''
import bmesh
def verts(o):
    if o.type != 'MESH':
        return 0
    return len(bmesh.from_edit_mesh(o.data).verts) if o.mode == 'EDIT' else len(o.data.vertices)
result = {'objetos': {o.name: [round(x, 3) for x in o.location] + [verts(o), o.mode] for o in bpy.data.objects},
          'materiales': sorted(m.name for m in bpy.data.materials), 'colecciones': sorted(c.name for c in bpy.data.collections)}
'''


def ex(codigo):
    r = cli('exec', '--script', script('vivo_exec.py', codigo))
    return r.get('result') if r.get('ok') else r


def build(datos):
    return cli('build', '--spec', spec('vivo_spec.json', datos))


def pedido(clave=True, **campos):
    if clave:
        campos['clave'] = puente.leer_clave(PUERTO) if clave is True else clave
    return json.dumps(campos, ensure_ascii=False).encode('utf-8') + b'\n'


def crudo(texto):
    """Manda bytes cualquiera al puerto; devuelve lo que responda."""
    with socket.create_connection(('127.0.0.1', PUERTO), timeout=5) as s:
        s.sendall(texto)
        s.settimeout(20)
        d = b''
        try:
            while not d.endswith(b'\n'):
                c = s.recv(1 << 16)
                if not c:
                    break
                d += c
        except ConnectionError:
            pass
    return d


class SeCerro(Exception):
    pass


def sigue_abierto():
    if blender.poll() is not None:
        raise SeCerro('la ventana de Blender de la prueba se cerró (código %s): repite la prueba sin cerrarla' % blender.poll())


def conexion():
    r = cli('status')
    check('vivo: status ve el puente', r.get('bridge') is True, r)
    sigue_abierto()                          # sin él, launch abriría otro Blender que nadie cierra
    r = cli('launch')
    check('vivo: launch no abre otro si ya hay uno', r.get('ok') and r.get('already'), r)
    r = build({'removeDefaults': True, 'objects': [
        {'name': n, 'type': 'cube', 'size': 1, 'location': [i * 2, 0, 0]} for i, n in enumerate('ABC')]})
    check('vivo: build crea', r.get('ok') and r.get('mode') == 'live' and r['created'] == ['A', 'B', 'C'], r)
    crudo(b'GET / HTTP/1.1\r\n\r\n')
    crudo(b'[1, 2]\n')
    r = json.loads(crudo(pedido(cmd='nada')) or b'{}')
    check('vivo: un comando desconocido da error', r.get('ok') is False and 'nada' in r.get('error', ''), r)
    # un pedido de varios cientos de KB, con acentos: llega en muchos pedazos
    r = json.loads(crudo(pedido(cmd='exec', args={'code': 'result = len("%s")' % ('ñandú ' * 60000)})) or b'{}')
    check('vivo: basura en el puerto y un pedido grande no lo cuelgan', r.get('result') == 360000, r.get('error'))


def seguridad():
    codigo = {'code': "bpy.data.objects['A'].name = 'Intruso'"}
    for nombre, clave in (('sin clave', False), ('con otra clave', 'x' * 43)):
        r = json.loads(crudo(pedido(clave, cmd='exec', args=codigo)) or b'{}')
        check('vivo: %s no se ejecuta nada' % nombre, r.get('ok') is False and r.get('auth') is False
              and 'A' in ex(ESTADO)['objetos'], r)
    r = json.loads(crudo(pedido(False, cmd='ping')) or b'{}')
    check('vivo: sin clave no responde ni ping', not r.get('pong') and 'blender' not in r, r)
    # conexiones que no mandan nada: antes congelaban Blender 15 s cada una
    mudas = [socket.create_connection(('127.0.0.1', PUERTO), timeout=5) for _ in range(5)]
    mudas[0].sendall(b'{"cmd": ')
    t = time.time()
    r = json.loads(crudo(pedido(cmd='ping')) or b'{}')
    t = time.time() - t
    check('vivo: las conexiones mudas no congelan Blender', r.get('pong') and t < 5, [r, round(t, 2)])
    for s in mudas:
        s.close()
    # la clave guardada no es la de este Blender: el comando lo explica
    buena = puente.leer_clave(PUERTO)
    puente.guardar_clave(PUERTO, 'otra')
    try:
        st, doc, r = cli('status'), cli('doctor'), cli('info')
    finally:
        puente.guardar_clave(PUERTO, buena)
    check('vivo: con la clave equivocada, status, doctor e info dicen qué hacer', st.get('bridge') is False
          and st.get('bridgeError') and 'vuelve a abrir Blender' in r.get('hint', '')
          and any(c['check'] == 'puente' and not c['ok'] and 'clave' in c['detail'] for c in doc['checks']), [st, r])
    check('vivo: detener y activar el puente cambia la clave', reinicio(buena), puente.leer_clave(PUERTO) == buena)


def reinicio(vieja):
    """Como el botón del panel; en un timer, porque cerrar el puente corta el pedido que lo pide."""
    ex('''
def otra_vez():
    from blender_steroids import server
    server.stop()
    server.start()
bpy.app.timers.register(otra_vez, first_interval=0.3)
''')
    limite = time.time() + 15
    while time.time() < limite:
        if puente.leer_clave(PUERTO) not in (None, vieja) and cli('info').get('ok'):
            return json.loads(crudo(pedido(vieja, cmd='ping')) or b'{}').get('auth') is False
        time.sleep(0.3)
    return False


def vuelta_atras():
    ex("bpy.data.objects['A'].location.x = 0.7")        # un cambio que no quedó en el historial de deshacer
    for modo, casos in (
            ('OBJECT', {'toca': [{'name': 'A', 'type': 'cube', 'size': 3, 'location': [9, 9, 9]}, NUEVO], 'borra': [NUEVO]}),
            ('EDIT', {'toca': [{'name': 'A', 'type': 'cube', 'size': 3}, NUEVO], 'borra': [NUEVO]}),
            ('SCULPT', {'toca': [{'name': 'A', 'type': 'cube', 'size': 3}, NUEVO]})):
        for caso, objetos in casos.items():
            ex(VENTANA + 'modo(%r)\n' % modo + (
                "op(bpy.ops.mesh.select_all, action='SELECT'); op(bpy.ops.mesh.subdivide)\n"
                "op(bpy.ops.ed.undo_push, message='sub')" if modo == 'EDIT' else ''))
            antes = ex(ESTADO)
            r = build({'materials': [{'name': 'Rojo', 'color': '#f00'}], 'collections': ['Extra'], 'objects': objetos,
                       'delete': ['A'] if caso == 'borra' else [], 'animation': MAL})
            despues = ex(ESTADO)
            check('vivo: un build que falla vuelve atrás (%s, %s)' % (modo, caso), not r.get('ok')
                  and r.get('sceneChanged') is False and '«Nuevo»' in r.get('error', '') and antes == despues
                  and 'objetos' in antes, [r.get('error'), r.get('sceneChanged'), antes, despues])
    ex(VENTANA + "modo('OBJECT')")
    antes = ex(ESTADO)
    r = build({'objects': [{'name': 'Z', 'type': 'cube', 'parent': 'Nadie'}]})
    check('vivo: un spec con errores no toca nada', r.get('sceneChanged') is False and '«Nadie»' in r.get('error', '')
          and ex(ESTADO) == antes, r)
    r = build({'objects': [{'name': 'Otro', 'type': 'cube'}, {'name': 'B', 'location': [5, 5, 5]}]})
    hecho = ex(ESTADO)
    ex(VENTANA + 'op(bpy.ops.ed.undo)')
    check('vivo: un Ctrl+Z deshace un build entero', r.get('ok') and hecho != antes and ex(ESTADO) == antes, r)


def archivos():
    ex("bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = 200, 100")
    antes = ex(ESTADO + "result['camara'] = str(bpy.context.scene.camera)")
    r = cli('render', '--path', ruta('vivo.png'), '--engine', 'workbench', '--view', 'front')
    check('vivo: render sale de una copia y no cambia la escena', r.get('ok') and png(ruta('vivo.png')) == (200, 100)
          and ex(ESTADO + "result['camara'] = str(bpy.context.scene.camera)") == antes, r)
    antes = ex(ESTADO)
    r = cli('sound', '--path', ruta('vivo.wav'), '--frames', '1-48', '--spec', spec('vivo_son.json', {'tracks': [
        {'object': 'A', 'sound': 'wood', 'at': [12]}]}))
    check('vivo: sound sale de una copia y no cambia la escena', r.get('ok') and r['seconds'] == 2 and r['events'][0]['frame'] == 12
          and 'copia' in r.get('source', '') and os.path.exists(ruta('vivo.wav')) and ex(ESTADO) == antes, r)
    # cada llamada trabaja sobre una copia nueva: tiene que reconocer que es la misma escena
    orden = ('render', '--path', ruta('vivo_anim.png'), '--engine', 'workbench', '--view', 'front', '--animation', '--frames', '1-5')
    r, r2 = cli(*orden, '--estimate'), cli(*orden, '--resume')
    check('vivo: una animación se estima y se retoma desde el Blender abierto', r.get('ok') and r['remaining'] == 2
          and r2.get('ok') and r2['kept'] == 3 and r2['complete'], [r, r2])
    r = cli('save', '--path', ruta('vivo.blend'))
    check('vivo: save guarda', r.get('ok') and os.path.exists(ruta('vivo.blend')), r)
    build({'objects': [{'name': 'Despues', 'type': 'cube'}]})
    r = cli('open', '--path', ruta('vivo.blend'))
    objetos = (ex(ESTADO) or {}).get('objetos') or {}
    check('vivo: tras open sigue conectado, con lo guardado', r.get('ok') and 'A' in objetos and 'Despues' not in objetos,
          [r, objetos])


def esqueleto():
    """`rig` necesita el modo de edición: tiene que salir del que esté y dejar todo como lo encontró."""
    contar = ESTADO + '''
result['rig'] = [len(bpy.data.armatures), len(bpy.data.actions), sorted(o.name for o in bpy.data.objects if o.parent),
                 bpy.context.view_layer.objects.active.name, bpy.context.view_layer.objects.active.mode]
'''
    r = cli('build', '--spec', os.path.join(EJEMPLOS, 'brizna.json'))
    check('vivo: el ejemplo con esqueleto se arma', r.get('ok'), r.get('error'))
    ex("bpy.context.view_layer.objects.active = bpy.data.objects['A']\nbpy.ops.ed.undo_push(message='activo')")
    antes = ex(contar)
    with open(os.path.join(EJEMPLOS, 'brizna', 'esqueleto.json'), encoding='utf-8') as f:
        datos = json.load(f)
    ex(VENTANA + "modo('EDIT')")
    r = cli('rig', '--spec', spec('vivo_rig.json', datos))
    hecho = ex(contar)
    check('vivo: rig desde el modo de edición', r.get('ok') and len(r['clips']) == 5 and hecho['rig'][:2] == [1, 5]
          and hecho['rig'][3:] == ['A', 'OBJECT'], [r.get('error'), hecho.get('rig')])
    ex(VENTANA + 'op(bpy.ops.ed.undo)')
    check('vivo: un Ctrl+Z deshace el esqueleto entero', ex(contar)['rig'][:3] == antes['rig'][:3], [ex(contar)['rig'], antes['rig']])
    ex(VENTANA + "modo('OBJECT')")
    antes = ex(contar)
    datos['clips'][0]['walk']['step'] = 3
    r = cli('rig', '--spec', spec('vivo_rig_mal.json', datos))
    check('vivo: un paso imposible se dice sin tocar nada', r.get('sceneChanged') is False
          and 'demasiado largo' in r.get('error', '') and ex(contar) == antes, r)


def pelicula():
    """`shots` en el Blender abierto: la hoja se dibuja en una copia, y se deshace de una vez."""
    contar = ESTADO + """
s = bpy.context.scene
result['planos'] = [len(bpy.data.cameras), [[m.frame, m.camera.name] for m in s.timeline_markers], s.camera and s.camera.name, s.frame_current]
"""
    ex("s = bpy.context.scene\ns.frame_start, s.frame_end = 1, 60\nbpy.data.objects.new('Vacio', None)\n"
       "s.collection.objects.link(bpy.data.objects['Vacio'])\nbpy.ops.ed.undo_push(message='listo')")
    antes = ex(contar)
    pide = {'shots': [{'from': 1, 'of': 'Cabeza', 'size': 'wide'}, {'from': 31, 'of': 'Cabeza', 'size': 'detail', 'push': 0.2}]}
    r = cli('shots', '--spec', spec('vivo_planos.json', pide), '--sheet', ruta('vivo_hoja.png'))
    hecho = ex(contar)
    check('vivo: shots pone los planos y la hoja sale de una copia', r.get('ok') and png(ruta('vivo_hoja.png')) and hecho['planos'][1]
          == [[1, 'Plano 1'], [31, 'Plano 2']] and hecho['planos'][3] == antes['planos'][3], [r, hecho.get('planos')])
    ex(VENTANA + 'op(bpy.ops.ed.undo)')
    check('vivo: un Ctrl+Z deshace los planos', ex(contar) == antes, [ex(contar).get('planos'), antes.get('planos')])
    pide['shots'][1]['of'] = 'Vacio'
    r = cli('shots', '--spec', spec('vivo_planos_mal.json', pide))
    check('vivo: si un plano falla a la mitad, no queda ninguno', not r['ok'] and r.get('sceneChanged') is False and ex(contar) == antes,
          [r, ex(contar).get('planos')])


def sin_deshacer():
    # pedirle a Blender que deshaga con el deshacer global apagado lo cerraba
    ex('bpy.context.preferences.edit.use_global_undo = False')
    r = build({'objects': [NUEVO], 'animation': MAL})
    check('vivo: sin deshacer global avisa que quedó a medias', r.get('sceneChanged') is True and r.get('hint'), r)


exe = cli('status').get('blender')
if not exe:
    fallas.append({'vivo': 'no hay Blender (BLENDER_STEROIDS_BLENDER)'})
    terminar()
with open(ruta('vivo_consola.txt'), 'wb') as consola:
    blender = subprocess.Popen([exe, '--factory-startup', '--window-geometry', '40', '40', '800', '600',
                                '--python', os.path.join(REPO, 'addon', 'startup.py')],
                               stdout=consola, stderr=subprocess.STDOUT)
    try:
        limite = time.time() + 90
        while time.time() < limite and blender.poll() is None:
            try:
                if crudo(pedido(cmd='ping')):
                    break
            except OSError:
                time.sleep(0.5)
        for grupo in (conexion, seguridad, vuelta_atras, archivos, esqueleto, pelicula, sin_deshacer):
            try:
                sigue_abierto()
                grupo()
            except SeCerro as e:
                fallas.append({grupo.__name__: str(e)})
                break
            except Exception as e:
                fallas.append({grupo.__name__: '%s: %s' % (type(e).__name__, e)})
        check('vivo: Blender sigue abierto al final', blender.poll() is None, blender.poll())
    finally:
        blender.terminate()
        try:
            blender.wait(20)
        except subprocess.TimeoutExpired:
            blender.kill()
        # se cerró a la fuerza: la clave de este puerto de prueba se quedó guardada
        puente.borrar_clave(PUERTO, puente.leer_clave(PUERTO))
if fallas:
    with open(ruta('vivo_consola.txt'), encoding='utf-8', errors='replace') as f:
        fallas.append({'consola de Blender': f.read()[-1500:]})
terminar()

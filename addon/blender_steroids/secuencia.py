"""Dibujar una animación fotograma a fotograma, de modo que se pueda cortar y retomar, saber cuánto va a tardar y
encontrar los fotogramas defectuosos. Junto a los fotogramas queda un registro (`toma_render.json`) con lo que ya
está dibujado, de qué escena y cuánto costó.

Las cuentas (entero, repartir, sospechosos, resumen) no necesitan Blender: tests/test_secuencia.py."""
import hashlib
import json
import math
import os
import shutil
import sys
import time

ANCHO, ALTO = 160, 90            # con esto alcanza para ver un destello o un fotograma en negro


# ----------------------------------------------------------------------------------- cuentas

def entero(path):
    """¿La imagen se escribió completa? Un corte de luz puede dejar un PNG a medias que igual existe."""
    try:
        with open(path, 'rb') as f:
            cabeza = f.read(8)
            f.seek(0, 2)
            if f.tell() < 64:
                return False
            f.seek(-12, 2)
            cola = f.read()
    except OSError:
        return False
    if cabeza == b'\x89PNG\r\n\x1a\n':
        return cola[4:8] == b'IEND'
    return cabeza[:2] == b'\xff\xd8' and cola[-2:] == b'\xff\xd9'


def repartir(faltan, n=3):
    """El primero, el del medio y el último de los que faltan: los que mejor dicen cuánto va a tardar todo."""
    if len(faltan) <= n:
        return list(faltan)
    return [faltan[round(i * (len(faltan) - 1) / (n - 1))] for i in range(n)]


def sospechosos(vistas):
    """{fotograma: por qué} de los que no se parecen a sus vecinos cuando estos sí se parecen entre sí: un destello,
    una sombra que falta, un archivo malo. Un movimiento o un corte nunca se ven así. `vistas`: [(fotograma, imagen
    chica en grises de 0 a 255)] en orden."""
    import numpy as np
    out = {}
    dif = lambda a, b: float(np.abs(a - b).mean())
    for w in (1, 2):                                 # uno suelto, o dos seguidos
        for i in range(1, len(vistas) - w):
            a, b, z, c = vistas[i - 1][1], vistas[i][1], vistas[i + w - 1][1], vistas[i + w][1]
            lejos = min(dif(a, b), dif(z, c))
            if lejos > 1.0 and lejos > 2.5 * dif(a, c) and (w == 1 or dif(b, z) < lejos):
                for f, _ in vistas[i:i + w]:
                    out.setdefault(f, 'no se parece a los de antes y después (cambia %.1f de 255)' % lejos)
    lisas = [f for f, v in vistas if float(v.std()) < 0.4]
    if len(lisas) < len(vistas):                     # si todas son lisas, así es la escena
        for f in lisas:
            out[f] = 'todo de un solo color'
    return dict(sorted(out.items()))


def ritmo(segundos):
    """Segundos por fotograma: la mediana, sin el primero (que además prepara los materiales) si hay con qué."""
    s = sorted(segundos[1:] if len(segundos) > 1 else segundos)
    return s[len(s) // 2] if s else 0.0


def minutos(s):
    return round(s / 60, 1 if s >= 60 else 2)


# ----------------------------------------------------------------------------------- el registro

def _leer(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _escribir(path, datos):
    with open(path + '.part', 'w', encoding='utf-8') as f:
        json.dump(datos, f, ensure_ascii=False)
    for _ in range(20):                              # Windows no deja reemplazarlo mientras alguien lo lee
        try:
            return os.replace(path + '.part', path)
        except PermissionError:
            time.sleep(0.05)
    os.replace(path + '.part', path)


def programa(pid):
    """El nombre del programa que corre con ese número, o '' si ya no corre."""
    if not pid:
        return ''
    if sys.platform == 'win32':
        import ctypes
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x1000 | 0x100000, False, int(pid))
        if not h:
            return ''
        h = ctypes.c_void_p(h)
        try:
            if k.WaitForSingleObject(h, 0) == 0:     # ya terminó
                return ''
            largo, nombre = ctypes.c_ulong(1024), ctypes.create_unicode_buffer(1024)
            k.QueryFullProcessImageNameW(h, 0, nombre, ctypes.byref(largo))
            return os.path.basename(nombre.value).lower()
        finally:
            k.CloseHandle(h)
    try:
        with open('/proc/%d/comm' % pid) as f:
            return f.read().strip().lower()
    except OSError:
        pass
    try:
        os.kill(pid, 0)
        return 'blender'                             # macOS: corre, y no hay forma barata de saber qué es
    except OSError:
        return ''


# ----------------------------------------------------------------------------------- en Blender

def _valor(x):
    if isinstance(x, float):
        return '%.5g' % x
    if isinstance(x, (int, str, bool)) or x is None:
        return repr(x)
    try:
        return '[%s]' % ','.join(_valor(v) for v in x)
    except TypeError:
        return getattr(x, 'name', type(x).__name__)


def _propiedades(x, salvo=()):
    for p in x.bl_rna.properties:
        if p.identifier in salvo or p.type == 'COLLECTION' or p.identifier.startswith(('bl_', 'rna_')):
            continue
        try:
            yield '%s=%s' % (p.identifier, _valor(getattr(x, p.identifier)))
        except (AttributeError, TypeError, ValueError):
            continue


_AJENO = ('session_uid', 'users', 'is_library_indirect', 'is_evaluated', 'is_missing', 'is_runtime_data', 'tag',
          'use_fake_user', 'filepath', 'select', 'location_absolute', 'width', 'height', 'show_expanded', 'is_active')


def firma(s, fotogramas):
    """Un resumen de todo lo que cambia el dibujo: mallas, posiciones, materiales, luces, cámara, animación y ajustes.
    Si cambia, los fotogramas ya dibujados son de otra película."""
    import bpy
    from . import ops
    h = hashlib.md5()

    def pon(*xs):
        h.update('|'.join(str(x) for x in xs).encode('utf-8', 'replace') + b'\n')

    def nodos(nt):
        for n in sorted(nt.nodes, key=lambda n: n.name):
            pon(n.bl_idname, n.name, n.mute, *_propiedades(n, _AJENO + ('dimensions', 'location', 'color', 'hide', 'label', 'parent')))
            pon(*[_valor(getattr(e, 'default_value', None)) for e in n.inputs])
            if n.type == 'VALUE':
                pon(_valor(n.outputs[0].default_value))
            if getattr(n, 'color_ramp', None):
                pon(*['%.4g%s' % (e.position, _valor(e.color)) for e in n.color_ramp.elements])
            if getattr(n, 'node_tree', None):
                nodos(n.node_tree)
        pon(*sorted('%s.%s>%s.%s' % (l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                    for l in nt.links))

    def curvas(x):
        bag = ops._fcurve_bag(x) if getattr(x, 'animation_data', None) else None
        for fc in bag.fcurves if bag is not None else ():
            co = [0.0] * (2 * len(fc.keyframe_points))
            fc.keyframe_points.foreach_get('co', co)
            pon(x.name, fc.data_path, fc.array_index, _valor(co), {k.interpolation for k in fc.keyframe_points} if len(co) < 400 else '')

    r = s.render
    pon(r.engine, r.resolution_x, r.resolution_y, r.resolution_percentage, r.film_transparent, r.fps, r.fps_base, r.use_motion_blur,
        r.motion_blur_shutter, r.filter_size, r.image_settings.file_format, s.camera.name if s.camera else '')
    pon(*sorted('%d>%s' % (m.frame, m.camera.name) for m in s.timeline_markers if m.camera is not None))
    pon(*_propiedades(s.view_settings, ('curve_mapping',)))
    if r.engine == 'CYCLES':
        pon(s.cycles.samples)
    else:
        pon(*[_valor(getattr(s.eevee, k, None)) for k in ('taa_render_samples', 'use_raytracing', 'motion_blur_steps')])
        pon(*_propiedades(s.eevee.ray_tracing_options))
    if s.world:
        pon(*_propiedades(s.world, _AJENO))
        if s.world.node_tree:
            nodos(s.world.node_tree)
    objetos = sorted((o for o in s.objects if not o.hide_render), key=lambda o: o.name)
    mallas, materiales = set(), set()
    for o in objetos:
        pon(o.name, o.type, o.parent.name if o.parent else '', o.data.name if o.data else '')
        for m in o.modifiers:
            pon(m.name, *_propiedades(m, _AJENO + ('execution_time', 'persistent_uid')))
        materiales.update(x.material for x in o.material_slots if x.material)
        curvas(o)
        if o.data is None or o.data in mallas:
            continue
        mallas.add(o.data)
        curvas(o.data)
        if o.type == 'MESH':
            co = memoryview(bytearray(12 * len(o.data.vertices))).cast('f')
            o.data.vertices.foreach_get('co', co)
            h.update(co)
            pon(len(o.data.polygons))
        else:
            pon(*_propiedades(o.data, _AJENO))
    for m in sorted(materiales, key=lambda m: m.name):
        pon(m.name)
        if m.node_tree:
            nodos(m.node_tree)
            curvas(m.node_tree)
    antes = s.frame_current
    for f in repartir(list(fotogramas)):
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        for o in objetos:
            pon(f, *['%.4f' % (x + 0.0) for fila in o.evaluated_get(dg).matrix_world for x in fila])
    s.frame_set(antes)
    return h.hexdigest()


def _con_memoria(s):
    """¿Hay simulaciones que dependen de los fotogramas anteriores? Entonces no se puede saltar a uno cualquiera."""
    if s.rigidbody_world:
        return True
    return any(m.type in ('CLOTH', 'SOFT_BODY', 'FLUID', 'DYNAMIC_PAINT', 'PARTICLE_SYSTEM', 'NODES')
               for o in s.objects if not o.hide_render for m in o.modifiers)


def _chica(path):
    import bpy
    import numpy as np
    im = bpy.data.images.load(path, check_existing=False)
    try:
        if not im.size[0]:
            return None
        im.scale(ANCHO, ALTO)
        px = np.empty(ANCHO * ALTO * 4, np.float32)
        im.pixels.foreach_get(px)
    finally:
        bpy.data.images.remove(im)
    px = px.reshape(-1, 4)
    return px[:, :3].mean(1) * px[:, 3] * 255


def dibujar(s, path, ext, opciones, terminar=None):
    """Dibuja los fotogramas de la escena en `path_0001.ext`…

    opciones: resume (conservar lo ya dibujado de esta misma escena), redraw [fotogramas] (rehacer solo esos),
    estimate (dibujar tres y decir cuánto falta), maxMinutes (parar solo, en un buen lugar). `terminar(archivo)`:
    lo que se le hace a cada imagen antes de darla por buena."""
    import bpy
    from . import camara
    base = os.path.splitext(path)[0]
    archivo = lambda f: '%s_%04d%s' % (base, f, ext)
    registro = base + '_render.json'
    todos = list(range(s.frame_start, s.frame_end + 1, max(1, s.frame_step)))
    if not todos:
        raise ValueError('frames: el final (%d) es menor que el inicio (%d)' % (s.frame_end, s.frame_start))
    viejo, f0 = _leer(registro), firma(s, todos)
    if viejo.get('pid') != os.getpid() and 'blender' in programa(viejo.get('pid')):
        raise ValueError('Otro Blender todavía está dibujando esta animación (%d de %d). Espera a que termine o ciérralo, y '
                         'repite con -Resume' % (len(viejo.get('done', [])), len(viejo.get('frames', []))))
    rehacer = set(opciones.get('redraw') or ())
    sigue = bool(opciones.get('resume') or rehacer)
    if sigue and not viejo:
        raise ValueError('No hay nada que retomar en %s: dibújala primero sin -Resume' % (base + '_####' + ext))
    if sigue and viejo.get('scene') != f0:
        raise ValueError('La escena o los ajustes del render cambiaron desde los fotogramas que ya hay: mezclarlos daría una '
                         'película de dos mitades. Dibújala entera, sin -Resume')
    if rehacer - set(todos):
        raise ValueError('-Redraw: fuera de la animación (%d a %d): %s' % (todos[0], todos[-1], sorted(rehacer - set(todos))))
    hechos = {f for f in viejo.get('done', []) if entero(archivo(f))} - rehacer if sigue else set()
    faltan = [f for f in todos if f not in hechos]
    conservados = len(todos) - len(faltan)
    elegidos = repartir(faltan) if opciones.get('estimate') else faltan
    datos = {'scene': f0, 'pid': os.getpid(), 'frames': todos, 'done': sorted(hechos), 'secondsPerFrame': None}
    _escribir(registro, datos)
    tope = float(opciones['maxMinutes']) * 60 if opciones.get('maxMinutes') else None
    memoria, t0, costos, actual = _con_memoria(s), time.time(), [], None
    try:
        for f in elegidos:
            if tope is not None and costos and time.time() - t0 + ritmo(costos) > tope:
                break
            t = time.time()
            if memoria:
                for g in range(s.frame_start if actual is None else actual + 1, f):
                    s.frame_set(g)
            s.frame_set(f)
            camara.del_fotograma(s, f)
            actual = f
            # se dibuja con otro nombre: un fotograma con su nombre definitivo está siempre completo
            parte = '%s_parte%s' % (base, ext)
            s.render.filepath = parte
            bpy.ops.render.render(write_still=True)
            if terminar:
                terminar(parte)
            os.replace(parte, archivo(f))
            hechos.add(f)
            costos.append(time.time() - t)
            datos.update(done=sorted(hechos), secondsPerFrame=round(ritmo(costos), 2),
                         etaMinutes=minutos(ritmo(costos) * (len(todos) - len(hechos))))
            _escribir(registro, datos)
    finally:
        datos['pid'] = None
        _escribir(registro, datos)
    quedan = len(todos) - len(hechos)
    res = {'frames': [todos[0], todos[-1]], 'pattern': base + '_####' + ext, 'rendered': len(costos), 'kept': conservados,
           'remaining': quedan, 'complete': not quedan, 'log': registro}
    if costos:
        res['secondsPerFrame'] = round(ritmo(costos), 2)
    if quedan and costos:
        res['etaMinutes'] = minutos(ritmo(costos) * quedan)
        peso = sum(os.path.getsize(archivo(f)) for f in hechos) / len(hechos)
        libre = shutil.disk_usage(os.path.dirname(path) or '.').free
        res['diskNeededMB'] = math.ceil(peso * quedan / 1e6)
        if peso * quedan > libre * 0.9:
            res['warnings'] = ['No alcanza el disco: faltan unos %d MB y hay %d libres' % (peso * quedan / 1e6, libre / 1e6)]
    if not quedan:
        vistas = [(f, _chica(archivo(f))) for f in todos]
        malos = {f: 'no se puede abrir' for f, v in vistas if v is None}
        malos.update(sospechosos([(f, v) for f, v in vistas if v is not None]))
        res['suspicious'] = [{'frame': f, 'why': malos[f]} for f in sorted(malos)]
    return res

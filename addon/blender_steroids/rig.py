"""Lleva a Blender el esqueleto que calcula esqueleto.py: el armature, las piezas unidas a sus huesos y los
clips (una acción por clip, en su pista NLA). Repetir `rig` rehace lo suyo sin duplicar nada."""
import contextlib
import json

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import esqueleto as E
from . import choques, ops, superficies, validar

MODIFICADOR = 'bs_rig'
_EN_REPOSO = []                                      # lo que `en_reposo` tiene que devolver a su sitio


def _es_rig(o):
    return o.type == 'ARMATURE' and 'bs_rig' in o


def _capas():
    return bpy.context.view_layer


@contextlib.contextmanager
def en_reposo():
    """Los esqueletos hechos con `rig`, en reposo mientras dura: las piezas se miden y se colocan donde se
    modelaron, no donde las lleva la pose del fotograma actual."""
    antes = [(o, o.data.pose_position, o.matrix_basis.copy()) for o in bpy.data.objects if _es_rig(o)]
    for o, _, _ in antes:
        o.data.pose_position = 'REST'
        o.matrix_basis = Matrix()
    if antes:
        _capas().update()
    _EN_REPOSO.append(antes)
    try:
        yield
    finally:
        _EN_REPOSO.pop()
        for o, pose, m in antes:
            o.data.pose_position = pose
            o.matrix_basis = m
        if antes:
            _capas().update()


@contextlib.contextmanager
def en_pose():
    """Dentro de `en_reposo`, los esqueletos vuelven a moverse mientras dura: para medir por dónde pasa algo que va
    con ellos (el guía de un `follow`)."""
    quietos = _EN_REPOSO[-1] if _EN_REPOSO else []
    for o, pose, m in quietos:
        o.data.pose_position = pose
        o.matrix_basis = m
    try:
        yield
    finally:
        for o, _, _ in quietos:
            o.data.pose_position = 'REST'
            o.matrix_basis = Matrix()
        if quietos:
            _capas().update()


@contextlib.contextmanager
def _editando(arm):
    """Modo de edición del armature, y al salir la selección y el objeto activo de antes."""
    capa = _capas()
    activo, elegidos = capa.objects.active, [o for o in capa.objects if o.select_get()]
    with ops._ctx():
        if activo is not None and activo.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        capa.objects.active = arm
        bpy.ops.object.mode_set(mode='EDIT')
        try:
            yield arm.data.edit_bones
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
            for o in capa.objects:
                o.select_set(o in elegidos)
            capa.objects.active = activo


def _armature(nombre, coleccion):
    o = bpy.data.objects.get(nombre)
    if o is not None and not _es_rig(o):
        raise ValueError('Ya hay un objeto «%s» que no es un esqueleto de rig: usa otro name' % nombre)
    nuevo = o is None
    if nuevo:
        o = bpy.data.objects.new(nombre, bpy.data.armatures.new(nombre))
        o['bs_rig'] = 1
        ops._move_to(o, ops._collection(coleccion))
        o.show_in_front = True
        o.data.display_type = 'STICK'
    elif coleccion:
        ops._move_to(o, ops._collection(coleccion))
    _capas().update()
    if o.name not in _capas().objects:
        raise ValueError('El esqueleto «%s» está en una colección excluida de la vista: actívala' % nombre)
    o.hide_viewport = False
    o.hide_set(False)
    return o, nuevo


def _poner_huesos(arm, lista):
    with _editando(arm) as eb:
        for b in list(eb):
            eb.remove(b)
        for h in lista:
            b = eb.new(h['name'])
            b.head, b.tail = Vector(h['head']), Vector(h['tail'])
            d = E.unidad(h['tail'] - h['head'])
            # el eje X del hueso queda de lado: doblar un codo o una rodilla a mano es girar en X
            b.align_roll(Vector((0, 0, 1) if abs(d[1]) > 0.7 else (0, -1, 0)))
            if h['parent']:
                b.parent = eb[h['parent']]
                b.use_connect = h['name'] != 'hips' and (b.head - b.parent.tail).length < 1e-6
            b.use_deform = h['name'] != 'root'
    for pb in arm.pose.bones:
        pb.rotation_mode = 'QUATERNION'
        pb.matrix_basis = Matrix()


# ----------------------------------------------------------------------------------- piezas

def _soltar(o):
    """Quita lo que puso un rig anterior, dejando la pieza donde está (el armature tiene que estar en reposo)."""
    m = o.modifiers.get(MODIFICADOR)
    if m is not None:
        o.modifiers.remove(m)
    for n in json.loads(o.get('bs_rig_grupos', '[]')):
        g = o.vertex_groups.get(n)
        if g is not None:
            o.vertex_groups.remove(g)
    for mod, de in json.loads(o.get('bs_rig_ejes', '{}')).items():
        eje = bpy.data.objects.get(_eje(o, mod))
        if o.modifiers.get(mod) is not None and bpy.data.objects.get(de) is not None:
            o.modifiers[mod].mirror_object = bpy.data.objects[de]
        if eje is not None:
            bpy.data.objects.remove(eje, do_unlink=True)
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
    if superficies.REPOSO in o:
        o.add_rest_position_attribute = False
    for k in ('bs_rig_pieza', 'bs_rig_grupos', 'bs_rig_ejes', superficies.REPOSO):
        if k in o:
            del o[k]


def _colgar(o, arm, hueso=None):
    """Emparenta sin mover la pieza ni cambiar su location/rotation/scale: así repetir `build` la deja en su sitio."""
    mundo, base = o.matrix_world.copy(), o.matrix_basis.copy()
    o.parent = arm
    padre = arm.matrix_world.copy()
    if hueso:
        o.parent_type, o.parent_bone = 'BONE', hueso
        b = arm.data.bones[hueso]
        padre = padre @ b.matrix_local @ Matrix.Translation((0, b.length, 0))
    else:
        o.parent_type = 'OBJECT'
    o.matrix_parent_inverse = padre.inverted() @ mundo @ base.inverted()
    o.matrix_basis = base


def _blanda(o, arm, esq, cadena, avisos):
    """Una malla que se dobla entre varios huesos: un grupo de vértices por hueso y el modificador Armature."""
    if o.data.users > 1:
        o.data = o.data.copy()                       # los pesos van en la malla: no tocar la de otro objeto
    puntos = [tuple(o.matrix_world @ v.co) for v in o.data.vertices]
    w, secas = E.pesos(puntos, [esq.h[n] for n in cadena])
    if secas:
        avisos.append('«%s»: no tiene vértices cerca de donde nace %s, así que ahí no se va a doblar bien: hazla con más '
                      'cortes (steps, segments o rings)' % (o.name, ' ni '.join(secas)))
    propios = []
    espejo = any(m.type == 'MIRROR' for m in o.modifiers)
    for i, n in enumerate(cadena):
        g = o.vertex_groups.get(n) or o.vertex_groups.new(name=n)
        propios.append(n)
        g.remove(range(len(puntos)))
        for v, x in enumerate(w[:, i]):
            if x > 1e-4:
                g.add([v], float(x), 'REPLACE')
        otro = n[:-1] + ('R' if n.endswith('.L') else 'L')
        if espejo and E._lado(n) and otro in esq.h and otro not in cadena:
            # el modificador Mirror cambia .L por .R en la mitad espejada, si el grupo existe
            if o.vertex_groups.get(otro) is None:
                o.vertex_groups.new(name=otro)
            propios.append(otro)
    m = o.modifiers.new(MODIFICADOR, 'ARMATURE')
    m.object = arm
    m.use_vertex_groups, m.use_bone_envelopes = True, False
    o['bs_rig_grupos'] = json.dumps(propios)
    # el patrón de un material con surface se lee en la forma de reposo: no resbala al doblar la pieza
    o.add_rest_position_attribute = True
    o[superficies.REPOSO] = 1.0


def _usados(o):
    """(modificador, objeto) de cada objeto que usan los modificadores de la pieza."""
    for m in o.modifiers:
        for p in m.bl_rna.properties:
            if p.type == 'POINTER' and p.fixed_type.identifier == 'Object':
                x = getattr(m, p.identifier)
                if x is not None and not _es_rig(x):
                    yield m, x


def _eje(o, mod):
    return 'bs_eje_%s_%s' % (o.name, mod)


def _acompanar(o, arm, partes, hueso, avisos):
    """Los modificadores miden contra otros objetos, que también se van a mover. Los que no se ven (cortadores de
    boolean, ejes de un mirror) van con la pieza; si un mirror usa otra pieza que se ve, su eje se copia a un vacío
    que va con esta. `hueso`: el de la pieza, o None si es blanda (se arma en reposo y después se dobla)."""
    ejes = {}
    for m, x in list(_usados(o)):
        if x.name not in partes and x.parent is None and (x.type == 'EMPTY' or x.hide_render):
            _colgar(x, arm, hueso)
            x['bs_rig_pieza'] = arm.name
        elif hueso and partes.get(x.name) == hueso:
            continue                                 # van juntas
        elif m.type == 'MIRROR':
            e = bpy.data.objects.new(_eje(o, m.name), None)
            e.empty_display_size = 0.05
            ops._move_to(e, o.users_collection[0])
            e.matrix_world = x.matrix_world.copy()
            _capas().update()
            _colgar(e, arm, hueso)
            ejes[m.name] = x.name
            m.mirror_object = e
        elif x.name in partes:
            avisos.append('«%s»: su modificador %s usa «%s», que se mueve con otro hueso: puede cambiar de forma al animar'
                          % (o.name, m.name, x.name))
    if ejes:
        o['bs_rig_ejes'] = json.dumps(ejes)


def _unir(arm, esq, partes, avisos):
    """Une cada pieza a sus huesos: rígida (cuelga del hueso) o blanda. Devuelve los nombres de unas y otras."""
    rigidas, blandas = [], []
    for n, b in partes.items():
        o, cadena = bpy.data.objects[n], b if isinstance(b, list) else [b]
        if o == arm:
            raise ValueError('«%s» es el propio esqueleto: no puede ser una de sus piezas' % n)
        # con un Mirror, la otra mitad es del otro lado: colgada de un hueso iría entera con este
        doble = o.type == 'MESH' and E._lado(cadena[0]) and any(m.type == 'MIRROR' for m in o.modifiers)
        blanda = len(cadena) > 1 or doble
        _acompanar(o, arm, partes, None if blanda else cadena[0], avisos)
        _colgar(o, arm, None if blanda else cadena[0])
        if blanda:
            _blanda(o, arm, esq, cadena, avisos)
            hijos = [c.name for c in o.children if c.name not in partes and not c.hide_render]
            if hijos and not doble:
                avisos.append('«%s» se dobla, pero lo que cuelga de ella no se dobla con ella: pon en parts el hueso de %s'
                              % (n, ', '.join(hijos)))
        o['bs_rig_pieza'] = arm.name
        (blandas if blanda else rigidas).append(n)
    _capas().update()
    return rigidas, blandas


def _sueltas(arm):
    """Las mallas que se ven y no van con el esqueleto (el piso, una base… o una pieza olvidada)."""
    out = []
    for o in ops._scene().objects:
        p = o
        while p is not None and p != arm:
            p = p.parent
        if p is None and o.type in ('MESH', 'CURVE', 'FONT') and not o.hide_render and o.display_type not in ('WIRE', 'BOUNDS'):
            out.append(o.name)
    return out


# ----------------------------------------------------------------------------------- clips

def _borrar_clips(arm):
    ad = arm.animation_data
    if ad:
        ad.action = None
        for t in [t for t in ad.nla_tracks if any(s.action and s.action.get('bs_rig') == arm.name for s in t.strips)]:
            ad.nla_tracks.remove(t)
    for a in [a for a in bpy.data.actions if a.get('bs_rig') == arm.name]:
        bpy.data.actions.remove(a)


def _usar(ad, accion):
    ad.action = accion
    if hasattr(ad, 'action_slot') and ad.action_slot is None and accion.slots:
        ad.action_slot = accion.slots[0]             # 4.4+: la acción trae una ranura por objeto


def _hornear(arm, nombre, fotos):
    """Una acción con un fotograma por clave en cada hueso que se mueve."""
    accion = bpy.data.actions.new(nombre)
    accion['bs_rig'] = arm.name
    accion.use_fake_user = True
    ad = arm.animation_data_create()
    ad.action = accion
    reposo = {pb.name: pb.bone.matrix_local.to_3x3() for pb in arm.pose.bones}
    quietos = {n for n in reposo if all(n not in g or abs(g[n] - E.np.eye(3)).max() < 1e-9 for _, g, _ in fotos)}
    movidos = {n for _, _, m in fotos for n in m}
    antes = {}
    for f, giros, mueve in fotos:
        for pb in arm.pose.bones:
            n, r = pb.name, reposo[pb.name]
            # todo hueso lleva al menos la primera clave: al cambiar de clip no se queda con la pose del otro
            if n in quietos and f != fotos[0][0]:
                continue
            g = Matrix([list(map(float, x)) for x in giros[n]]) if n in giros else Matrix.Identity(3)
            q = (r.inverted() @ g @ r).to_quaternion()
            if n in antes and antes[n].dot(q) < 0:
                q = Quaternion([-c for c in q])      # q y -q son el mismo giro: que la curva no dé la vuelta larga
            antes[n] = q
            pb.rotation_quaternion = q
            pb.keyframe_insert('rotation_quaternion', frame=f, group=n)
        for n in ('root', 'hips'):
            if n in movidos or f == fotos[0][0]:
                pb = arm.pose.bones[n]
                pb.location = reposo[n].inverted() @ Vector([float(c) for c in mueve.get(n, (0, 0, 0))])
                pb.keyframe_insert('location', frame=f, group=n)
    for fc in ops._fcurve_bag(arm).fcurves:
        for k in fc.keyframe_points:
            k.interpolation = 'LINEAR'
    return accion


def _pista(arm, accion, desde):
    """La acción en su propia pista NLA silenciada: así el archivo y los exportadores llevan todos los clips."""
    ad = arm.animation_data
    t = ad.nla_tracks.new()
    t.name = accion.name
    s = t.strips.new(accion.name, int(desde), accion)
    if hasattr(s, 'action_slot') and s.action_slot is None and accion.slots:
        s.action_slot = accion.slots[0]
    t.mute = True


def _suelas(esq, arm, partes):
    """{lado: puntos de la suela en reposo} de las piezas que cuelgan de cada pie, y todo lo que cuelga de ellas."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = {}
    for l in E.LADOS:
        nombres = [n for n, b in partes.items() if 'foot.' + l in (b if isinstance(b, list) else [b])]
        pts = []
        for n in nombres:
            for o in [bpy.data.objects[n]] + list(bpy.data.objects[n].children_recursive):
                if o.type != 'MESH' or o.hide_render:
                    continue
                e = o.evaluated_get(dg)
                me = e.to_mesh()
                pts += [tuple(e.matrix_world @ v.co) for v in me.vertices]
                e.to_mesh_clear()
        if pts:
            # basta lo de abajo: lo que puede tocar el piso al cabecear el pie
            z = min(p[2] for p in pts)
            alto = max(esq.h['foot.' + l]['head'][2] - z, 1e-3)
            out[l] = E.np.array([p for p in pts if p[2] <= z + alto])
    return out


def _medir(arm, esq, fotos, info, suelas):
    """Con el esqueleto ya en Blender: lo más bajo de las suelas y cuánto patina el pie de apoyo."""
    s = ops._scene()
    piso = min((float(p[:, 2].min()) for p in suelas.values()), default=0.0)
    bajo, apoyado, patina, antes = [], [], 0.0, {}
    for (f, _, _), apoyo in zip(fotos, info['_apoyo']):
        s.frame_set(f)
        zs = []
        for l in E.LADOS:
            pb = arm.pose.bones['foot.' + l]
            m = arm.matrix_world @ pb.matrix @ pb.bone.matrix_local.inverted()
            b = m @ Vector(info['_borde'][l])
            if l in apoyo and l in antes:
                patina = max(patina, (b - antes[l]).xy.length)
            if l in apoyo:
                antes[l] = b
            else:
                antes.pop(l, None)
            if l in suelas:
                m3, t = E.np.array(m.to_3x3()), E.np.array(m.translation)
                zs.append(float((suelas[l] @ m3.T + t)[:, 2].min()))
        if zs:
            bajo.append(min(zs) - piso)
            if apoyo:                                # al correr o saltar, en el aire no hay ninguno en el piso
                apoyado.append(min(zs) - piso)
    res = {'footMinZ': round(min(bajo), 4), 'footMaxGap': round(max(apoyado), 4)} if apoyado else {}
    if info['_fijo']:                                # en el lugar, el pie de apoyo se desliza a propósito
        res['footSlide'] = round(patina, 4)
    return res


def _visibles():
    return [o for o in ops._scene().objects if o.type == 'MESH' and not o.hide_render
            and o.display_type not in ('WIRE', 'BOUNDS')]


def _fps():
    r = ops._scene().render
    return r.fps / r.fps_base


def _clips(arm, esq, spec, avisos):
    s, hechos, acciones, rangos, pasos = ops._scene(), [], {}, {}, {}
    suelas = _suelas(esq, arm, spec['parts'])
    listos = []
    for c in spec.get('clips') or []:
        try:
            fotos, info, av = E.fotogramas(esq, c, spec['clips'], spec.get('poses'), suelas, _fps())
        except validar.SpecInvalido as e:            # a esta altura la escena ya cambió: no es un error de revisión
            raise ValueError(str(e))
        if 'sequence' not in c:                      # lo de los clips que lleva ya se dijo en cada uno
            avisos += ['clip «%s»: %s' % (c['name'], a) for a in av]
        listos.append((c['name'], fotos, info))
    revision = choques.Revision(_visibles(), float(E.np.ptp([h['head'][2] for h in esq.lista] + [esq.h['head']['tail'][2]]))) \
        if listos else None                          # con las piezas todavía en reposo
    _borrar_clips(arm)
    arm.data.pose_position = 'POSE'
    for nombre, fotos, info in listos:
        a = acciones[nombre] = _hornear(arm, nombre, fotos)
        rangos[nombre] = (fotos[0][0], fotos[-1][0])
        r = {'name': a.name, 'frames': list(rangos[nombre])}
        if info:
            r.update({k: v for k, v in info.items() if not k.startswith('_')})
            r.update(_medir(arm, esq, fotos, info, suelas))
        pasos[a.name] = E.pisadas(esq, fotos, suelas, info)
        if pasos[a.name]:
            r['footsteps'] = pasos[a.name]
        # de lo que se repite basta un ciclo; lo demás se mira entero, con el último fotograma incluido
        fin = fotos[0][0] + info['_cicla'] if info and info['_cicla'] else fotos[-1][0]
        r['collisions'] = revision.medir(range(fotos[0][0], fin + 1))
        avisos += ['clip «%s»: %s' % (nombre, choques.texto(c)) for c in r['collisions'] if not c['joined']]
        hechos.append(r)
    arm['bs_pasos'] = json.dumps(pasos, ensure_ascii=False)    # los lee `sound`
    if acciones:
        arm.animation_data.action = None
        for n, a in acciones.items():
            _pista(arm, a, rangos[n][0])
        activo = spec.get('active') or listos[0][0]
        _usar(arm.animation_data, acciones[activo])
        s.frame_start, s.frame_end = rangos[activo]
        if (next(i for n, _, i in listos if n == activo) or {}).get('_cicla'):
            s.frame_end -= 1                         # la última clave repite la primera: al reproducir en bucle no se ve doble
        s.frame_set(s.frame_start)
        return hechos, activo
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix()
    return hechos, None


# ----------------------------------------------------------------------------------- la operación

def _hacer(spec, avisos):
    lista = E.huesos(spec['joints'], spec.get('extra'))
    esq = E.Esqueleto(lista)
    nombre = spec.get('name', 'Esqueleto')
    s = ops._scene()
    fotograma = s.frame_current
    with en_reposo():
        arm, nuevo = _armature(nombre, spec.get('collection'))
        arm.data.pose_position = 'REST'
        _capas().update()
        for o in bpy.data.objects:                   # antes de mover los huesos: las piezas irían con ellos
            if o.get('bs_rig_pieza') == arm.name:
                _soltar(o)
        _poner_huesos(arm, lista)
        _capas().update()
        rigidas, blandas = _unir(arm, esq, spec['parts'], avisos)
        hechos, activo = _clips(arm, esq, spec, avisos)
    arm.data.pose_position = 'POSE'
    if activo is None:
        s.frame_set(fotograma)
    _capas().update()
    res = {'rig': arm.name, 'created': nuevo, 'bones': [h['name'] for h in lista], 'rigid': len(rigidas), 'soft': blandas,
           'clips': hechos, 'active': activo, 'unbound': _sueltas(arm)}
    if avisos:
        res['warnings'] = avisos
    ops._deshacer('rig')
    return res


def op_rig(spec):
    """Le pone esqueleto a un personaje de dos piernas hecho de piezas y le hace sus clips. El spec:
    skills/blender-model/references/esqueleto.md."""
    errores, avisos = E.revisar(spec, [o.name for o in bpy.data.objects], [o.name for o in bpy.data.objects if o.type == 'MESH'])
    validar.exigir(errores)
    esq = E.Esqueleto(E.huesos(spec['joints'], spec.get('extra')))
    for c in spec.get('clips') or []:
        try:
            E.marcha(esq, c, None, _fps())           # un paso o un salto imposible se dice antes de tocar nada
        except validar.SpecInvalido as e:
            errores.append('clips «%s» %s' % (c['name'], e))
    validar.exigir(errores)
    return ops._o_nada('rig', _hacer, spec, avisos)


def despues_de_build(avisos):
    """Avisa si `build` rehizo la malla de una pieza blanda: los pesos iban en la malla anterior."""
    for o in bpy.data.objects:
        for mod in json.loads(o.get('bs_rig_ejes', '{}')):
            # build vuelve a poner el objeto del spec: el eje copiado sigue siendo el que sirve
            if o.modifiers.get(mod) is not None and bpy.data.objects.get(_eje(o, mod)) is not None:
                o.modifiers[mod].mirror_object = bpy.data.objects[_eje(o, mod)]
        if 'bs_rig_grupos' in o and o.type == 'MESH' and (
                o.modifiers.get(MODIFICADOR) is None or not any(v.groups for v in o.data.vertices)):
            avisos.append('«%s» es una pieza blanda y su malla se rehízo: repite `rig` para que vuelva a seguir al '
                          'esqueleto' % o.name)

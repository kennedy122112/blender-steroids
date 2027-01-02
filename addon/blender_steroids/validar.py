"""Revisa un spec de `build` entero antes de tocar la escena, sin Blender: errores (lo que seguro va a
fallar: un objeto que no existe, un movimiento sin frecuencia) y avisos (claves que nadie lee, casi
siempre un error de tipeo). Se prueba con tests/test_validar.py.

Las claves de cada sección están escritas aquí. Una clave nueva en ops.py se agrega también aquí: si
falta, un ejemplo o el smoke que la use dará un aviso y la prueba lo dirá."""
import difflib

try:
    from . import camara, dynamics, formato, superficies
except ImportError:              # fuera del add-on (los tests) se carga suelto
    import camara
    import dynamics
    import formato
    import superficies


def _k(s):
    return frozenset(s.split())


SPEC = _k('removeDefaults scene materials collections objects animation delete sheet')
ESCENA = _k('engine resolution percentage fps frames samples transparent viewTransform look unitScale world '
            'exposure motionBlur reflections')
MUNDO = _k('color strength hdri turn background')
# los que trae Blender (libres, CC0): se piden por su nombre y no hay que descargar nada
HDRI_DE_BLENDER = ('studio', 'interior', 'courtyard', 'city', 'forest', 'sunrise', 'sunset', 'night')
MATERIAL = _k('name color metallic roughness ior alpha transmission emission emissionStrength coat sheen '
              'subsurface specular texture maps textureScale pixels surface')
MAPAS = _k('color roughness metallic ao normal')
PIXELES = _k('rows palette plane axes repeat')
COLECCION = _k('name parent')
HOJA = _k('front side') | frozenset(formato.HOJA_COMUNES)
ATTACH = _k('to side at offset align anchor project spin wrap')
ON_SURFACE = _k('to side offset')
CLAVES = _k('object property interpolation keys')
MOTION = _k('object property axis frames base motion')
FOTOGRAMA = _k('frame value')

# lo que acepta cualquier objeto, y lo propio de cada tipo
COMUNES = _k('name type location rotation scale dimensions origin material materials faceMaterials '
             'collection parent smooth hidden hideRender display lookAt track cutter modifiers attach')
_IMAGEN = 'threshold exclude excludeTolerance color colorTolerance thin height'
TIPOS = {
    'cube': _k('size'),
    'plane': _k('size xSegments ySegments'),
    'uv_sphere': _k('radius segments rings'),
    'ico_sphere': _k('radius subdivisions'),
    'cylinder': _k('radius radius2 depth segments'),
    'circle': _k('radius segments fill'),
    'torus': _k('majorRadius minorRadius segments minorSegments'),
    'monkey': _k(''),
    'tube': _k('points curve steps radii radius flat twist up cap segments onSurface'),
    'lathe': _k('profile image width height tolerance side threshold range profileRings segments cap'),
    'superellipsoid': _k('size roundness segments rings'),
    'blobby': _k('balls resolution threshold'),
    'membrane': _k('root tip fingers scallop bend bones rings thickness'),
    'decal': _k('size segments thickness'),
    'mesh': _k('vertices edges faces'),
    'outline': _k(_IMAGEN + ' image points holes thickness width tolerance method plane output resolution '
                  'pick inView view'),
    'views': _k(_IMAGEN + ' front side top tolerance roundness segments rings cap paint paintRefine '
                'pickFront pickSide over'),
    'stroke': _k(_IMAGEN + ' image view front side pick near blobs flat segments'),
    'hand': _k('holds at arm hand palm grip size curl'),
    'text': _k('text size extrude bevelDepth align alignY'),
    'light': _k('light energy color size sizeY spread spotSize spotBlend'),
    'camera': _k('lens ortho orthoScale clipEnd focus fstop active frame view margin handheld'),
    'empty': _k('size'),
}
TIPOS.update(grid=TIPOS['plane'], sphere=TIPOS['uv_sphere'], cone=TIPOS['cylinder'])
_TODAS = COMUNES.union(*TIPOS.values())

_M = 'kind step maxAbs '
MOVIMIENTOS = {
    'oscillate': _k(_M + 'frequency amplitude phase offset'),
    'noise': _k(_M + 'frequency amplitude seed offset'),
    'spring': _k(_M + 'frequency dampingRatio mass stiffness damping initial velocity force'),
    'pendulum': _k(_M + 'length initial velocity damping gravity'),
    'follow': _k(_M + 'leader leaderAxis frequency dampingRatio gain'),
    'fall': _k(_M + 'height bounce gravity delay'),
    'rock': _k(_M + 'initial radius keep gravity delay'),
    'snap': _k(_M + 'initial duration bounce delay'),
    'slide': _k(_M + 'velocity friction gravity delay'),
    'knock': _k(_M + 'leader frequency dampingRatio gain'),
}
# propiedades de un modificador que son el nombre de otro objeto
_MOD_OBJETOS = ('object', 'mirrorObject', 'target', 'offsetObject')


class SpecInvalido(ValueError):
    """El spec tiene errores: no se tocó la escena."""


def _agarre():
    # agarre usa SpecInvalido: se carga recién al revisar una mano
    try:
        from . import agarre
    except ImportError:
        import agarre
    return agarre


def parecida(k, opciones):
    cerca = difflib.get_close_matches(str(k), sorted(opciones), 1, 0.75)
    return ' (¿%s?)' % cerca[0] if cerca else ''


class _Revision:
    def __init__(self, objetos, base_dir, fps, fps_base):
        self.objetos, self.base_dir, self.fps, self.fps_base = objetos, base_dir, fps, fps_base
        self.errores, self.avisos = [], []
        self.nuevos, self.golpean = set(), set()     # objetos que crea el spec, y los que ya dieron un golpe

    def error(self, donde, texto):
        self.errores.append('%s: %s' % (donde, texto))

    def dic(self, d, donde, conocidas, obligatorias=(), nota=''):
        """`d` tiene que ser un objeto JSON con las `obligatorias`; las claves que no están en
        `conocidas` avisan. Devuelve si se puede seguir revisando por dentro."""
        if not isinstance(d, dict):
            self.error(donde, 'tiene que ser un objeto { … }, no %r' % (d,))
            return False
        for k in d:
            if not k.startswith('_') and k not in conocidas:
                self.avisos.append('%s: «%s» no es una clave que se use%s%s; se ignora'
                                   % (donde, k, nota, parecida(k, conocidas)))
        faltan = [k for k in obligatorias if d.get(k) is None]
        for k in faltan:
            self.error(donde, 'falta «%s»' % k)
        return not faltan

    def lista(self, spec, clave):
        v = spec.get(clave)
        if v is None:
            return []
        if not isinstance(v, list):
            self.error(clave, 'tiene que ser una lista [ … ]')
            return []
        return v

    def existe(self, nombre, donde, clave):
        if nombre not in self.objetos:
            self.error(donde, '%s: no existe el objeto «%s»%s' % (clave, nombre, parecida(nombre, self.objetos)))

    def imagen(self, p, donde):
        try:
            formato.ruta(p, self.base_dir)
        except (OSError, TypeError) as e:
            self.error(donde, str(e))

    # ------------------------------------------------------------------------------- secciones

    def escena(self, cfg):
        if not self.dic(cfg, 'scene', ESCENA):
            return
        if cfg.get('fps') is not None:
            self.fps = cfg['fps']
        mb = cfg.get('motionBlur')
        if mb is not None and not isinstance(mb, bool) and not (isinstance(mb, (int, float)) and 0 <= mb <= 4):
            self.error('scene', 'motionBlur es true, false o cuánto del fotograma está abierto el obturador (0.5 es el del '
                                'cine, 180°), no %r' % (mb,))
        w = cfg.get('world')
        if w and self.dic(w, 'scene.world', MUNDO) and w.get('hdri') and w['hdri'] not in HDRI_DE_BLENDER:
            if isinstance(w['hdri'], str) and '.' not in w['hdri']:
                self.error('scene.world', 'no hay un hdri «%s»%s. Vienen con Blender: %s; otro, con la ruta de su archivo'
                           % (w['hdri'], parecida(w['hdri'], HDRI_DE_BLENDER), ', '.join(HDRI_DE_BLENDER)))
            else:
                self.imagen(w['hdri'], 'scene.world')

    def material(self, m, i):
        donde = 'material «%s»' % m['name'] if isinstance(m, dict) and m.get('name') else 'materials[%d]' % i
        if not self.dic(m, donde, MATERIAL, ('name',)):
            return
        if m.get('texture'):
            self.imagen(m['texture'], donde)
        if m.get('maps') and self.dic(m['maps'], donde + ' maps', MAPAS):
            for k in MAPAS:
                if m['maps'].get(k):
                    self.imagen(m['maps'][k], donde)
        if m.get('pixels'):
            self.dic(m['pixels'], donde + ' pixels', PIXELES, ('rows', 'palette'))
        if m.get('surface'):
            self.superficie(m, donde)

    def superficie(self, m, donde):
        v, en = m['surface'], donde + ' surface'
        o = {'type': v} if isinstance(v, str) else v
        if not self.dic(o, en, superficies.CLAVES, ('type',)):
            return
        if o['type'] not in superficies.TIPOS:
            self.error(en, 'no hay una superficie «%s»%s. Hay: %s' % (o['type'], parecida(o['type'], superficies.TIPOS),
                                                                    ', '.join(superficies.TIPOS)))
        for k, minimo in (('wear', 0), ('scale', 0.001), ('edges', 0), ('dirt', 0), ('seed', None)):
            x = o.get(k)
            if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or minimo is not None and x < minimo):
                self.error(en, '%s tiene que ser un número%s, no %r' % (k, '' if minimo is None else ' desde %g' % minimo, x))
        if str(o.get('grain', 'x')).lower() not in superficies.VETA:
            self.error(en, 'grain es x, y o z: hacia dónde corre la veta')
        x = o.get('under')
        if x is not None and not (isinstance(x, str) and x in superficies.DEBAJO):
            try:
                formato.color(x)
            except Exception:
                self.error(en, 'under es %s o un color «#rrggbb», no %r' % (', '.join(superficies.DEBAJO), x))
        for k in ('maps', 'texture', 'pixels'):
            if m.get(k):
                self.error(donde, 'surface y %s dan los dos el color: usa uno' % k)

    def objeto(self, o, donde, nuevo):
        t = str(o.get('type') or ('cube' if nuevo else '')).lower()
        if t and t not in TIPOS:
            self.error(donde, 'tipo de objeto desconocido: %s%s' % (t, parecida(t, TIPOS)))
            return
        self.dic(o, donde, COMUNES | TIPOS[t] if t else _TODAS, nota=' en un %s' % t if t else '')
        if o.get('parent'):
            self.existe(o['parent'], donde, 'parent')
        if isinstance(o.get('lookAt'), str):
            self.existe(o['lookAt'], donde, 'lookAt')
        if o.get('attach') and self.dic(o['attach'], donde + ' attach', ATTACH, ('to',)):
            self.existe(o['attach']['to'], donde, 'attach')
        if o.get('onSurface') and self.dic(o['onSurface'], donde + ' onSurface', ON_SURFACE, ('to',)):
            self.existe(o['onSurface']['to'], donde, 'onSurface')
        if t == 'hand':
            for x in _agarre().revisar(o):
                self.error(donde, x)
            if isinstance(o.get('holds'), str):
                self.existe(o['holds'], donde, 'holds')
        if o.get('frame') and o['frame'] != 'all':
            if isinstance(o['frame'], list):
                for n in o['frame']:
                    self.existe(n, donde, 'frame')
            else:
                self.error(donde, 'frame tiene que ser una lista de objetos o "all"')
        if o.get('handheld') is not None:
            try:
                if camara.opciones(o['handheld']) and isinstance(o['handheld'], dict):
                    self.dic(o['handheld'], donde + ' handheld', camara.CLAVES)
            except ValueError as e:
                self.error(donde, str(e))
        if o.get('origin') not in (None, 'bottom', 'center'):
            self.avisos.append('%s: origin «%s» no existe, solo "bottom" (la base) o "center"; se ignora' % (donde, o['origin']))
        for i, m in enumerate(self.lista(o, 'modifiers')):
            # las demás propiedades las conoce Blender: el aviso de una mal escrita lo da al aplicarla
            en = '%s modifiers[%d]' % (donde, i)
            if self.dic(m, en, m if isinstance(m, dict) else (), ('type',)):
                for k in _MOD_OBJETOS:
                    if isinstance(m.get(k), str) and m[k]:
                        self.existe(m[k], en, k)
        if nuevo and t in ('views', 'stroke', 'outline', 'lathe'):
            # la de un objeto que ya existe puede no hacer falta: su malla se conserva si no cambió
            for k in ('image', 'front', 'side', 'top'):
                if o.get(k) and not (t == 'lathe' and k == 'side'):
                    self.imagen(o[k], donde)

    def animacion(self, a, i):
        donde = 'animation[%d]' % i
        if isinstance(a, dict) and a.get('object'):
            donde += ' «%s»' % a['object']
        mueve = isinstance(a, dict) and 'motion' in a
        if not self.dic(a, donde, MOTION if mueve else CLAVES, ('object', 'motion' if mueve else 'keys')):
            return
        self.existe(a['object'], donde, 'object')
        if not mueve:
            for k in self.lista(a, 'keys'):
                self.dic(k, donde + ' keys', FOTOGRAMA, ('frame', 'value'))
            return
        ms = a['motion'] if isinstance(a['motion'], list) else [a['motion']]
        if not ms:
            self.error(donde, 'motion vacío')
        if a.get('property', 'rotation') in ('location', 'rotation', 'scale') \
                and str(a.get('axis', 'z')).lower() not in ('x', 'y', 'z'):
            self.error(donde, 'axis debe ser x, y o z')
        for m in ms:
            self.movimiento(m, donde, a['object'])

    def movimiento(self, m, donde, objeto):
        kind = m.get('kind') if isinstance(m, dict) else None
        if isinstance(m, dict) and kind not in MOVIMIENTOS:
            self.error(donde, 'motion kind debe ser uno de: %s' % ', '.join(dynamics.KINDS))
            return
        if not self.dic(m, donde + ' motion', MOVIMIENTOS.get(kind, ()), nota=' en %s' % kind):
            return
        if kind == 'knock':
            self.existe(m.get('leader'), donde, 'leader')
            if m.get('leader') in self.nuevos and m['leader'] not in self.golpean:
                self.error(donde, 'knock: «%s» no golpea nada. Tiene que llevar un motion fall, rock o snap, y ir antes en '
                                  'animation' % m['leader'])
        if kind in ('fall', 'rock', 'snap'):
            self.golpean.add(objeto)
        if kind == 'follow':
            self.existe(m.get('leader'), donde, 'leader')
            if str(m.get('leaderAxis', 'z')).lower() not in ('x', 'y', 'z'):
                self.error(donde, 'leaderAxis debe ser x, y o z')
        try:
            # las mismas cuentas de verdad, con dos fotogramas: así valida todos los parámetros
            fps = float(self.fps) / self.fps_base
            mal, _ = dynamics.aliasing(dynamics.natural_frequency(m), fps)
            if mal:
                self.error(donde, mal)
            else:
                dynamics.simulate(m, [0.0, 1 / fps], [0.0, 0.0] if kind == 'follow' else None)
        except (ValueError, TypeError, ZeroDivisionError) as e:
            self.error(donde, str(e))


def revisar(spec, objetos=(), base_dir=None, fps=24, fps_base=1.0):
    """(errores, avisos) del spec. `objetos`: los nombres que ya están en la escena; `fps`: los de la
    escena, si el spec no los cambia."""
    r = _Revision(set(objetos), base_dir, fps, fps_base)
    if not r.dic(spec, 'spec', SPEC):
        return r.errores, r.avisos
    piezas = []
    r.objetos -= {n for n in r.lista(spec, 'delete') if isinstance(n, str)}
    for i, o in enumerate(r.lista(spec, 'objects')):
        nombre = o.get('name') if isinstance(o, dict) else None
        if not isinstance(o, dict):
            r.error('objects[%d]' % i, 'tiene que ser un objeto { … }, no %r' % (o,))
        elif not isinstance(nombre, str) or not nombre:
            r.error('objects[%d]' % i, 'falta «name»')
        else:
            piezas.append((o, nombre not in r.objetos))
            if nombre not in r.objetos:
                r.nuevos.add(nombre)
            r.objetos.add(nombre)
    if spec.get('scene'):
        r.escena(spec['scene'])
    for i, m in enumerate(r.lista(spec, 'materials')):
        r.material(m, i)
    for i, c in enumerate(r.lista(spec, 'collections')):
        if not isinstance(c, str):
            r.dic(c, 'collections[%d]' % i, COLECCION, ('name',))
    hoja = spec.get('sheet')
    if hoja and not r.dic(hoja, 'sheet', HOJA):
        hoja = None
    for o, nuevo in piezas:
        # ya con lo que toma de la hoja de vistas
        r.objeto(formato.con_hoja(o, hoja), '«%s»' % o['name'], nuevo)
    for i, a in enumerate(r.lista(spec, 'animation')):
        r.animacion(a, i)
    return r.errores, r.avisos


def exigir(errores):
    """Corta con todos los errores juntos (si hay): se corrigen de una vez, no de a uno."""
    if len(errores) == 1:
        raise SpecInvalido(errores[0] + '. No se tocó la escena.')
    if errores:
        raise SpecInvalido('El spec tiene %d errores y no se tocó la escena:\n- %s'
                           % (len(errores), '\n- '.join(errores)))

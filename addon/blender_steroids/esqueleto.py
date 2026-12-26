"""El esqueleto de un personaje de dos piernas, sin Blender: qué huesos salen de sus articulaciones, cuánto
sigue cada punto de una pieza blanda a cada hueso, y las poses y la caminata fotograma a fotograma (con las
piernas resueltas para que el pie de apoyo no se mueva). `rig.py` lo lleva a Blender. Solo NumPy; se prueba
con tests/test_esqueleto.py.

Todo va en el espacio del personaje en reposo: mira a -Y, su izquierda (.L) es +X, arriba es +Z. El giro de
un hueso es una matriz 3x3 en esos ejes, relativa a su padre: con todo en la identidad, está en reposo."""
import json
import math

import numpy as np

try:
    from .validar import SpecInvalido, _Revision, parecida
except ImportError:              # fuera del add-on (los tests) se carga suelto
    from validar import SpecInvalido, _Revision, parecida

ADELANTE = np.array([0.0, -1.0, 0.0])
ARRIBA = np.array([0.0, 0.0, 1.0])
LADOS = ('L', 'R')

# articulación: (obligatoria, qué es)
CENTRO = {'hips': True, 'spine': False, 'chest': False, 'neck': True, 'head': False, 'top': True}
PIERNA = ('hip', 'knee', 'ankle', 'toe')
BRAZO = ('shoulder', 'elbow', 'wrist', 'hand')
HUESOS_PIERNA = ('thigh', 'shin', 'foot')
HUESOS_BRAZO = ('upper_arm', 'forearm', 'hand')

RIG = frozenset('name joints extra parts poses clips active collection'.split())
EXTRA = frozenset('name parent head tail'.split())
CLIP = frozenset('name keys interpolation walk run jump sequence'.split())
PASO = frozenset('clip cycles to pose hold take put hand grip handle carry at blend direction'.split())
CLAVE = frozenset('frame pose'.split())
GIROS = frozenset('forward side turn bend move'.split())
CAMINATA = frozenset('cycle cycles step lift bounce sway turn lean armSwing armOut elbow travel direction'.split())
CARRERA = CAMINATA - {'bounce'} | {'flight', 'gravity'}
SALTO = frozenset('height distance crouch tuck lean armSwing armOut elbow gravity travel direction'.split())
REPOSO = ('rest', 'reposo')

G = 9.81
_ESTIRADA = 0.985                # la pierna no llega a quedar recta: la rodilla no salta
# apoyo: parte del ciclo que cada pie pasa en el piso; talon: parte en que está levantado, con la punta abajo;
# abajo, arriba: cabeceo del pie (grados); los largos, en fracción de la pierna
_ANDAR = dict(nombre='walk', apoyo=0.6, talon=(0.36, 0.92), abajo=32.0, arriba=12.0, pico=1.0, step=0.7, lift=0.12, sway=0.04,
              turn=6, lean=3, armSwing=24, elbow=18)
_CORRER = dict(nombre='run', talon=(0.14, 0.86), abajo=46.0, arriba=8.0, pico=0.75, step=1.2, lift=0.2, sway=0.015,
               turn=9, lean=11, armSwing=42, elbow=78)


# ----------------------------------------------------------------------------------- cuentas

def unidad(v):
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n if n > 1e-12 else np.zeros(len(v))


def giro(eje, grados):
    """Matriz de girar `grados` alrededor de `eje` (Rodrigues)."""
    x, y, z = unidad(eje)
    a = math.radians(grados)
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(a) * k + (1 - math.cos(a)) * (k @ k)


def arco(a, b):
    """El giro más corto que lleva la dirección a a la b."""
    a, b = unidad(a), unidad(b)
    eje = np.cross(a, b)
    s, c = float(np.linalg.norm(eje)), float(a @ b)
    if s < 1e-9:
        if c > 0:
            return np.eye(3)
        eje = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0])
    return giro(eje, math.degrees(math.atan2(s, c)))


def doblar(a, b, l1, l2, polo):
    """Dos huesos de largo l1 y l2 desde `a` hasta `b`, doblados hacia `polo`: (la articulación del medio, hasta dónde
    llega, lo que faltó)."""
    v = b - a
    largo = float(np.linalg.norm(v))
    d = min(max(largo, abs(l1 - l2) + 1e-6), (l1 + l2) * (1 - 1e-7))
    u = unidad(v)
    q = unidad(polo - u * float(polo @ u))
    x = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    return a + u * x + q * math.sqrt(max(l1 * l1 - x * x, 0.0)), a + u * d, max(0.0, largo - d)


def suave(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def _loma(u, a, b):
    """0 fuera de [a, b], 1 en el medio, sin esquinas."""
    return math.sin(math.pi * (u - a) / (b - a)) ** 2 if a < u < b else 0.0


# ----------------------------------------------------------------------------------- huesos

def _lado(nombre):
    return nombre[-1] if nombre[-2:] in ('.L', '.R') else ''


def _espejo(p, x):
    return [2 * x - p[0], p[1], p[2]]


def articulaciones(joints):
    """Las articulaciones completas: el lado que falta sale por simetría del otro (respecto de `hips`), y la
    columna, repartida entre la cadera y el cuello."""
    j = {k: [float(c) for c in v] for k, v in joints.items()}
    for base in PIERNA + BRAZO:
        for a, b in (('.L', '.R'), ('.R', '.L')):
            if base + a in j and base + b not in j:
                j[base + b] = _espejo(j[base + a], j['hips'][0])
    h, n = np.array(j['hips']), np.array(j['neck'])
    j.setdefault('spine', list(h + (n - h) * 0.3))
    s = np.array(j['spine'])
    j.setdefault('chest', list(s + (n - s) * 0.45))
    return j


def huesos(joints, extra=()):
    """Los huesos en orden (el padre siempre antes): [{name, parent, head, tail}]. `root`, en el piso, mueve
    al personaje entero."""
    j = articulaciones(joints)
    alto = j['top'][2] - min(j['ankle.L'][2], j['toe.L'][2])
    piso = [j['hips'][0], j['hips'][1], min(j['toe.L'][2], j['toe.R'][2], 0.0)]
    out = []

    def hueso(name, parent, head, tail):
        out.append({'name': name, 'parent': parent, 'head': np.array(head, float), 'tail': np.array(tail, float)})

    hueso('root', None, piso, [piso[0], piso[1] - 0.2 * alto, piso[2]])
    hueso('hips', 'root', j['hips'], j['spine'])
    hueso('spine', 'hips', j['spine'], j['chest'])
    hueso('chest', 'spine', j['chest'], j['neck'])
    if 'head' in j:
        hueso('neck', 'chest', j['neck'], j['head'])
        hueso('head', 'neck', j['head'], j['top'])
    else:
        hueso('head', 'chest', j['neck'], j['top'])
    for l in LADOS:
        for nombres, puntos, padre in ((HUESOS_BRAZO, BRAZO, 'chest'), (HUESOS_PIERNA, PIERNA, 'hips')):
            if puntos[0] + '.' + l not in j:
                continue
            for i, n in enumerate(nombres):
                hueso(n + '.' + l, padre, j['%s.%s' % (puntos[i], l)], j['%s.%s' % (puntos[i + 1], l)])
                padre = n + '.' + l
    for e in extra or ():
        hueso(e['name'], e['parent'], e['head'], e['tail'])
    return out


def nombres_de(joints, extra=()):
    """Los nombres de los huesos que darían esas articulaciones, sin mirar sus puntos (para validar)."""
    n = ['root', 'hips', 'spine', 'chest', 'head'] + (['neck'] if 'head' in joints else [])
    n += [h + '.' + l for h in HUESOS_PIERNA for l in LADOS]
    if any(k.startswith('shoulder') for k in joints):
        n += [h + '.' + l for h in HUESOS_BRAZO for l in LADOS]
    return n + [e['name'] for e in extra if isinstance(e, dict) and e.get('name')]


# ----------------------------------------------------------------------------------- piezas blandas

def pesos(puntos, cadena):
    """Cuánto sigue cada punto a cada hueso de una cadena (cada uno hijo del anterior): lejos de la
    articulación, 1 a su hueso; alrededor de ella pasa de uno al otro en un tramo del grosor de la pieza.
    Devuelve (matriz puntos x huesos que suma 1, articulaciones sin puntos en su tramo)."""
    p = np.asarray(puntos, float)
    pasan, secas = [], []
    for a, b in zip(cadena, cadena[1:]):
        da, db = a['tail'] - a['head'], b['tail'] - b['head']
        corto = min(np.linalg.norm(da), np.linalg.norm(db))
        n = unidad(unidad(da) + unidad(db))
        v = p - b['head']
        s = v @ n
        cerca = np.abs(s) < corto * 0.35
        radio = float(np.median(np.linalg.norm(v[cerca] - np.outer(s[cerca], n), axis=1))) if cerca.any() else 0.0
        h = min(max(radio, corto * 0.12), corto * 0.5)
        if not (np.abs(s) < h * 0.95).any():
            secas.append(b['name'])
        pasan.append(suave((s + h) / (2 * h)))
    w = np.ones((len(p), len(cadena)))
    for i, t in enumerate(pasan):
        w[:, i] *= 1 - t
        w[:, i + 1:] *= t[:, None]
    return w / w.sum(axis=1, keepdims=True), secas


# ----------------------------------------------------------------------------------- poses

class Esqueleto:
    def __init__(self, lista):
        self.lista = lista
        self.h = {h['name']: h for h in lista}
        self.dir = {n: unidad(h['tail'] - h['head']) for n, h in self.h.items()}

    def ejes(self, nombre):
        """Alrededor de qué gira `forward`, `side` y `turn` en este hueso, con el signo que hace que
        signifiquen lo mismo en los dos lados y sin importar cómo se modeló el personaje:
        forward = la punta va hacia adelante; side = se aleja del cuerpo (en el centro, a su izquierda);
        turn = gira hacia afuera (en el centro, mira a su izquierda)."""
        d, l = self.dir[nombre], _lado(nombre)
        s = -1.0 if l == 'R' else 1.0
        f = np.cross(d, ADELANTE)
        if np.linalg.norm(f) < 0.5 or nombre.startswith('foot'):
            f = np.array([-1.0, 0.0, 0.0])           # un pie ya apunta adelante: la punta sube
        lado = np.array([0.0, -s, 0.0])              # de colgar hacia abajo a estirarse hacia afuera
        if not l and d[2] >= 0:
            lado = np.array([0.0, 1.0, 0.0])         # de pie, inclinarse a su izquierda
        return f, lado, (-d * s if l else (d if d[2] >= 0 else -d))

    def local(self, nombre, g):
        """El giro local de una pose: {forward, side, turn, bend} en grados."""
        f, s, t = self.ejes(nombre)
        ad = g.get('forward', 0.0)
        if g.get('bend'):                            # doblar como se dobla de verdad: rodilla atrás, codo adelante
            ad += -g['bend'] if nombre.startswith('shin') else g['bend']
        return giro(s, g.get('side', 0.0)) @ giro(f, ad) @ giro(t, g.get('turn', 0.0))

    def fk(self, giros, mueve=None):
        """{hueso: (giro global, cabeza, punta)} de una pose."""
        mueve, out = mueve or {}, {}
        for h in self.lista:
            n = h['name']
            pg, ph = (out[h['parent']][0], out[h['parent']][1]) if h['parent'] else (np.eye(3), np.zeros(3))
            base = self.h[h['parent']]['head'] if h['parent'] else np.zeros(3)
            cab = ph + pg @ (h['head'] - base + np.asarray(mueve.get(n, (0, 0, 0)), float))
            g = pg @ giros.get(n, np.eye(3))
            out[n] = (g, cab, cab + g @ (h['tail'] - h['head']))
        return out

    def largo_pierna(self, l):
        return sum(float(np.linalg.norm(self.h[n + '.' + l]['tail'] - self.h[n + '.' + l]['head']))
                   for n in ('thigh', 'shin'))

    def pierna(self, l, g_cadera, cadera, tobillo, g_pie, abre=0.0):
        """Los giros locales de muslo, pierna y pie para que, con la articulación de la cadera en `cadera`,
        el tobillo quede en `tobillo` y el pie con el giro global `g_pie`. Devuelve ({hueso: giro}, lo que
        faltó para llegar)."""
        m, p = self.h['thigh.' + l], self.h['shin.' + l]
        l1, l2 = self.largo('thigh.' + l), self.largo('shin.' + l)
        # hacia dónde dobla la rodilla: como está modelada; si la pierna es recta, adelante; y `abre` grados hacia afuera
        eje = unidad(p['tail'] - m['head'])
        polo = (m['tail'] - m['head']) - eje * float((m['tail'] - m['head']) @ eje)
        if np.linalg.norm(polo) < 0.02 * (l1 + l2) or polo @ ADELANTE < 0:
            polo = ADELANTE
        if abre:                                     # agachado, las rodillas van adelante aunque la cadera se incline
            polo = g_cadera.T @ giro(ARRIBA, abre if l == 'L' else -abre) @ ADELANTE
        rodilla, llega, falta = doblar(cadera, tobillo, l1, l2, g_cadera @ polo)
        return self.estirar(('thigh.' + l, 'shin.' + l, 'foot.' + l), g_cadera, cadera, rodilla, llega, g_pie), falta

    def largo(self, n):
        return float(np.linalg.norm(self.h[n]['tail'] - self.h[n]['head']))

    def estirar(self, nombres, g_padre, a, medio, b, g_punta):
        """Los giros locales de tres huesos seguidos (muslo, pierna y pie, o los del brazo) para que vayan de `a` a `medio`
        y a `b`, y el último con el giro global `g_punta`."""
        x, y, z = nombres
        gx = arco(g_padre @ self.dir[x], medio - a) @ g_padre
        gy = arco(gx @ self.dir[y], b - medio) @ gx
        return {x: g_padre.T @ gx, y: gx.T @ gy, z: gy.T @ g_punta}


def _pose_completa(esq, pose):
    """{hueso: giros} con los nombres sin lado (`upper_arm`) puestos en los dos."""
    out = {}
    for sin_lado in (True, False):                   # lo que se dice de un lado manda sobre lo de los dos
        for k, v in pose.items():
            if (k not in esq.h) == sin_lado:
                for n in ([k + '.L', k + '.R'] if sin_lado else [k]):
                    out[n] = dict(out.get(n, {}), **v)
    return out


def clip_de_poses(esq, clip, poses):
    """Los fotogramas de un clip de poses: [(fotograma, {hueso: giro}, {hueso: desplazamiento})], y avisos.
    Los pies se quedan donde están (las piernas se resuelven) salvo la pierna que alguna pose mueva."""
    claves = []
    for k in clip['keys']:
        p = k.get('pose') or {}
        if isinstance(p, str):
            p = poses.get(p, {})
        claves.append((int(k['frame']), _pose_completa(esq, p)))
    claves.sort(key=lambda c: c[0])
    usados = {(n, g) for _, p in claves for n, v in p.items() for g in v}
    sueltas = {_lado(n) for n, _ in usados if n[:-2] in ('thigh', 'shin')}
    lineal = str(clip.get('interpolation', '')).lower() == 'linear'
    fotos, falta = [], 0.0
    for f in range(claves[0][0], claves[-1][0] + 1):
        i = max(k for k in range(len(claves)) if claves[k][0] <= f)
        (fa, a), (fb, b) = claves[i], claves[min(i + 1, len(claves) - 1)]
        t = (f - fa) / (fb - fa) if fb > fa else 0.0
        t = t if lineal else float(suave(t))
        pose = {}
        for n, g in usados:
            cero = np.zeros(3) if g == 'move' else 0.0
            va, vb = (np.asarray(p.get(n, {}).get(g, cero), float) for p in (a, b))
            pose.setdefault(n, {})[g] = va + (vb - va) * t
        giros = {n: esq.local(n, g) for n, g in pose.items()}
        mueve = {n: g['move'] for n, g in pose.items() if 'move' in g}
        for l in LADOS:
            if l in sueltas:
                continue
            # la raíz lleva los pies con ella; la cadera, no
            fk = esq.fk({k: v for k, v in giros.items() if k != 'root'}, {k: v for k, v in mueve.items() if k != 'root'})
            r, x = esq.pierna(l, fk['hips'][0], fk['thigh.' + l][1], esq.h['foot.' + l]['head'],
                              giros.get('foot.' + l, np.eye(3)))
            falta = max(falta, x)
            giros.update(r)
        fotos.append((f, giros, mueve))
    avisos = ['a la pierna le faltan %.3f m para llegar al piso: baja menos o acerca la cadera (move de hips)' % falta] \
        if falta > 1e-4 else []
    return fotos, avisos


# ----------------------------------------------------------------------------------- caminar, correr y saltar

class _Pies:
    """Dónde van los pies. Cada uno gira sobre el borde de adelante de la suela: es lo último que deja el piso."""

    def __init__(self, esq, suelas):
        L = min(esq.largo_pierna(l) for l in LADOS)
        self.esq, self.borde = esq, {}
        self.suela = {l: np.asarray((suelas or {}).get(l, [esq.h['foot.' + l]['tail']]), float) for l in LADOS}
        for l, s in self.suela.items():
            bajos = s[s[:, 2] <= s[:, 2].min() + 0.02 * L]
            self.borde[l] = bajos[np.argmax(bajos @ ADELANTE)]

    def poner(self, l, x, z, grados):
        """(dónde queda el tobillo, giro del pie) con el pie corrido `x` hacia adelante, la suela a `z` del piso y la
        punta `grados` hacia arriba. Lo más bajo de la suela queda justo a esa altura, también si la punta es redonda."""
        s, b, tob = self.suela[l], self.borde[l], self.esq.h['foot.' + l]['head']
        g = giro([-1, 0, 0], grados)
        z += float(s[:, 2].min() - ((s - b) @ g.T + b)[:, 2].min())
        return ADELANTE * x + ARRIBA * z + g @ (tob - b) + b, g


def _brazo(esq, w, l, adelante, codo, abiertos=False):
    """El brazo colgando (también si está modelado en T) y balanceado `adelante` grados, con el codo doblado. Con
    `abiertos` gira sobre la línea de los hombros: arriba quedan en V, en vez de cruzarse delante de la cara."""
    n, s = 'upper_arm.' + l, 1.0 if l == 'L' else -1.0
    if n not in esq.h:
        return {}
    afuera = math.degrees(math.atan2(esq.dir[n][0] * s, -esq.dir[n][2]))
    baja = giro(esq.ejes(n)[1], float(w.get('armOut', min(afuera, 35.0))) - afuera)
    eje = [-1, 0, 0] if abiertos else np.cross(baja @ esq.dir[n], ADELANTE)
    return {n: giro(eje, adelante) @ baja, 'forearm.' + l: esq.local('forearm.' + l, {'bend': codo})}


def _direccion(d):
    """[x, y] en grados alrededor de Z, con 0 en -Y."""
    return math.degrees(math.atan2(d[0], -d[1]))


def _rumbo(w):
    return giro(ARRIBA, _direccion(w.get('direction', [0, -1])))


def _doblada(giros):
    """Cuánto está doblada la rodilla que más lo está, en grados."""
    return max(math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(giros['shin.' + l]) - 1) / 2)))) for l in LADOS)


def _alcance(esq, l, cadera, tobillo):
    """La altura a la que tiene que estar la cadera para que la pierna llegue casi recta, o None si está muy lejos."""
    hor, R = float(np.linalg.norm((tobillo - cadera)[:2])), esq.largo_pierna(l) * _ESTIRADA
    return None if hor >= R * 0.95 else tobillo[2] + math.sqrt(R * R - hor * hor)


def _vuelo(p, apoyo, T, g):
    """Cuánto sube la cadera al correr, a `p` (de 0 a 0.5) del ciclo desde que pisa un pie. En el aire, la parábola de la
    gravedad; en el apoyo, la inversa: el empuje justo para volver a salir. Las dos se unen sin tirones."""
    en_piso, en_aire = apoyo * T, (0.5 - apoyo) * T
    if p < apoyo:
        t = p * T
        return -0.5 * g * en_aire / en_piso * t * (en_piso - t)
    t = (p - apoyo) * T
    return 0.5 * g * t * (en_aire - t)


def _ciclo_de_pasos(esq, w, suelas, e, fps):
    w = {k: v for k, v in w.items() if v is not None}
    C, N = int(w.get('cycle', 24 if e is _ANDAR else max(8, round(0.6 * fps)))), int(w.get('cycles', 2))
    L = min(esq.largo_pierna(l) for l in LADOS)
    paso, alza, vaiven = (float(w.get(k, e[k] * L)) for k in ('step', 'lift', 'sway'))
    gira, echado, brazo, codo = (float(w.get(k, e[k])) for k in ('turn', 'lean', 'armSwing', 'elbow'))
    T, grav = C / fps, float(w.get('gravity', G))
    aire = float(w.get('flight', 0.3)) if e is _CORRER else 0.0
    apoyo = 0.5 - aire / 2 if e is _CORRER else e['apoyo']
    zancada = 2 * paso
    base, pies = esq.h['hips']['head'], _Pies(esq, suelas)

    def pie(l, fase):
        """El tobillo, el giro del pie y si apoya (el piso se desliza hacia atrás). El talón se levanta antes de
        despegar: con el pie plano hasta el final, la pierna llega casi recta y la rodilla se dobla de golpe."""
        x, z, g = zancada * (apoyo / 2 - fase), 0.0, -e['abajo'] * _loma(fase, *e['talon'])
        if fase >= apoyo:
            u = (fase - apoyo) / (1 - apoyo)
            x = zancada * (-apoyo / 2 + float(suave(u)) - (1 - apoyo) * u)
            z = alza * math.sin(math.pi * u ** e['pico']) ** 2
            g += e['arriba'] * _loma(u, 0.6, 1.0)
        return pies.poner(l, x, z, g) + (fase < apoyo,)

    cuadros = []
    for i in range(C):
        fase = i / C
        c = math.cos(2 * math.pi * (fase - 0.05))    # 1 cuando el pie izquierdo está más adelante
        gc = giro(ARRIBA, -gira * c) @ esq.local('hips', {'forward': echado * 0.4})
        xy = np.array([vaiven * math.cos(2 * math.pi * (fase - apoyo / 2)), 0.0, 0.0])
        sube = float(w.get('bounce', 0.045 * L)) * math.cos(4 * math.pi * (fase - 0.3)) if e is _ANDAR \
            else _vuelo(fase % 0.5, apoyo, T, grav)
        cuadros.append((fase, c, gc, xy, sube, {l: pie(l, (fase + (0.0 if l == 'L' else 0.5)) % 1.0) for l in LADOS}))
    # la altura de la cadera: la más alta a la que las dos piernas llegan en todos los fotogramas
    altura = 0.0
    for _, _, gc, xy, sube, ps in cuadros:
        for l in LADOS:
            cad = base + xy + gc @ (esq.h['thigh.' + l]['head'] - base)
            llega = _alcance(esq, l, cad, ps[l][0])
            if llega is None:
                raise SpecInvalido('%s: un paso de %.2f m es demasiado largo para piernas de %.2f m; baja step'
                                   % (e['nombre'], paso, esq.largo_pierna(l)))
            altura = min(altura, llega - cad[2] - sube)

    ciclo, rodilla = [], 0.0
    for fase, c, gc, xy, sube, ps in cuadros:
        mov = xy + ARRIBA * (altura + sube)
        giros = {'hips': gc, 'spine': esq.local('spine', {'forward': echado * 0.6}),
                 'chest': giro(ARRIBA, 2 * gira * c), 'head': giro(ARRIBA, -gira * c) @ esq.local('head', {'forward': -echado})}
        for l in LADOS:
            cad = base + mov + gc @ (esq.h['thigh.' + l]['head'] - base)
            giros.update(esq.pierna(l, gc, cad, ps[l][0], ps[l][1])[0])
            va = -brazo * c * (1.0 if l == 'L' else -1.0)
            giros.update(_brazo(esq, w, l, va, codo * (1 + (0.6 if e is _ANDAR else 0.25) * va / max(brazo, 1e-6))))
        rodilla = max(rodilla, _doblada(giros))
        ciclo.append((giros, mov, [l for l in LADOS if ps[l][2]]))

    avanza, rumbo = w.get('travel', True), _rumbo(w)
    fotos, pisan = [], []
    for i in range(C * N + 1):                       # el último repite al primero: el ciclo cierra sin corte
        giros, mov, pisa = ciclo[i % C]
        mueve = {'hips': mov, 'root': rumbo @ ADELANTE * (zancada * i / C if avanza else 0.0)}
        fotos.append((i + 1, dict(giros, root=rumbo), mueve))
        pisan.append(pisa)
    info = {'step': round(paso, 4), 'stride': round(zancada, 4), 'legLength': round(L, 4),
            'distance': round(zancada * N, 4) if avanza else 0.0, 'speed': round(zancada / T, 3), 'hipsDrop': round(float(-altura), 4),
            'kneeMax': round(rodilla, 1), '_apoyo': pisan, '_borde': pies.borde, '_fijo': bool(avanza), '_cicla': C}
    if aire:
        info['airSeconds'] = round(aire / 2 * T, 3)
    return fotos, info


def caminata(esq, w, suelas=None, fps=24):
    """Un ciclo de caminata con rodillas: el pie de apoyo se queda quieto en el piso, la cadera baja lo justo
    para que las piernas lleguen y los brazos van al revés que las piernas. `suelas`: {lado: puntos} de cada
    pie en reposo, para que al girar en el aire no atraviese el piso. Devuelve (fotogramas, info)."""
    return _ciclo_de_pasos(esq, w, suelas, _ANDAR, fps)


def carrera(esq, w, suelas=None, fps=24):
    """Como la caminata, pero entre paso y paso los dos pies están en el aire (`flight`: qué parte del ciclo)."""
    return _ciclo_de_pasos(esq, w, suelas, _CORRER, fps)


def _tramo(t, claves):
    """El valor en t pasando con suavidad por [(instante, valor)]."""
    if t <= claves[0][0]:
        return claves[0][1]
    for (a, x), (b, y) in zip(claves, claves[1:]):
        if t < b:
            return x + (y - x) * float(suave((t - a) / (b - a)))
    return claves[-1][1]


def salto(esq, w, suelas=None, fps=24):
    """Un salto con los dos pies: se agacha, empuja, vuela lo que la gravedad manda para `height` (lo que sube la cadera
    en el aire), cae sobre las puntas y amortigua. `distance`: hacia adelante. Devuelve (fotogramas, info)."""
    w = {k: v for k, v in w.items() if v is not None}
    L = min(esq.largo_pierna(l) for l in LADOS)
    g, alto = float(w.get('gravity', G)), float(w['height'])
    lejos, agacha = float(w.get('distance', 0.0)), float(w.get('crouch', 0.36 * L))
    encoge, echado = float(w.get('tuck', 0.22 * L)), float(w.get('lean', 24))
    brazo, codo = float(w.get('armSwing', 125)), float(w.get('elbow', 22))
    base, pies = esq.h['hips']['head'], _Pies(esq, suelas)
    v0 = math.sqrt(2 * g * alto)
    SALE, CAE = -38.0, -20.0                         # la punta del pie, abajo, al despegar y al caer

    def erguida(corre, punta):
        """A qué altura de su reposo está la cadera con las piernas casi rectas, sobre las puntas."""
        return min(_alcance(esq, l, base + ADELANTE * corre + (esq.h['thigh.' + l]['head'] - base), pies.poner(l, 0, 0, punta)[0])
                   - esq.h['thigh.' + l]['head'][2] for l in LADOS)
    # Empujar y amortiguar, con aceleración pareja: la cadera sale (y llega) a la velocidad del vuelo. Hacia adelante
    # igual: arranca, vuela a velocidad pareja y frena. Lo que se adelanta al empujar cambia lo que da la pierna, y
    # eso cambia el empuje: unas vueltas alcanzan
    adelanta = frena = 0.0
    for _ in range(12):
        try:
            sale, cae = erguida(adelanta, SALE), erguida(-frena, CAE)
        except TypeError:
            sale = -1.0
        if sale + agacha <= 0.05 * L or cae + agacha <= 0.05 * L:
            raise SpecInvalido('jump: %.2f m de distance es demasiado para subir %.2f m con piernas de %.2f m; baja distance o '
                               'sube height' % (lejos, alto, L))
        # cae con los pies más planos que al despegar, así que baja un poco más de lo que subió
        v1 = math.sqrt(max(v0 * v0 + 2 * g * (sale - cae), 1e-9))
        vuela, empuja, absorbe = (v0 + v1) / g, 2 * (sale + agacha) / v0, 2 * (cae + agacha) / v1
        va = lejos / (vuela + (empuja + absorbe) / 2)
        adelanta, frena = va * empuja / 2, va * absorbe / 2
    espera, baja, sube = 0.12, max(0.28, 0.9 * math.sqrt(2 * agacha / g) * 2), max(0.4, 1.2 * math.sqrt(2 * agacha / g) * 2)
    t1 = espera + baja                               # abajo del todo
    t2 = t1 + empuja                                 # despega
    t3 = t2 + vuela                                  # cae
    t4 = t3 + absorbe                                # abajo otra vez
    t5 = t4 + sube
    n = math.ceil((t5 + espera) * fps)

    def cadera(t):
        """(altura, avance) de la cadera."""
        if t < t1:
            return -agacha * _tramo(t, [(espera, 0.0), (t1, 1.0)]), 0.0
        if t < t2:
            u = (t - t1) / empuja
            return -agacha + (sale + agacha) * u * u, adelanta * u * u
        if t < t3:
            s = t - t2
            return sale + v0 * s - 0.5 * g * s * s, adelanta + va * s
        if t < t4:
            u = (t4 - t) / absorbe
            return -agacha + (cae + agacha) * u * u, lejos - frena * u * u
        return -agacha * _tramo(t, [(t4, 1.0), (t5, 0.0)]), lejos

    avanza, rumbo = w.get('travel', True), _rumbo(w)
    fotos, pisan, rodilla, arriba = [], [], 0.0, 0.0
    for i in range(n + 1):
        t = i / fps
        z, x = cadera(t)
        en_aire = t2 < t < t3
        u = (t - t2) / vuela if en_aire else 0.0
        punta = _tramo(t, [(t1, 0.0), (t2, SALE), (t3, CAE), (t3 + 0.6 * absorbe, 0.0)])
        pie_x = lejos * float(suave(u)) if en_aire else 0.0 if t <= t2 else lejos
        # en el aire los pies suben con el cuerpo, y además se encogen
        pie_z = 0.5 * g * (t - t2) * (t3 - t) + encoge * math.sin(math.pi * u) ** 2 if en_aire else 0.0
        raiz = lejos * min(1.0, max(0.0, (t - t2) / vuela))
        inclina = echado * _tramo(t, [(espera, 0.0), (t1, 1.0), (t2, 0.1), (t2 + vuela / 2, 0.3), (t3, 0.3), (t4, 0.9), (t5, 0.0)])
        gc = esq.local('hips', {'forward': inclina * 0.45})
        # agachado, el peso va sobre los pies: la cadera se corre hacia atrás lo que el torso se echa adelante
        atras = 0.1 * L * max(0.0, -z / agacha)
        mov = ARRIBA * z + ADELANTE * (x - raiz - atras)
        giros = {'hips': gc, 'spine': esq.local('spine', {'forward': inclina * 0.3}), 'chest': esq.local('chest', {'forward': inclina * 0.25}),
                 'head': esq.local('head', {'forward': -inclina * 0.7})}
        for l in LADOS:
            cad = base + mov + gc @ (esq.h['thigh.' + l]['head'] - base)
            tob, gp = pies.poner(l, pie_x - raiz, pie_z, punta)
            giros.update(esq.pierna(l, gc, cad, tob, gp)[0])
            atrasado = _tramo(t, [(espera, 0.0), (t1, -0.36), (t2, 0.8), (t2 + vuela * 0.4, 1.0), (t3, 0.55), (t4, 0.1), (t5, 0.0)])
            giros.update(_brazo(esq, w, l, brazo * atrasado, codo * _tramo(t, [(espera, 0.3), (t1, 1.4), (t2, 0.6), (t3, 1.0), (t5, 0.3)]), True))
        rodilla, arriba = max(rodilla, _doblada(giros)), max(arriba, z)
        fotos.append((i + 1, dict(giros, root=rumbo), {'hips': mov, 'root': rumbo @ ADELANTE * (raiz if avanza else 0.0)}))
        pisan.append([] if en_aire else list(LADOS))
    return fotos, {'height': round(alto, 4), 'distance': round(lejos, 4) if avanza else 0.0, 'legLength': round(L, 4),
                   'takeoffFrame': round(float(1 + t2 * fps), 2), 'landingFrame': round(float(1 + t3 * fps), 2), 'airSeconds': round(vuela, 3),
                   'landingSpeed': round(v1, 3), 'kneeMax': round(rodilla, 1), '_apoyo': pisan, '_borde': pies.borde,
                   '_fijo': bool(avanza) or not lejos, '_cicla': None}


MARCHAS = {'walk': caminata, 'run': carrera, 'jump': salto}


def marcha(esq, clip, suelas=None, fps=24):
    """Los fotogramas de un clip con walk, run o jump; None si es de poses."""
    k = next((k for k in MARCHAS if k in clip), None)
    return MARCHAS[k](esq, clip[k], suelas, fps) if k else None


# ----------------------------------------------------------------------------------- una toma con varios clips

def mezcla(a, b, t):
    """El giro que está a `t` (0 a 1) del camino más corto entre dos giros."""
    r = a.T @ b
    eje = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
    seno, coseno = float(np.linalg.norm(eje)) / 2, (float(np.trace(r)) - 1) / 2
    if seno < 1e-9:
        if coseno > 0:
            return b if t >= 1 else a
        m = r + np.eye(3)                            # media vuelta justa: el eje sale de la parte simétrica
        eje = m[:, int(np.argmax(np.diag(m)))]
    return a @ giro(eje, math.degrees(math.atan2(seno, coseno)) * t)


def _mira(g):
    """Hacia dónde mira un giro, en grados alrededor de Z (0 = como está modelado; crece hacia su izquierda)."""
    return _direccion(g @ ADELANTE)


def _une(p0, p1, v0, v1, u):
    """De p0 a p1 saliendo a la velocidad v0 y llegando a la v1 (por todo el tramo): no se frena de golpe."""
    return p0 * (2 * u**3 - 3 * u**2 + 1) + v0 * (u**3 - 2 * u**2 + u) + p1 * (3 * u**2 - 2 * u**3) + v1 * (u**3 - u**2)


def _tope(v, largo):
    n = float(np.linalg.norm(v))
    return v * min(1.0, largo / n) if n > 0 else v


def contorno(puntos, lados=24):
    """El contorno convexo, visto desde arriba, de una nube de puntos: el más salido en cada dirección."""
    p = np.asarray(puntos, float)[:, :2]
    a = np.arange(lados) * 2 * math.pi / lados
    return p[np.unique(np.argmax(p @ np.array([np.cos(a), np.sin(a)]), axis=0))]


def encimados(p, q):
    """Cuánto se enciman dos contornos convexos (0 = nada): lo que hay que correr uno para separarlos."""
    a = np.arange(0, math.pi, math.pi / 24)
    d = np.array([np.cos(a), np.sin(a)])
    x, y = p @ d, q @ d
    return max(0.0, float(np.minimum(x.max(0) - y.min(0), y.max(0) - x.min(0)).min()))


class _Toma:
    """Fotogramas de varios clips, uno detrás de otro, en el mismo recorrido."""

    def __init__(self, esq, suelas, fps):
        self.esq, self.pies, self.fps = esq, _Pies(esq, suelas), fps
        self.L = min(esq.largo_pierna(l) for l in LADOS)
        self.fotos, self.apoyo = [], []
        self.huella = {l: contorno(self.pies.suela[l]) for l in LADOS}

    def apoyos(self, giros, mueve):
        """{lado: (borde de la suela, giro del pie, cuánto está sobre el piso)}."""
        fk, out = self.esq.fk(giros, mueve), {}
        for l in LADOS:
            g, tob = fk['foot.' + l][:2]
            en, s = self.esq.h['foot.' + l]['head'], self.pies.suela[l]
            out[l] = (tob + g @ (self.pies.borde[l] - en), g, float(((s - en) @ g.T + tob)[:, 2].min() - s[:, 2].min()))
        return out

    def corrido(self, fotos, grados, t):
        """Los mismos fotogramas con todo el recorrido girado `grados` y llevado `t`."""
        r, h = giro(ARRIBA, grados), self.esq.h['root']['head']
        return [(dict(g, root=r @ g.get('root', np.eye(3))), dict(m, root=r @ (h + m.get('root', np.zeros(3))) + t - h))
                for _, g, m in fotos]

    def lugar_actual(self):
        """(punto [x, y] del piso, hacia dónde mira) donde terminó lo último."""
        en = self.esq.h['root']['head'][:2]
        return (en + self.fotos[-1][1]['root'][:2], _mira(self.fotos[-1][0]['root'])) if self.fotos else (en, 0.0)

    def poner(self, fotos, pisan, mira=None, blend=None, donde=None):
        """Agrega un clip donde terminó el anterior, mirando a `mira` (grados; None = como venía), o con el personaje parado
        justo en `donde` [x, y]. Devuelve en qué fotogramas quedó."""
        propio = _mira(fotos[0][1].get('root', np.eye(3)))
        if not self.fotos:
            nuevos = self.corrido(fotos, 0.0 if mira is None else mira - propio, np.zeros(3))
            self.fotos, self.apoyo = nuevos, self.pisan(nuevos, pisan)
            return 1, len(nuevos)
        ga, ma = self.fotos[-1]
        venia = _mira(ga['root'])
        mira = venia if mira is None else mira
        gira = (mira - venia + 180) % 360 - 180
        if abs(gira) > 100:                          # de una vez, un pie caería sobre el otro: se para a mitad de camino
            piernas = {h + '.' + l for h in HUESOS_PIERNA for l in LADOS} | {'hips', 'root'}
            g0 = fotos[0][1]
            media = {n: mezcla(ga.get(n, np.eye(3)), g0.get(n, np.eye(3)), 0.5) for n in self.esq.h if n not in piernas}
            self.poner([(1, media, {})], None, venia + gira / 2, blend and max(1, blend // 2))
            return self.poner(fotos, pisan, mira, blend and max(1, blend - blend // 2), donde)
        nuevos = self.corrido(fotos, mira - propio, np.zeros(3))
        a, b = self.apoyos(ga, ma), self.apoyos(*nuevos[0])
        en_piso = [l for l in LADOS if a[l][2] < 1e-3 and b[l][2] < 1e-3]
        lleva = {l: (a[l][0] - b[l][0]) * [1, 1, 0] for l in LADOS}
        if donde is not None:
            t = np.append(donde - self.esq.h['root']['head'][:2] - nuevos[0][1]['root'][:2], 0.0)
        elif len(en_piso) == 2 and abs(gira) > 20:
            # al girar da un paso con cada pie, alrededor del punto que está entre los dos tobillos
            fa, fb = self.esq.fk(ga, ma), self.esq.fk(*nuevos[0])
            t = sum(fa['foot.' + l][1] - fb['foot.' + l][1] for l in LADOS) / 2 * [1, 1, 0]
            t = t + self.lugar(a, b, t, mira, 'L' if gira > 0 else 'R')
        elif en_piso:
            # un pie se queda donde está y el otro da el paso; de los dos, el que hace que ese paso vaya hacia adelante
            t = max((lleva[l] for l in en_piso), key=lambda x: float(x @ giro(ARRIBA, mira) @ ADELANTE))
        else:
            t = ((ma['root'] + self.velocidad(self.fotos, 'root')) - nuevos[0][1]['root']) * [1, 1, 0]
        nuevos = self.corrido([(0, g, m) for g, m in nuevos], 0.0, t)
        b = self.apoyos(*nuevos[0])
        pasos = [l for l in LADOS if np.linalg.norm((b[l][0] - a[l][0])[:2]) > 0.005 * self.L
                 or abs((_mira(b[l][1]) - _mira(a[l][1]) + 180) % 360 - 180) > 2]
        if blend is None:
            igual = not pasos and all(abs(ga.get(n, np.eye(3)) - nuevos[0][0].get(n, np.eye(3))).max() < 1e-3 for n in self.esq.h) \
                and np.linalg.norm(ma.get('hips', np.zeros(3)) - nuevos[0][1].get('hips', np.zeros(3))) < 1e-3 * self.L
            dos = 0.55 if donde is not None and abs(gira) < 20 else 0.75
            blend = 0 if igual else max(2, round((0.3, 0.42, dos)[len(pasos)] * self.fps))
        if len(pasos) == 2:                          # girando a su izquierda, abre primero el izquierdo
            primero = ('L' if gira > 0 else 'R') if abs(gira) > 20 else max(pasos, key=lambda l: np.linalg.norm(b[l][0] - a[l][0]))
            pasos.sort(key=lambda l: l != primero)
        if blend:
            self.enlace(nuevos, a, b, pasos, int(blend))
        else:
            self.fotos.pop()                         # el primero del clip nuevo ocupa el lugar del último del otro
            self.apoyo.pop()
        desde = len(self.fotos) + 1
        self.fotos += nuevos
        self.apoyo += self.pisan(nuevos, pisan)
        return desde, len(self.fotos)

    def lugar(self, a, b, t, mira, primero):
        """Cuánto más allá dar los dos pasos de un giro para que un pie no caiga ni pase por encima del otro."""
        otro = 'R' if primero == 'L' else 'L'
        r = giro(ARRIBA, mira)
        afuera = r @ [1.0 if primero == 'L' else -1.0, 0.0, 0.0]

        def pie(l, x, corre):
            e, (pa, ra, _), (pb, rb, _) = float(suave(x)), a[l], b[l]
            g = giro(ARRIBA, _mira(ra) + ((_mira(rb) - _mira(ra) + 180) % 360 - 180) * e)[:2, :2]
            return (self.huella[l] - self.pies.borde[l][:2]) @ g.T + (pa + (pb + t + corre - pa) * e)[:2]
        mejor = None
        for k in range(13):
            for d in (afuera, unidad(afuera + r @ ADELANTE), r @ ADELANTE):
                corre = d * (k * 0.05 * self.L)
                m = max(max(encimados(pie(primero, x, corre), pie(otro, 0.0, corre)),
                            encimados(pie(primero, 1.0, corre), pie(otro, x, corre))) for x in np.linspace(0, 1, 9))
                if mejor is None or m < mejor[0] - 1e-6:
                    mejor = m, corre
                if m < 0.002 * self.L:
                    return corre
        return mejor[1]

    def pisan(self, fotos, pisan):
        """Qué pies apoyan en cada fotograma: lo dice el clip o, en uno de poses, los que están en el piso y quietos."""
        if pisan is not None:
            return list(pisan)
        ps = [self.apoyos(*f) for f in fotos]
        return [[l for l in LADOS if p[l][2] < 1e-3 and np.linalg.norm(p[l][0] - q[l][0]) < 1e-4] for p, q in zip(ps, ps[:1] + ps)]

    def velocidad(self, fotos, hueso, al_empezar=False):
        if len(fotos) < 2:
            return np.zeros(3)
        a, b = (fotos[0], fotos[1]) if al_empezar else (fotos[-2], fotos[-1])
        return b[1].get(hueso, np.zeros(3)) - a[1].get(hueso, np.zeros(3))

    def enlace(self, nuevos, a, b, pasos, n):
        """Los n - 1 fotogramas entre lo que hay y el clip nuevo. El cuerpo sigue con el envión que traía, el pie que no
        se mueve queda clavado y el que se mueve da un paso."""
        (ga, ma), (gb, mb) = self.fotos[-1], nuevos[0]
        cero, uno = np.zeros(3), np.eye(3)
        tope = 0.8 * self.L                          # más envión que eso lo saca de encima de los pies
        cuerpo = {k: (ma.get(k, cero), mb.get(k, cero), _tope(self.velocidad(self.fotos, k) * n, tope),
                      _tope(self.velocidad(nuevos, k, True) * n, tope)) for k in ('root', 'hips')}
        ratos = {l: (i / len(pasos), (i + 1) / len(pasos)) for i, l in enumerate(pasos)}
        # un pie que venía por el aire, o que en el clip nuevo ya va por el aire, tampoco arranca ni se frena de golpe;
        # el que está en el piso, está quieto
        antes = self.apoyos(*self.fotos[-2]) if len(self.fotos) > 1 else a
        luego = self.apoyos(*nuevos[1]) if len(nuevos) > 1 else b
        va, vb = ({l: tuple((q[l][k] - p[l][k]) * (c[l][2] > 1e-3) for k in (0, 2)) for l in LADOS}
                  for p, q, c in ((antes, a, a), (b, luego, b)))
        for i in range(1, n):
            u = i / n
            s = float(suave(u))
            mueve = {k: _une(*v, u) for k, v in cuerpo.items()}
            giros = {k: mezcla(ga.get(k, uno), gb.get(k, uno), s) for k in self.esq.h if k in ga or k in gb}
            pies, apoya = {}, []
            for l in LADOS:
                (pa, ra, za), (pb, rb, zb) = a[l], b[l]
                desde, hasta = ratos.get(l, (0.0, 1.0))
                x = min(1.0, max(0.0, (u - desde) / (hasta - desde)))
                e, dura = float(suave(x)), (hasta - desde) * n
                sale, llega = dura * (desde == 0), dura * (hasta == 1)
                borde = _une(pa, pb, va[l][0] * sale, vb[l][0] * llega, x)
                z = max(0.0, _une(za, zb, va[l][1] * sale, vb[l][1] * llega, x))
                if l in ratos:
                    alto = min(0.14 * self.L, 0.05 * self.L + 0.25 * float(np.linalg.norm(pb - pa)))
                    z += max(0.0, alto - max(za, zb)) * math.sin(math.pi * x) ** 2
                g = mezcla(ra, rb, e)
                en, suela = self.esq.h['foot.' + l]['head'], self.pies.suela[l]
                tob = borde + g @ (en - self.pies.borde[l])
                tob[2] += z + float(suela[:, 2].min() - ((suela - en) @ g.T + tob)[:, 2].min())
                pies[l] = tob, g
                if z < 1e-3 and (l not in ratos or x in (0.0, 1.0)):
                    apoya.append(l)
            # la cadera baja lo que haga falta para que las dos piernas lleguen
            fk, falta = self.esq.fk(giros, mueve), 0.0
            for l in LADOS:
                cad = fk['thigh.' + l][1]
                hor, R = float(np.linalg.norm((pies[l][0] - cad)[:2])), self.esq.largo_pierna(l) * 0.9995
                falta = max(falta, cad[2] - pies[l][0][2] - math.sqrt(max(R * R - hor * hor, 0.0)))
            mueve['hips'] = mueve['hips'] - ARRIBA * falta
            fk = self.esq.fk(giros, mueve)
            for l in LADOS:
                giros.update(self.esq.pierna(l, fk['hips'][0], fk['thigh.' + l][1], *pies[l])[0])
            self.fotos.append((giros, mueve))
            self.apoyo.append(apoya)


def _hasta(toma, clip, k, cycles, meta, junta, blend, suelas, fps):
    """Camina (o corre) hasta que el personaje quede en `meta` [x, y]: tantos ciclos como hagan falta, con el paso ajustado.
    Con `junta` se queda un poco antes: termina con un pie adelante, y el paso siguiente es el que los junta ahí.
    Devuelve lo que `poner` y la info del clip, o None si ya está ahí."""
    w = {x: v for x, v in clip[k].items() if x not in ('cycles', 'direction', 'travel')}
    antes = list(toma.fotos), list(toma.apoyo)
    normal = 2 * float(w.get('step') or (_ANDAR if k == 'walk' else _CORRER)['step'] * toma.L)
    d = np.asarray(meta, float) - toma.lugar_actual()[0]
    if np.linalg.norm(d) < 0.3 * normal:
        return None
    antes_de = 0.36 if junta else 0.0                # en zancadas: lo que el pie de adelante va delante del cuerpo
    n = int(cycles or max(1, math.ceil(np.linalg.norm(d) / normal - antes_de - 0.15)))
    # dónde arranca depende del enlace, que mueve los pies: se prueba y se corrige lo que falte
    va = d
    for _ in range(4):
        toma.fotos, toma.apoyo = list(antes[0]), list(antes[1])
        paso = float(np.linalg.norm(va)) / (2 * (n + antes_de))
        fotos, info = MARCHAS[k](toma.esq, dict(w, cycles=n, step=paso), suelas, fps)
        en = toma.poner(fotos, info['_apoyo'], _direccion(va), blend)
        falta = np.asarray(meta, float) - unidad(va) * 2 * paso * antes_de - toma.lugar_actual()[0]
        if np.linalg.norm(falta) < 1e-3 * toma.L:
            break
        va = va + falta
    return en, info


def secuencia(esq, clip, clips, poses, suelas=None, fps=24, manos=None):
    """Una toma: los clips de `sequence` uno detrás de otro, cada uno donde terminó el anterior, con un enlace en el que
    los pies no patinan. `manos`: lo que toma y deja (manos.py). Devuelve (fotogramas, info, avisos)."""
    toma, hechos, avisos, fijo = _Toma(esq, suelas, fps), [], [], True
    por, plan = {c['name']: c for c in clips}, None
    pasos = [{'clip': p} if isinstance(p, str) else p for p in clip['sequence']]
    for i, p in enumerate(pasos):
        que = p.get('clip') or (p['pose'] if isinstance(p.get('pose'), str) else 'pose')
        extra, info = {}, None
        d = p.get('direction')
        if 'take' in p or 'put' in p:
            que = 'take' if 'take' in p else 'put'
            if not toma.fotos:                       # empieza de pie, donde está modelado
                toma.poner([(1,) + manos.c.agachado(0.0, 0.0)], None, _direccion(d) if d else None)
            lugar, venia = toma.lugar_actual()
            if plan is None or plan['paso'] is not p:
                plan = manos.planear(p, lugar, venia)
            lejos = float(np.linalg.norm(plan['pie'] - lugar))
            if lejos > 1.3 * toma.L:
                raise SpecInvalido('%s: para alcanzarla tiene que pararse en [%.2f, %.2f] y está a %.2f m de ahí: antes pon un paso que '
                                   'camine hasta ella, { "clip": …, "to": %s }'
                                   % (plan['que'], *plan['pie'], lejos, json.dumps(p.get('take') or p.get('at'), ensure_ascii=False)))
            desde, hasta = toma.poner(manos.cuerpo(plan), None, plan['mira'], p.get('blend'), plan['pie'])
            extra = manos.anotar(plan, desde)
            que = '%s %s' % (que, plan['cosa'])
        elif 'clip' in p:
            c = por[p['clip']]
            k = next((k for k in ('walk', 'run', 'jump') if k in c), None)
            if p.get('to') is not None:
                lugar, venia = toma.lugar_actual()
                sigue = pasos[i + 1] if i + 1 < len(pasos) else {}
                if 'take' in sigue or 'put' in sigue:
                    plan = manos.planear(sigue, lugar, venia)
                    meta = plan['pie']
                else:
                    meta = manos.cerca_de(p['to'], lugar) if manos else np.asarray(p['to'][:2], float)
                r = _hasta(toma, c, k, p.get('cycles'), meta, 'take' in sigue or 'put' in sigue, p.get('blend'), suelas, fps)
                if r is None:                        # lo que sigue lo acomoda, con un paso
                    if plan is None or plan['paso'] is not sigue:
                        avisos.append('ya está donde lo manda to: el paso «%s» no hizo falta' % que)
                    continue
                (desde, hasta), info = r
            else:
                if k and p.get('cycles'):
                    c = dict(c, **{k: dict(c[k], cycles=p['cycles'])})
                d = d or (c[k].get('direction') if k else None)
                fotos, info, av = fotogramas(esq, c, clips, poses, suelas, fps)
                avisos += [a for a in av if a not in avisos]
                desde, hasta = toma.poner(fotos, info and info['_apoyo'], _direccion(d) if d else None, p.get('blend'))
        else:
            n = int(p.get('hold') or 1)
            c = {'name': que, 'keys': [{'frame': f, 'pose': p['pose']} for f in sorted({1, n})]}
            fotos, _, av = fotogramas(esq, c, clips, poses, suelas, fps)
            avisos += [a for a in av if a not in avisos]
            desde, hasta = toma.poner(fotos, None, _direccion(d) if d else None, p.get('blend'))
        en, mira = toma.lugar_actual()
        r = {'clip': que, 'frames': [desde, hasta], 'position': [round(float(x), 3) for x in en], 'heading': round(mira, 1), **extra}
        if info:
            fijo &= info['_fijo']
            r.update({x: round(info[x] + desde - 1, 2) for x in ('takeoffFrame', 'landingFrame') if x in info})
        hechos.append(r)
    info = {'steps': hechos, '_apoyo': toma.apoyo, '_borde': toma.pies.borde, '_fijo': fijo, '_cicla': None}
    if manos and manos.hechos:
        falta = manos.brazos(toma.fotos)
        if falta > 0.002 * toma.L:
            avisos.append('a la mano le faltan %.3f m para seguir tocando lo que lleva' % falta)
        info['_manos'] = manos.hechos
    return [(i + 1, g, m) for i, (g, m) in enumerate(toma.fotos)], info, avisos


def fotogramas(esq, clip, clips=(), poses=None, suelas=None, fps=24, manos=None):
    """(fotogramas, info o None, avisos) de cualquier clip."""
    if 'sequence' in clip:
        return secuencia(esq, clip, clips, poses or {}, suelas, fps, manos)
    anda = marcha(esq, clip, suelas, fps)
    if anda:
        return anda + ([],)
    fotos, avisos = clip_de_poses(esq, clip, poses or {})
    return fotos, None, avisos


def pisadas(esq, fotos, suelas=None, info=None):
    """[(fotograma, lado, velocidad)] cada vez que un pie llega al piso, para el sonido. La velocidad es la de una caída
    desde lo más alto que estuvo: un salto suena más que un paso, y uno largo más que uno corto."""
    toma, alto, arriba, out = _Toma(esq, suelas, 24), 0.004 * esq.largo_pierna('L'), {}, []
    # un salto dice el instante exacto de la caída; de lo demás basta el fotograma en que el pie ya apoya
    caidas = [x['landingFrame'] for x in [info or {}] + list((info or {}).get('steps') or ()) if 'landingFrame' in x]
    for f, giros, mueve in fotos:
        for l, (_, _, z) in toma.apoyos(giros, mueve).items():
            if z > alto:
                arriba[l] = max(arriba.get(l, 0.0), z)
            elif l in arriba:
                en = next((c for c in caidas if f - 1 <= c <= f), f)
                out.append((round(float(en), 2), l, round(math.sqrt(2 * G * arriba.pop(l)), 2)))
    if info and info.get('_cicla') and out and out[-1][0] == fotos[-1][0]:
        out = [(fotos[0][0],) + p[1:] for p in out if p[0] == fotos[-1][0]] + out    # el último repite al primero
    return out


# ----------------------------------------------------------------------------------- validar

def _punto(r, v, donde):
    if not (isinstance(v, (list, tuple)) and len(v) == 3
            and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in v)):
        r.error(donde, 'tiene que ser un punto [x, y, z], no %r' % (v,))
        return False
    return True


def _numero(r, v, donde, minimo=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        r.error(donde, 'tiene que ser un número, no %r' % (v,))
        return False
    if minimo is not None and v < minimo:
        r.error(donde, 'tiene que ser %s o más' % minimo)
        return False
    return True


def _hueso(r, n, huesos_, donde, sin_lado=False):
    if n in huesos_ or (sin_lado and isinstance(n, str) and n + '.L' in huesos_):
        return True
    r.error(donde, 'no existe el hueso «%s»%s. Hay: %s' % (n, parecida(n, huesos_), ', '.join(huesos_)))
    return False


def _revisar_pose(r, pose, huesos_, donde):
    if not isinstance(pose, dict):
        r.error(donde, 'tiene que ser { hueso: { forward, side, turn, bend } }, no %r' % (pose,))
        return
    for n, g in pose.items():
        en = '%s «%s»' % (donde, n)
        if not _hueso(r, n, huesos_, donde, True) or not r.dic(g, en, GIROS):
            continue
        for k in sorted(GIROS & set(g)):
            if k == 'move':
                if n not in ('hips', 'root'):
                    r.error(en, 'move es solo para hips y root: los demás huesos giran')
                _punto(r, g[k], en + ' move')
            else:
                _numero(r, g[k], '%s %s' % (en, k))


def _revisar_articulaciones(r, j):
    lados = [b + '.' + l for b in PIERNA + BRAZO for l in LADOS]
    bien = r.dic(j, 'joints', set(CENTRO) | set(lados), [k for k, v in CENTRO.items() if v])
    if not isinstance(j, dict):
        return False
    bien &= all([_punto(r, v, 'joints «%s»' % k) for k, v in j.items() if (k in CENTRO or k in lados) and v is not None])
    for grupo, que in ((PIERNA, 'la pierna'), (BRAZO, 'el brazo')):
        dados = {l: [b for b in grupo if j.get('%s.%s' % (b, l)) is not None] for l in LADOS}
        if grupo is BRAZO and not any(dados.values()):
            continue                                 # un personaje sin brazos
        if not any(len(v) == 4 for v in dados.values()):
            r.error('joints', 'a %s le faltan puntos: %s de un lado (.L es su izquierda, +X); el otro sale por simetría'
                    % (que, ', '.join(b + '.L' for b in grupo)))
            bien = False
    return bien


def revisar(spec, objetos, mallas, texto='spec'):
    """(errores, avisos) del spec de `rig`. `objetos`: los nombres de la escena; `mallas`: los que son mallas."""
    r = _Revision(set(objetos), None, 24, 1.0)
    if not r.dic(spec, texto, RIG, ('joints', 'parts')):
        return r.errores, r.avisos
    j = spec['joints']
    extra = [e for i, e in enumerate(r.lista(spec, 'extra'))
             if r.dic(e, 'extra[%d]' % i, EXTRA, ('name', 'parent', 'head', 'tail'))]
    if not _revisar_articulaciones(r, j):
        return r.errores, r.avisos
    antes = nombres_de(j)
    for e in extra:
        en = 'extra «%s»' % e['name']
        if e['name'] in antes:
            r.error(en, 'ya hay un hueso con ese nombre')
        _hueso(r, e['parent'], antes, en)
        if all([_punto(r, e[k], '%s %s' % (en, k)) for k in ('head', 'tail')]) \
                and np.linalg.norm(np.subtract(e['head'], e['tail'])) < 1e-4:
            r.error(en, 'mide cero: head y tail están en el mismo punto')
        antes.append(e['name'])
    if r.errores:
        return r.errores, r.avisos
    lista = huesos(j, extra)
    for h in lista:
        if np.linalg.norm(h['tail'] - h['head']) < 1e-4:
            r.error('joints', 'el hueso %s mide cero: dos articulaciones están en el mismo punto' % h['name'])
    esq = Esqueleto(lista)
    if esq.h['foot.L']['head'][0] < esq.h['foot.R']['head'][0]:
        r.error('joints', '.L es la izquierda DEL PERSONAJE, que mira a -Y: va del lado +X')
    padre = {h['name']: h['parent'] for h in lista}
    for n in ('shin.L', 'shin.R'):
        # la rodilla, detrás de la línea cadera-tobillo
        m, p = esq.h[n.replace('shin', 'thigh')], esq.h[n]
        eje = unidad(p['tail'] - m['head'])
        v = p['head'] - m['head']
        if (v - eje * float(v @ eje)) @ ADELANTE < -0.02 * esq.largo_pierna(n[-1]):
            r.avisos.append('joints: knee.%s está detrás de la línea cadera-tobillo; la rodilla dobla hacia adelante (-Y)' % n[-1])
    if r.dic(spec['parts'], 'parts', spec['parts'] if isinstance(spec['parts'], dict) else ()):
        if not spec['parts']:
            r.error('parts', 'está vacío: di qué hueso lleva cada pieza')
        for n, b in spec['parts'].items():
            en = 'parts «%s»' % n
            r.existe(n, 'parts', 'pieza')
            cadena = b if isinstance(b, list) else [b]
            if not cadena or not all([_hueso(r, x, antes, en) for x in cadena]):
                if not cadena:
                    r.error(en, 'falta el hueso')
                continue
            if len(cadena) > 1:
                for a, c in zip(cadena, cadena[1:]):
                    if padre[c] != a:
                        r.error(en, 'una pieza blanda va por una cadena seguida de huesos: %s no nace de %s' % (c, a))
                if n in r.objetos and n not in mallas:
                    r.error(en, 'solo una malla se puede doblar entre varios huesos')
    poses = spec.get('poses') or {}
    if r.dic(poses, 'poses', poses if isinstance(poses, dict) else ()):
        for n, p in poses.items():
            _revisar_pose(r, p, antes, 'poses «%s»' % n)
    vistos = set()
    for i, c in enumerate(r.lista(spec, 'clips')):
        en = 'clips «%s»' % c['name'] if isinstance(c, dict) and c.get('name') else 'clips[%d]' % i
        if not r.dic(c, en, CLIP, ('name',)):
            continue
        if c['name'] in vistos:
            r.error(en, 'hay dos clips con ese nombre')
        vistos.add(c['name'])
        que = [k for k in ('keys', *MARCHAS, 'sequence') if k in c]
        if len(que) != 1:
            r.error(en, 'lleva keys (poses), walk (caminar), run (correr), jump (saltar) o sequence (varios seguidos), uno solo')
        elif que[0] == 'sequence':
            _revisar_secuencia(r, c, en, spec['clips'], poses if isinstance(poses, dict) else {}, antes, spec['parts'])
        elif que[0] in MARCHAS:
            _revisar_marcha(r, c[que[0]], '%s %s' % (en, que[0]), que[0])
        else:
            _revisar_claves(r, c, en, poses if isinstance(poses, dict) else {}, antes)
    if spec.get('active') and spec['active'] not in vistos:
        r.error('active', 'no hay un clip «%s»%s' % (spec['active'], parecida(spec['active'], vistos)))
    return r.errores, r.avisos


def _revisar_claves(r, clip, en, poses, huesos_):
    fotogramas = []
    for k in r.lista(clip, 'keys'):
        if not r.dic(k, en + ' keys', CLAVE, ('frame',)) or not _numero(r, k['frame'], en + ' frame', 0):
            continue
        fotogramas.append(int(k['frame']))
        p = k.get('pose')
        if isinstance(p, str):
            if p not in poses and p not in REPOSO:
                r.error(en, 'no hay una pose «%s»%s' % (p, parecida(p, list(poses) + list(REPOSO))))
        elif p is not None:
            _revisar_pose(r, p, huesos_, en)
    if len(set(fotogramas)) != len(fotogramas):
        r.error(en, 'hay dos keys en el mismo fotograma')
    elif len(fotogramas) < 2 and isinstance(clip.get('keys'), list):
        r.error(en, 'hacen falta al menos dos keys')


def _revisar_secuencia(r, clip, en, clips, poses, huesos_, partes):
    if not isinstance(clip['sequence'], list) or not clip['sequence']:
        r.error(en, 'sequence es la lista de clips, en orden')
        return
    por = {c['name']: c for c in clips if isinstance(c, dict) and isinstance(c.get('name'), str)}
    sirven = [n for n, c in por.items() if 'sequence' not in c]
    lleva = {}                                       # {cosa: la mano que pidió, o None}
    for i, p in enumerate(clip['sequence']):
        donde = '%s sequence[%d]' % (en, i)
        p = {'clip': p} if isinstance(p, str) else p
        if not r.dic(p, donde, PASO):
            continue
        que = [k for k in ('clip', 'pose', 'take', 'put') if k in p]
        if len(que) != 1:
            r.error(donde, 'lleva clip (el nombre de otro clip), pose, take (tomar algo) o put (dejarlo), uno solo')
        elif 'clip' in p:
            if p['clip'] not in sirven:
                r.error(donde, 'no hay un clip «%s»%s' % (p['clip'], parecida(p['clip'], sirven)) if p['clip'] not in list(por)
                        else 'una sequence no puede llevar otra sequence')
            elif not {'walk', 'run'} & set(por[p['clip']]):
                for k in ('cycles', 'to'):
                    if p.get(k) is not None:
                        r.error(donde, '%s es para clips de walk o run' % k)
            elif p.get('to') is not None:
                if p.get('direction') is not None:
                    r.error(donde, 'con to va derecho hacia ahí: sobra direction')
                _revisar_lugar(r, p['to'], donde + ' to')
            if 'hold' in p:
                r.error(donde, 'hold es cuánto dura una pose; un clip dura lo suyo')
            for n in lleva:
                _revisar_ocupada(r, por.get(p['clip']) if p['clip'] in sirven else None, poses, n, lleva[n], donde)
        elif 'pose' in p:
            if isinstance(p['pose'], str):
                if p['pose'] not in poses and p['pose'] not in REPOSO:
                    r.error(donde, 'no hay una pose «%s»%s' % (p['pose'], parecida(p['pose'], list(poses) + list(REPOSO))))
            else:
                _revisar_pose(r, p['pose'], huesos_, donde)
        else:
            _revisar_agarre(r, p, que[0], donde, huesos_, partes, lleva)
        for k, de in (('to', 'clip'), ('hand', 'take'), ('grip', 'take'), ('handle', 'take'), ('carry', 'take'), ('at', 'put')):
            if len(que) == 1 and que[0] != de and p.get(k) is not None:
                r.error(donde, '%s va en un paso de %s' % (k, de))
        for k, minimo in (('cycles', 1), ('hold', 1), ('blend', 0)):
            if p.get(k) is not None:
                _numero(r, p[k], '%s %s' % (donde, k), minimo)
        _revisar_direccion(r, p.get('direction'), donde)


def _revisar_lugar(r, v, donde, puntos=(2, 3)):
    """El nombre de un objeto, o un punto."""
    if isinstance(v, str):
        r.existe(v, donde, 'lugar')
    elif not (isinstance(v, list) and len(v) in puntos and all(_numero(r, c, donde) for c in v)):
        r.error(donde, 'es el nombre de un objeto, [x, y] o [x, y, z], no %r' % (v,))


def _revisar_agarre(r, p, que, donde, huesos_, partes, lleva):
    n = p[que]
    if not isinstance(n, str) or not n:
        r.error(donde, '%s es el nombre del objeto' % que)
        return
    r.existe(n, donde, que)
    if 'hand.L' not in huesos_:
        r.error(donde, 'para tomar algo hacen falta brazos: pon shoulder, elbow, wrist y hand en joints')
    if que == 'put':
        if n not in lleva:
            r.error(donde, 'no lleva «%s»: antes va un paso take' % n)
        lleva.pop(n, None)
        if p.get('at') is not None:
            _revisar_lugar(r, p['at'], donde + ' at')
            if p['at'] == n:
                r.error(donde, 'at es sobre qué dejarla: no puede ser ella misma')
        return
    if n in lleva:
        r.error(donde, 'ya lleva «%s»' % n)
    if n in partes:
        r.error(donde, '«%s» es una pieza del personaje (está en parts): no puede tomarla' % n)
    for k, sirve in (('hand', ('L', 'R', 'both')), ('grip', ('top', 'side'))):
        if p.get(k) is not None and p[k] not in sirve:
            r.error(donde, '%s es %s, no %r' % (k, ' o '.join('"%s"' % x for x in sirve), p[k]))
    for k in ('handle', 'carry'):
        if p.get(k) is not None:
            _punto(r, p[k], '%s %s' % (donde, k))
    if p.get('handle') is not None and p.get('hand') == 'both':
        r.error(donde, 'handle es un solo punto: va con una mano')
    if p.get('hand') in LADOS and p['hand'] in lleva.values() or 'both' in lleva.values():
        r.error(donde, 'esa mano ya lleva otra cosa: déjala antes con put')
    lleva[n] = p.get('hand')


def _revisar_ocupada(r, clip, poses, cosa, mano, donde):
    """Un clip de poses que mueve el brazo que lleva algo no se va a ver."""
    if not clip or 'keys' not in clip or mano not in ('L', 'R', 'both') or not isinstance(clip['keys'], list):
        return
    for k in clip['keys']:
        p = k.get('pose') if isinstance(k, dict) else None
        p = poses.get(p) if isinstance(p, str) else p
        for h in p if isinstance(p, dict) else ():
            if h[-2:] in ('.L', '.R') and h[:-2] in HUESOS_BRAZO and mano in (h[-1], 'both') and isinstance(p[h], dict) \
                    and max([abs(x) for x in p[h].values() if isinstance(x, (int, float))] or [0]) > 25:
                r.avisos.append('%s: «%s» mueve %s, pero esa mano lleva «%s»: no se va a ver. Usa la otra' % (donde, clip['name'], h, cosa))
                return


def _revisar_direccion(r, d, en):
    if d is not None and not (isinstance(d, list) and len(d) == 2 and all(isinstance(c, (int, float)) for c in d) and any(d)):
        r.error(en, 'direction es [x, y], hacia dónde va')


def _revisar_marcha(r, w, en, cual):
    claves = {'walk': CAMINATA, 'run': CARRERA, 'jump': SALTO}[cual]
    if not r.dic(w, en, claves, ('height',) if cual == 'jump' else ()):
        return
    minimos = {'cycle': 4, 'cycles': 1, 'step': 0.0, 'lift': 0.0, 'height': 0.01, 'crouch': 0.01, 'tuck': 0.0, 'distance': 0.0,
               'gravity': 0.1, 'flight': 0.05}
    for k in sorted(set(w) & claves - {'travel', 'direction'}):
        if w[k] is not None and _numero(r, w[k], '%s %s' % (en, k), minimos.get(k)) and k == 'flight' and w[k] > 0.7:
            r.error('%s %s' % (en, k), 'es la parte del ciclo sin ningún pie en el piso: 0.7 como mucho')
    _revisar_direccion(r, w.get('direction'), en)

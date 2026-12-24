"""El esqueleto de un personaje de dos piernas, sin Blender: qué huesos salen de sus articulaciones, cuánto
sigue cada punto de una pieza blanda a cada hueso, y las poses y la caminata fotograma a fotograma (con las
piernas resueltas para que el pie de apoyo no se mueva). `rig.py` lo lleva a Blender. Solo NumPy; se prueba
con tests/test_esqueleto.py.

Todo va en el espacio del personaje en reposo: mira a -Y, su izquierda (.L) es +X, arriba es +Z. El giro de
un hueso es una matriz 3x3 en esos ejes, relativa a su padre: con todo en la identidad, está en reposo."""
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
CLIP = frozenset('name keys interpolation walk'.split())
CLAVE = frozenset('frame pose'.split())
GIROS = frozenset('forward side turn bend move'.split())
CAMINATA = frozenset('cycle cycles step lift bounce sway turn lean armSwing armOut elbow travel direction'.split())
REPOSO = ('rest', 'reposo')

_APOYO = 0.6                     # parte del ciclo que cada pie pasa en el piso
_ESTIRADA = 0.985                # la pierna no llega a quedar recta: la rodilla no salta
_PUNTA_ABAJO, _PUNTA_ARRIBA = 32.0, 12.0     # cabeceo del pie (grados)
_TALON = (0.36, 0.92)            # parte del ciclo en que el talón está levantado y la punta, abajo


# ----------------------------------------------------------------------------------- cuentas

def unidad(v):
    n = float(np.linalg.norm(v))
    return np.asarray(v, float) / n if n > 1e-12 else np.zeros(3)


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

    def pierna(self, l, g_cadera, cadera, tobillo, g_pie):
        """Los giros locales de muslo, pierna y pie para que, con la articulación de la cadera en `cadera`,
        el tobillo quede en `tobillo` y el pie con el giro global `g_pie`. Devuelve ({hueso: giro}, lo que
        faltó para llegar)."""
        m, p = self.h['thigh.' + l], self.h['shin.' + l]
        l1, l2 = np.linalg.norm(m['tail'] - m['head']), np.linalg.norm(p['tail'] - p['head'])
        # hacia dónde dobla la rodilla: como está modelada; si la pierna es recta, adelante
        eje = unidad(p['tail'] - m['head'])
        polo = (m['tail'] - m['head']) - eje * float((m['tail'] - m['head']) @ eje)
        if np.linalg.norm(polo) < 0.02 * (l1 + l2) or polo @ ADELANTE < 0:
            polo = ADELANTE
        v = tobillo - cadera
        largo = float(np.linalg.norm(v))
        d = min(max(largo, abs(l1 - l2) + 1e-6), (l1 + l2) * (1 - 1e-7))
        u = unidad(v)
        q = g_cadera @ polo
        q = unidad(q - u * float(q @ u))
        a = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
        rodilla = cadera + u * a + q * math.sqrt(max(l1 * l1 - a * a, 0.0))
        gm = arco(g_cadera @ self.dir['thigh.' + l], rodilla - cadera) @ g_cadera
        gp = arco(gm @ self.dir['shin.' + l], cadera + u * d - rodilla) @ gm
        return {'thigh.' + l: g_cadera.T @ gm, 'shin.' + l: gm.T @ gp, 'foot.' + l: gp.T @ g_pie}, max(0.0, largo - d)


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


# ----------------------------------------------------------------------------------- caminata

def caminata(esq, w, suelas=None):
    """Un ciclo de caminata con rodillas: el pie de apoyo se queda quieto en el piso, la cadera baja lo justo
    para que las piernas lleguen y los brazos van al revés que las piernas. `suelas`: {lado: puntos} de cada
    pie en reposo, para que al girar en el aire no atraviese el piso. Devuelve (fotogramas, info)."""
    C, N = int(w.get('cycle', 24)), int(w.get('cycles', 2))
    L = min(esq.largo_pierna(l) for l in LADOS)
    paso = float(w.get('step', 0.7 * L))
    alza = float(w.get('lift', 0.12 * L))
    rebote = float(w.get('bounce', 0.045 * L))
    vaiven = float(w.get('sway', 0.04 * L))
    gira, echado = float(w.get('turn', 6)), float(w.get('lean', 3))
    brazo, codo = float(w.get('armSwing', 24)), float(w.get('elbow', 18))
    zancada = 2 * paso
    d = w.get('direction', [0, -1])
    rumbo = giro(ARRIBA, math.degrees(math.atan2(d[0], -d[1])))
    base = esq.h['hips']['head']

    # el pie gira sobre el borde de adelante de la suela: es lo último que deja el piso
    suela = {l: np.asarray((suelas or {}).get(l, [esq.h['foot.' + l]['tail']]), float) for l in LADOS}
    borde = {}
    for l, s in suela.items():
        bajos = s[s[:, 2] <= s[:, 2].min() + 0.02 * L]
        borde[l] = bajos[np.argmax(bajos @ ADELANTE)]

    def pie(l, fase):
        """Cuánto se corrió el tobillo de su reposo (el piso se desliza hacia atrás), el giro del pie y si
        apoya. El talón se levanta antes de despegar: con el pie plano hasta el final, la pierna llega casi
        recta y la rodilla se dobla de golpe."""
        g = -_PUNTA_ABAJO * _loma(fase, *_TALON)
        if fase < _APOYO:
            x, z = zancada * (_APOYO / 2 - fase), 0.0
        else:
            u = (fase - _APOYO) / (1 - _APOYO)
            x = zancada * (-_APOYO / 2 + float(suave(u)) - (1 - _APOYO) * u)
            z = alza * math.sin(math.pi * u) ** 2
            g += _PUNTA_ARRIBA * _loma(u, 0.6, 1.0)
        g = giro([-1, 0, 0], g)
        # lo más bajo de la suela queda justo en el piso (más lo que se alza), también si la punta es redonda
        z += float(suela[l][:, 2].min() - ((suela[l] - borde[l]) @ g.T + borde[l])[:, 2].min())
        brazo_pie = esq.h['foot.' + l]['head'] - borde[l]
        return ADELANTE * x + ARRIBA * z + g @ brazo_pie - brazo_pie, g, fase < _APOYO

    cuadros = []
    for i in range(C):
        fase = i / C
        c = math.cos(2 * math.pi * (fase - 0.05))    # 1 cuando el pie izquierdo está más adelante
        gc = giro(ARRIBA, -gira * c) @ esq.local('hips', {'forward': echado * 0.4})
        xy = np.array([vaiven * math.cos(2 * math.pi * (fase - 0.3)), 0.0, 0.0])
        sube = rebote * math.cos(4 * math.pi * (fase - 0.3))
        pies = {l: pie(l, (fase + (0.0 if l == 'L' else 0.5)) % 1.0) for l in LADOS}
        cuadros.append((fase, c, gc, xy, sube, pies))
    # la altura de la cadera: la más alta a la que las dos piernas llegan en todos los fotogramas
    altura = 0.0
    for _, _, gc, xy, sube, pies in cuadros:
        for l in LADOS:
            cad = base + xy + gc @ (esq.h['thigh.' + l]['head'] - base)
            tob = esq.h['foot.' + l]['head'] + pies[l][0]
            hor = float(np.linalg.norm((tob - cad)[:2]))
            R = esq.largo_pierna(l) * _ESTIRADA
            if hor >= R * 0.95:
                raise SpecInvalido('walk: un paso de %.2f m es demasiado largo para piernas de %.2f m; baja step'
                                   % (paso, esq.largo_pierna(l)))
            altura = min(altura, tob[2] + math.sqrt(R * R - hor * hor) - cad[2] - sube)

    ciclo, rodilla = [], 0.0
    for fase, c, gc, xy, sube, pies in cuadros:
        mov = xy + ARRIBA * (altura + sube)
        giros = {'hips': gc, 'spine': esq.local('spine', {'forward': echado * 0.6}),
                 'chest': giro(ARRIBA, 2 * gira * c), 'head': giro(ARRIBA, -gira * c) @ esq.local('head', {'forward': -echado})}
        for l in LADOS:
            cad = base + mov + gc @ (esq.h['thigh.' + l]['head'] - base)
            r, _ = esq.pierna(l, gc, cad, esq.h['foot.' + l]['head'] + pies[l][0], pies[l][1])
            giros.update(r)
            rodilla = max(rodilla, math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(r['shin.' + l]) - 1) / 2)))))
            n = 'upper_arm.' + l
            if n in esq.h:
                s = 1.0 if l == 'L' else -1.0
                afuera = math.degrees(math.atan2(esq.dir[n][0] * s, -esq.dir[n][2]))
                quiere = float(w.get('armOut', min(afuera, 35.0)))
                baja = giro(esq.ejes(n)[1], quiere - afuera)         # de una pose en T, a colgar
                va = -brazo * c * s
                giros[n] = giro(np.cross(baja @ esq.dir[n], ADELANTE), va) @ baja
                giros['forearm.' + l] = esq.local('forearm.' + l, {'bend': codo * (1 + 0.6 * va / max(brazo, 1e-6))})
        ciclo.append((giros, mov, [l for l in LADOS if pies[l][2]]))

    avanza = w.get('travel', True)
    fotos, apoyo = [], []
    for i in range(C * N + 1):                       # el último repite al primero: el ciclo cierra sin corte
        giros, mov, pisa = ciclo[i % C]
        mueve = {'hips': mov, 'root': rumbo @ ADELANTE * (zancada * i / C if avanza else 0.0)}
        fotos.append((i + 1, dict(giros, root=rumbo), mueve))
        apoyo.append(pisa)
    return fotos, {'step': round(paso, 4), 'stride': round(zancada, 4), 'legLength': round(L, 4),
                   'distance': round(zancada * N, 4) if avanza else 0.0, 'hipsDrop': round(-altura, 4),
                   'kneeMax': round(rodilla, 1), '_apoyo': apoyo, '_borde': borde, '_ciclo': C}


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
        if ('walk' in c) == ('keys' in c):
            r.error(en, 'lleva keys (poses) o walk (caminata), uno de los dos')
        elif 'walk' in c:
            _revisar_caminata(r, c['walk'], en + ' walk')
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


def _revisar_caminata(r, w, en):
    if not r.dic(w, en, CAMINATA):
        return
    minimos = {'cycle': 4, 'cycles': 1, 'step': 0.0, 'lift': 0.0}
    for k in sorted(set(w) & CAMINATA - {'travel', 'direction'}):
        _numero(r, w[k], '%s %s' % (en, k), minimos.get(k))
    d = w.get('direction')
    if d is not None and not (isinstance(d, list) and len(d) == 2 and all(isinstance(c, (int, float)) for c in d) and any(d)):
        r.error(en, 'direction es [x, y], hacia dónde camina')

"""Las expresiones de una cara, sin Blender: qué forma toman los ojos, las cejas y la boca en cada una, cuánto pesa cada
expresión en cada fotograma, cuándo parpadea y hacia dónde mira. `cara.py` lo lleva a la malla. Solo NumPy; se prueba con
tests/test_gestos.py.

Cada pieza es una tira de columnas con un borde de arriba y uno de abajo, en el plano de la cara: x hacia la izquierda del
personaje (+X si mira a -Y), y hacia arriba. Un ojo se mide en mitades de su ancho y su alto; la boca, en mitades de su
ancho. Con la misma malla en todas las expresiones, pasar de una a otra es mezclar puntos."""
import math

import numpy as np

try:
    from .validar import _Revision, parecida
except ImportError:              # fuera del add-on (los tests) se carga suelto
    from validar import _Revision, parecida

COLUMNAS, FILAS = 25, 7
T = -np.cos(np.linspace(0, math.pi, COLUMNAS))       # más columnas en las puntas, donde un óvalo se curva más

# ojos: width y height (veces), lid y lowerLid (cuánto tapan los párpados, 0 a 1), tilt (párpado: + baja hacia la nariz,
#   enojo; - baja hacia afuera, pena), close (0 a 1: se vuelve una línea) y curve (de esa línea: + ojos que ríen, - dormidos),
#   highlight y pupil (veces)
# cejas: raise (en mitades del ojo), tilt (+ baja hacia la nariz), arch y uneven (una más arriba que la otra)
# boca: width (veces), curve (+ sonrisa), up y down (cuánto se abre hacia cada lado), skew (de lado) y tongue (0 a 1)
OJOS = {'width': 1, 'height': 1, 'lid': 0, 'lowerLid': 0, 'tilt': 0, 'close': 0, 'curve': 0, 'highlight': 1, 'pupil': 1}
CEJAS = {'raise': 0, 'tilt': 0, 'arch': 0, 'uneven': 0}
BOCA = {'width': 1, 'curve': None, 'up': 0, 'down': 0, 'skew': 0, 'tongue': 0}
PARTES = {'eyes': OJOS, 'brows': CEJAS, 'mouth': BOCA}

EXPRESIONES = {
    'neutral': {},
    'happy': {'eyes': {'lowerLid': 0.16, 'height': 1.04}, 'brows': {'raise': 0.2, 'arch': 0.15}, 'mouth': {'width': 1.35, 'curve': 0.62}},
    'laugh': {'eyes': {'close': 1, 'curve': 0.75, 'highlight': 0}, 'brows': {'raise': 0.4, 'arch': 0.25},
              'mouth': {'width': 1.45, 'curve': 0.4, 'down': 0.85, 'tongue': 1}},
    'sad': {'eyes': {'lid': 0.2, 'tilt': -0.3, 'height': 0.98}, 'brows': {'raise': 0.1, 'tilt': -0.55},
            'mouth': {'width': 0.95, 'curve': -0.55}},
    'worried': {'eyes': {'width': 1.04, 'height': 1.06}, 'brows': {'raise': 0.35, 'tilt': -0.5},
                'mouth': {'width': 0.8, 'curve': -0.25, 'skew': 0.12}},
    'angry': {'eyes': {'lid': 0.26, 'tilt': 0.45, 'lowerLid': 0.08}, 'brows': {'raise': -0.32, 'tilt': 0.7, 'arch': -0.1},
              'mouth': {'width': 1.0, 'curve': -0.42}},
    'surprised': {'eyes': {'width': 1.12, 'height': 1.2}, 'brows': {'raise': 0.8, 'arch': 0.35},
                  'mouth': {'width': 0.55, 'curve': 0, 'up': 0.55, 'down': 0.65}},
    'scared': {'eyes': {'width': 1.2, 'height': 1.28, 'pupil': 0.65, 'highlight': 0.8}, 'brows': {'raise': 0.75, 'tilt': -0.5},
               'mouth': {'width': 1.1, 'curve': -0.3, 'up': 0.2, 'down': 0.5}},
    'sleepy': {'eyes': {'lid': 0.52, 'highlight': 0.7}, 'brows': {'raise': -0.1, 'tilt': -0.12}, 'mouth': {'width': 0.7, 'curve': 0.1}},
    'thinking': {'eyes': {'lowerLid': 0.14, 'lid': 0.08}, 'brows': {'raise': 0.15, 'uneven': 0.35},
                 'mouth': {'width': 0.75, 'curve': -0.05, 'skew': 0.3}},
    'smirk': {'eyes': {'lid': 0.2, 'lowerLid': 0.12}, 'brows': {'raise': 0.05, 'uneven': 0.3}, 'mouth': {'width': 1.1, 'curve': 0.35, 'skew': -0.4}},
}
PARPADEO = {'eyes': {'close': 1, 'curve': -0.22, 'highlight': 0}}
GROSOR_LINEA = 0.13              # lo que queda de alto de un ojo cerrado
MIRADAS = {'left': (1, 0), 'right': (-1, 0), 'up': (0, 1), 'down': (0, -1)}   # la izquierda del personaje
TOPE_MIRADA = (40.0, 28.0)       # grados a los que los ojos ya no giran más

SPEC = frozenset('name head eyes pupils highlights mouth brows expressions play look blink'.split())
JUEGO = frozenset('frame expression blend amount'.split())
MIRA = frozenset('frame at blend'.split())
PARPADEA = frozenset('every seed at'.split())
CEJA = frozenset('objects material thickness'.split())


def suave(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ----------------------------------------------------------------------------------- las formas

def tira(puntos, aristas, cuantos=COLUMNAS):
    """(centro, medio ancho, medio alto, arriba, abajo) de una silueta plana: sus bordes en cada columna, medidos en
    mitades de su alto. `puntos` (n x 2), `aristas` (m x 2 índices)."""
    p = np.asarray(puntos, float)
    lo, hi = p.min(0), p.max(0)
    c, medio = (lo + hi) / 2, np.maximum((hi - lo) / 2, 1e-6)
    q = (p - c) / medio
    a, b = q[np.asarray(aristas)[:, 0]], q[np.asarray(aristas)[:, 1]]
    arriba, abajo = np.zeros(cuantos), np.zeros(cuantos)
    for j, x in enumerate(-np.cos(np.linspace(0, math.pi, cuantos)) * 0.999):
        cruza = (np.minimum(a[:, 0], b[:, 0]) <= x) & (np.maximum(a[:, 0], b[:, 0]) >= x)
        d = b[cruza] - a[cruza]
        u = np.where(abs(d[:, 0]) > 1e-9, (x - a[cruza][:, 0]) / np.where(abs(d[:, 0]) > 1e-9, d[:, 0], 1), 0.0)
        ys = a[cruza][:, 1] + d[:, 1] * u
        if len(ys):
            arriba[j], abajo[j] = ys.max(), ys.min()
    return c, medio[0], medio[1], arriba, abajo


def rejilla(arriba, abajo):
    """Los puntos (COLUMNAS x FILAS x 2) entre los dos bordes, con x de -1 a 1."""
    s = np.linspace(0, 1, FILAS)
    y = np.asarray(abajo)[:, None] * (1 - s) + np.asarray(arriba)[:, None] * s
    return np.stack([np.repeat(T[:, None], FILAS, 1), y], -1)


def caras():
    """Los cuadrados de una rejilla, mirando hacia afuera de la cara (x a la izquierda del personaje, y arriba)."""
    i = np.arange((COLUMNAS - 1) * FILAS).reshape(-1, FILAS)[:, :-1].ravel()
    return np.stack([i, i + FILAS, i + FILAS + 1, i + 1], 1)


def con(parte, valores):
    return dict(PARTES[parte], **(valores or {}))


def _parpados(x, v, nariz):
    """Hasta dónde bajan el de arriba y suben el de abajo: curvos, como el borde de un ojo de verdad."""
    techo = v['height'] * (1 - 2 * v['lid']) - v['tilt'] * (x * nariz + 0.2) + 0.3 * v['lid'] * (1 - 2 * x ** 2)
    return techo, -v['height'] * (1 - 2 * v['lowerLid']) + 0.5 * v['lowerLid'] * (1 - 1.5 * x ** 2)


def brillo(p, centro, v, nariz):
    """Los puntos de un brillo: crece o se achica, y si el párpado baja, baja con él en vez de aplastarse."""
    v = con('eyes', v)
    p = dentro(p, centro, v['highlight'])
    techo = float(_parpados(centro[0], v, nariz)[0]) / v['height']
    return p - [0, max(0.0, float(p[..., 1].max()) - techo + 0.12)]


def _hasta(a, b, k=0.1):
    """El menor de los dos, sin esquina donde se cruzan."""
    return (a + b - np.sqrt((a - b) ** 2 + k * k)) / 2


def ojo(p, v, nariz):
    """Una rejilla `p` (en mitades del ojo) con la expresión `v`. `nariz`: hacia qué lado (1 o -1) está. Las filas se
    reparten entre los párpados: aplastarlas contra ellos arrugaría la malla."""
    v = con('eyes', v)
    x, alto, bajo = p[:, 0, 0], p[:, -1, 1] * v['height'], p[:, 0, 1] * v['height']
    techo, piso = _parpados(x, v, nariz)
    if v['lid'] or v['tilt']:
        alto = _hasta(alto, techo)
    if v['lowerLid']:
        bajo = -_hasta(-bajo, -piso)
    medio, media = (alto + bajo) / 2, np.maximum(alto - bajo, 0) / 2
    if v['close']:
        linea = v['curve'] * (0.55 - x ** 2)
        medio = medio * (1 - v['close']) + linea * v['close']
        media = media * (1 - v['close'] * (1 - GROSOR_LINEA))
    q = np.empty_like(p)
    q[..., 0] = p[..., 0] * v['width']
    q[..., 1] = medio[:, None] + media[:, None] * np.linspace(-1, 1, FILAS)
    return q


def dentro(p, centro, veces):
    """Un brillo o una pupila, más grande o más chico alrededor de su centro."""
    return centro + (p - centro) * veces


def ceja(v, lado, nariz, grueso):
    """Los puntos de una ceja en mitades del ojo, con (0, 0) en su sitio de reposo. `grueso`: su medio alto."""
    v = con('brows', v)
    adentro = T * nariz
    medio = v['raise'] + v['uneven'] * lado - v['tilt'] * 0.6 * adentro + (0.12 + v['arch']) * (0.5 - T ** 2)
    ancho = grueso * np.sqrt(np.clip(1 - T ** 4, 0, 1)) * (0.75 + 0.25 * adentro)
    return rejilla(medio + ancho, medio - ancho)


def boca(v, neutra, grueso):
    """(boca, lengua) en mitades del ancho de la boca. `neutra`: los bordes (arriba, abajo) de la que ya tiene el
    personaje; `grueso`: el medio alto de su línea."""
    v = con('mouth', v)
    punta = np.sqrt(np.clip(1 - T ** 2, 0, 1))
    abierta = punta ** 0.85                          # apenas más llena que un óvalo
    if v['curve'] is None:
        arriba, abajo = np.asarray(neutra[0], float), np.asarray(neutra[1], float)
        medio = (arriba + abajo) / 2
    else:
        # la boca gira sobre la altura media de la que tenía: al sonreír suben las puntas y baja el medio
        medio = v['curve'] * (T ** 2 - 0.45) + float(np.mean(neutra[0]) + np.mean(neutra[1])) / 2
        g = grueso * np.clip(4 * punta, 0, 1)
        arriba, abajo = medio + g, medio - g
    de_lado = v['skew'] * 0.6 * T
    arriba, abajo = arriba + v['up'] * abierta + de_lado, abajo - v['down'] * abierta + de_lado
    p = rejilla(arriba, abajo)
    # la lengua asoma del fondo de la boca abierta; en una cerrada mide cero
    hondo = float(np.max(arriba - abajo))
    x = 0.62 * T
    fondo = np.interp(x, T, abajo) + grueso * 0.9
    alta = fondo + v['tongue'] * max(0.0, 0.42 * hondo - grueso) * punta
    q = rejilla(alta, fondo)
    q[..., 0] = x[:, None]
    return p * [v['width'], 1], q * [v['width'], 1]


def corrida(mira, hay_pupila, tam_pupila=0.5):
    """Cuánto se corre lo que mira (la pupila, o el ojo entero si no tiene), en mitades del ojo."""
    x, y = MIRADAS[mira]
    if hay_pupila:
        return np.array([x, y]) * max(0.0, 0.85 * (1 - tam_pupila))
    return np.array([x * 0.42, y * 0.24])


# ----------------------------------------------------------------------------------- el tiempo

def pesos(juego, nombres, cuadros):
    """{expresión: peso en cada fotograma}. Cada entrada empieza a cambiar en su `frame` y termina `blend` después; si otra
    llega antes, sale de donde iba."""
    n = {e: i for i, e in enumerate(nombres)}
    cuadros = np.asarray(cuadros, float)
    out = np.zeros((len(cuadros), len(n)))
    tramos = []                                      # (desde, dura, de dónde, a dónde)

    def en(f):
        for d, dura, a, b in reversed(tramos):
            if f >= d:
                return a + (b - a) * (float(suave((f - d) / dura)) if dura > 0 else 1.0)
        return np.zeros(len(n))
    for e in sorted(juego, key=lambda x: x['frame']):
        b = np.zeros(len(n))
        if e['expression'] in n:                     # neutral no pesa: es la forma de reposo
            b[n[e['expression']]] = e.get('amount', 1.0)
        tramos.append((e['frame'], float(e.get('blend', 4)), en(e['frame']), b))
    for i, f in enumerate(cuadros):
        out[i] = en(f)
    return {e: out[:, i] for e, i in n.items()}


def parpadeos(desde, hasta, fps, cada=3.2, semilla=1, evita=()):
    """Los fotogramas en que se cierran los ojos, a ritmo de persona: nunca parejo, y a veces dos seguidos. `evita`:
    [(desde, hasta)] en los que no parpadea."""
    dado = np.random.default_rng(int(semilla))
    out, f = [], desde + dado.uniform(0.35, 0.9) * cada * fps
    while f < hasta - 0.2 * fps:
        libre = next((b for a, b in evita if a <= f <= b), None)
        if libre is not None:
            f = libre + dado.uniform(0.15, 0.4) * fps
            continue
        out.append(int(round(f)))
        f += 0.32 * fps if dado.random() < 0.12 else dado.uniform(0.55, 1.45) * cada * fps
    return out


def cierre(golpes, cuadros, fps):
    """Cuánto están cerrados los ojos (0 a 1) en cada fotograma: cierran en 0.08 s y abren en 0.16."""
    c = np.asarray(cuadros, float)
    out = np.zeros(len(c))
    for g in golpes:
        s = (c - g) / fps
        out = np.maximum(out, np.where(s < 0, np.clip(1 + s / 0.083, 0, 1), np.clip(1 - (s - 0.02) / 0.15, 0, 1)))
    return suave(out)


def mirada(adelante, arriba, izquierda, d):
    """(x, y) de -1 a 1 de una mirada en la dirección `d`, en los ejes de la cara. x crece hacia la izquierda del personaje."""
    d = np.asarray(d, float)
    x, y, z = float(d @ izquierda), float(d @ arriba), float(d @ adelante)
    lado, alto = math.degrees(math.atan2(x, z)), math.degrees(math.atan2(y, math.hypot(x, z)))
    return max(-1.0, min(1.0, lado / TOPE_MIRADA[0])), max(-1.0, min(1.0, alto / TOPE_MIRADA[1]))


# ----------------------------------------------------------------------------------- validar

def _num(r, d, k, donde, desde=None, hasta=None):
    v = d.get(k)
    if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                          or desde is not None and v < desde or hasta is not None and v > hasta):
        rango = '' if desde is None else ' desde %g' % desde if hasta is None else ' de %g a %g' % (desde, hasta)
        r.error(donde, '%s tiene que ser un número%s, no %r' % (k, rango, v))


def _nombres(r, spec, k, donde='spec'):
    v = spec.get(k)
    v = [v] if isinstance(v, str) else v
    if v is None:
        return []
    if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v):
        r.error(donde, '%s es el nombre de un objeto o una lista de nombres' % k)
        return []
    for x in v:
        r.existe(x, donde, k)
    return v


def catalogo(spec):
    """Las expresiones que hay: las de siempre y las propias, que parten de otra (`from`) y cambian lo que dicen."""
    out = dict(EXPRESIONES)
    for n, e in (spec.get('expressions') or {}).items():
        base = out.get(e.get('from', 'neutral'), {})
        out[n] = {p: dict(base.get(p, {}), **e.get(p, {})) for p in PARTES if p in base or p in e}
    return out


def _fotograma(r, spec, k, claves, obligatorias):
    out = []
    for i, e in enumerate(r.lista(spec, k)):
        donde = '%s[%d]' % (k, i)
        if r.dic(e, donde, claves, obligatorias):
            _num(r, e, 'frame', donde)
            _num(r, e, 'blend', donde, 0)
            out.append((e, donde))
    return out


def revisar(spec, objetos):
    """(errores, avisos) del spec de `face`. `objetos`: los nombres de la escena."""
    r = _Revision(set(objetos), None, 24, 1.0)
    if not r.dic(spec, 'spec', SPEC, ('head', 'eyes')):
        return r.errores, r.avisos
    r.existe(spec['head'], 'spec', 'head')
    usados = [n for k in ('eyes', 'pupils', 'highlights', 'mouth') for n in _nombres(r, spec, k)]
    c = spec.get('brows')
    if c is not None and not isinstance(c, bool) and r.dic(c, 'brows', CEJA):
        usados += _nombres(r, c, 'objects', 'brows')
        _num(r, c, 'thickness', 'brows', 0.01, 1)
    for n in sorted({n for n in usados if usados.count(n) > 1}):
        r.error('spec', '«%s» está dos veces: cada pieza es una sola cosa' % n)
    propias = spec.get('expressions') or {}
    hay = set(EXPRESIONES)
    if r.dic(propias, 'expressions', propias if isinstance(propias, dict) else ()):
        for n, e in propias.items():
            donde = 'expressions «%s»' % n
            if n == 'neutral':
                r.error(donde, 'neutral es la cara tal como está modelada')
            if not r.dic(e, donde, set(PARTES) | {'from'}):
                continue
            if e.get('from', 'neutral') not in hay:
                r.error(donde, 'from: no hay una expresión «%s» antes que esta%s' % (e['from'], parecida(e['from'], hay)))
            for p in PARTES:
                if p in e and r.dic(e[p], '%s %s' % (donde, p), PARTES[p]):
                    for k in PARTES[p]:
                        _num(r, e[p], k, '%s %s' % (donde, p), -5, 5)
            hay.add(n)
    for e, donde in _fotograma(r, spec, 'play', JUEGO, ('frame', 'expression')):
        if e['expression'] not in hay:
            r.error(donde, 'no hay una expresión «%s»%s. Hay: %s' % (e['expression'], parecida(e['expression'], hay), ', '.join(sorted(hay))))
        _num(r, e, 'amount', donde, 0, 1)
    for e, donde in _fotograma(r, spec, 'look', MIRA, ('frame',)):
        v = e.get('at')
        if isinstance(v, str) and v != 'camera':
            r.existe(v, donde, 'at')
        elif v is not None and not isinstance(v, str) and not (isinstance(v, list) and len(v) == 3 and all(
                isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)):
            r.error(donde, 'at es un objeto, "camera", un punto [x, y, z] o null (al frente)')
    b = spec.get('blink')
    if b is not None and not isinstance(b, bool) and r.dic(b, 'blink', PARPADEA):
        _num(r, b, 'every', 'blink', 0.5, 60)
        _num(r, b, 'seed', 'blink', 0)
        if b.get('at') is not None and not (isinstance(b['at'], list) and all(isinstance(x, (int, float)) for x in b['at'])):
            r.error('blink', 'at es la lista de fotogramas en que parpadea')
    return r.errores, r.avisos

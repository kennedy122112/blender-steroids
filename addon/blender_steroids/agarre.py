"""Manos con dedos que se cierran sobre una cosa hasta tocarla (`hand`), sin Blender: la mano mide la cosa donde la
agarra, elige cómo (envolverla, sostenerla desde abajo o pellizcarla) y dobla cada dedo, articulación por articulación,
hasta el contacto. Por eso el agarre sale distinto con una aguja, una lanza, una taza o una pelota. `ops.py` le presta la
cosa y funde las piezas en una malla. Solo NumPy; se prueba con tests/test_agarre.py.

La mano se piensa en sus ejes: `f` hacia donde apuntan los dedos, `n` lo que mira la palma, `t` hacia el pulgar. El origen
está en los nudillos y la cara de la palma es n = 0. Las medidas van en fracciones de su largo (`size`, de la muñeca a la
punta del dedo del medio)."""
import math

import numpy as np

try:
    from .validar import SpecInvalido
except ImportError:              # fuera del add-on (los tests) se carga suelto
    from validar import SpecInvalido

AGARRES = ('auto', 'wrap', 'support', 'pinch')
PALMAS = {'in': None, 'up': (0, 0, 1), 'down': (0, 0, -1)}
LADOS = ('left', 'right')
_NOMBRES = ('index', 'middle', 'ring', 'pinky')

# índice, medio, anular, meñique: grosor (radio), largo relativo y cuánto se abre en abanico con algo grande (grados)
_DEDOS = ((.073, .96, 11), (.075, 1.03, 3), (.071, .98, -5), (.062, .84, -13))
_FALANGES = (.215, .17, .13)
_TOPES = (88.0, 108.0, 75.0)                 # lo que dobla cada articulación
_PULGAR = (.17, .165, .125)                  # metacarpo y dos falanges
_R_PULGAR = (.10, .096, .086, .076)
_PALMA = .36                                 # de los nudillos a la muñeca
_BASE = np.array((-.30, -.06))               # donde nace el pulgar, en (f, n)
_PASO = 3.0
_HUNDE = .06                                 # la yema se aplasta un poco: fracción del radio que entra en la cosa


def _u(v):
    l = np.linalg.norm(v)
    return v / l if l > 1e-12 else v


def _anchos():
    """Dónde va cada dedo a lo largo de `t` (del índice, junto al pulgar, al meñique) y la mitad del ancho de la mano."""
    medio = sum(d[0] for d in _DEDOS) * .97
    x, t = medio, []
    for r, _, _ in _DEDOS:
        x -= r * .97
        t.append(x)
        x -= r * .97
    return t, medio


_T, _MEDIO = _anchos()


class Marco:
    """Los ejes de la mano en el mundo, dónde está y su tamaño."""

    def __init__(self, f, n, t, o, s):
        self.f, self.n, self.t, self.o, self.s = _u(f), _u(n), _u(t), np.asarray(o, float), float(s)

    def mundo(self, p):
        p = np.atleast_2d(p) * self.s
        return self.o + p[:, :1] * self.f + p[:, 1:2] * self.n + p[:, 2:3] * self.t

    def corre(self, d):
        """Se corre `d` (en los ejes de la mano, en fracciones de su largo)."""
        self.o = self.mundo(d)[0]


# ----------------------------------------------------------------------------------- medir la cosa

def _eje(cosa, c, r):
    """El eje de lo que hay alrededor de `c`, si es alargado (un mango, un palo, un asa); si no, None."""
    p = cosa.puntos
    p = p[np.linalg.norm(p - c, axis=1) < r]
    if len(p) < 12:
        return None
    w, v = np.linalg.eigh(np.cov((p - p.mean(0)).T))
    return v[:, 2] if w[2] > 2.6 * max(w[1], 1e-12) else None


def _sale(cosa, c, d):
    """Cuánto hay desde `c` hasta la superficie yendo hacia `d`."""
    q = cosa.rayo(c, d)
    if q is not None:
        return float(np.dot(q - c, d))
    return max(0.0, float(((cosa.puntos - c) @ d).max()))


def _centro(cosa, en):
    """El punto de agarre, llevado adentro de la cosa si el que dieron cae afuera."""
    if en is None:
        return (cosa.puntos.min(0) + cosa.puntos.max(0)) / 2
    c = np.asarray(en, float)
    if cosa.dist(c[None])[0] <= 0:
        return c
    for d in np.eye(3):                       # en el hueco de una taza también vale: hay pared a los dos lados
        if cosa.rayo(c, d) is not None and cosa.rayo(c, -d) is not None:
            return c
    q = cosa.cercano(c)
    return q + _u(q - c) * 1e-4


def _ejes(brazo, c, lado, palma, eje):
    """(f, n, t): los dedos siguen al antebrazo, cruzados con el eje de lo que se agarra; el pulgar, para arriba o hacia adentro."""
    d = _u(c - brazo)
    s = 1.0 if lado == 'right' else -1.0
    if eje is not None and abs(np.dot(eje, d)) < .93:
        if palma is None:
            f = _u(d - np.dot(d, eje) * eje)
            t = eje if eje[2] >= 0 else -eje
            if abs(eje[2]) < .35 and (s * np.cross(t, f))[2] > 0:     # un manubrio: se toma por arriba
                t = -t
            return f, s * np.cross(t, f), t
        n = _u(palma - np.dot(palma, eje) * eje)
        f = _u(np.cross(n, eje))
        f = f if np.dot(f, d) >= 0 else -f
        return f, n, s * np.cross(f, n)
    if palma is None:
        t = np.array((0, 0, 1.0)) if abs(d[2]) < .9 else np.array((0, -1.0, 0))
        t = _u(t - np.dot(t, d) * d)
        return d, s * np.cross(t, d), t
    n = palma - np.dot(palma, d) * d
    if np.linalg.norm(n) < .15:               # la palma mira para donde va el brazo: la mano se dobla en la muñeca
        n, f = palma, _u(np.array((0, 0, 1.0)) - palma[2] * palma)
        return f, n, s * np.cross(f, n)
    n = _u(n)
    return d, n, s * np.cross(d, n)


# ----------------------------------------------------------------------------------- dedos

def _cadena(k, largos, phi, abre=0.0):
    """Las articulaciones de un dedo desde `k`, en (f, n, t): `phi` es hacia dónde va cada falange, de f (0) a n (90)."""
    p = [np.asarray(k, float)]
    ca, sa = math.cos(math.radians(abre)), math.sin(math.radians(abre))
    for l, a in zip(largos, phi):
        c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
        p.append(p[-1] + l * np.array((c * ca, s, c * sa)))
    return np.array(p)


def _muestras(p, r, n=6):
    """Puntos y radios a lo largo de una cadena (sin el arranque, que está dentro de la mano)."""
    q, w = [], []
    for i in range(len(p) - 1):
        for u in np.linspace(.25 if i == 0 else 0, 1, n):
            q.append(p[i] + (p[i + 1] - p[i]) * u)
            w.append(r[i] + (r[i + 1] - r[i]) * u)
    return np.array(q), np.array(w)


def _a_cadena(q, p, r):
    """Distancia de los puntos `q` a la superficie de un dedo ya puesto."""
    mejor = np.full(len(q), 1e9)
    for i in range(len(p) - 1):
        d = p[i + 1] - p[i]
        u = np.clip((q - p[i]) @ d / max(d @ d, 1e-12), 0, 1)
        mejor = np.minimum(mejor, np.linalg.norm(q - (p[i] + u[:, None] * d), axis=1) - (r[i] + (r[i + 1] - r[i]) * u))
    return mejor


class _Mano:
    def __init__(self, cosa, marco):
        self.cosa, self.m, self.dedos = cosa, marco, []       # dedos: (articulaciones, radios, toca)

    def holgura(self, p, r, estorban=(), palma=True):
        """Lo que le falta a cada punto de una cadena para tocar algo (negativo: ya entró)."""
        q, w = _muestras(p, r)
        h = self.cosa.dist(self.m.mundo(q)) / self.m.s - w * (1 - _HUNDE) if self.cosa else np.full(len(q), 1e9)
        if palma:                             # la yema vuelve sobre la palma y ahí se apoya
            sobre = (q[:, 0] < .02) & (q[:, 0] > -_PALMA) & (np.abs(q[:, 2]) < _MEDIO + .05) & (np.arange(len(q)) >= 6)
            h = np.where(sobre, np.minimum(h, q[:, 1] - w * .92), h)
        for pp, rr, _ in estorban:
            h = np.minimum(h, _a_cadena(q, pp, rr) - w * .9)
        return h

    def toca(self, p, r):
        if not self.cosa:
            return False
        q, w = _muestras(p, r, 12)
        return bool((self.cosa.dist(self.m.mundo(q)) / self.m.s - w < .022).any())

    def cerrar(self, armar, topes, libre):
        """Dobla las articulaciones de a poco, de la base a la punta, y cada una se detiene donde algo la frena."""
        a = [0.0] * len(topes)
        while True:
            movio = False
            for j, tope in enumerate(topes):
                if j == 2 and a[2] > .8 * a[1] + 12:          # la punta no se dobla sola
                    continue
                paso = min(_PASO, tope - a[j])
                while paso > .2:
                    b = list(a)
                    b[j] += paso
                    if libre(armar(b)):
                        a, movio = b, True
                        break
                    paso /= 2
            if not movio:
                return armar(a), a


def _dedos(mano, abanico, topes, arranque=None):
    angulos = []
    for i, (r, l, ab) in enumerate(_DEDOS):
        k = (0, -r * 1.1, _T[i])
        radios = (r * 1.08, r * 1.05, r * .98, r * .88)
        largos = [x * l for x in _FALANGES]

        def armar(a, k=k, largos=largos, ab=ab):
            return _cadena(k, largos, np.cumsum(a), ab * abanico)
        if arranque is not None:
            p, a = armar(arranque[i]), arranque[i]
        else:
            def libre(p, radios=radios):
                return (mano.holgura(p, radios) > 0).all()
            # si estirado ya choca (un vaso que se abre hacia arriba), primero se abre hacia atrás
            atras = next((x for x in np.arange(0, 46, _PASO) if libre(armar((-x, 0, 0)))), 0.0)
            p, a = mano.cerrar(lambda a, x=atras: armar((a[0] - x, a[1], a[2])), topes, libre)
            a[0] -= atras
        mano.dedos.append((p, radios, mano.toca(p, radios)))
        angulos.append([round(float(x), 1) for x in a])
    return angulos


def _pulgar_envuelve(mano, t_pulgar, topes=(48.0, 58.0, 70.0)):
    """El pulgar sale hacia donde mira la palma y vuelve sobre los dedos, por el otro lado de la cosa."""
    base = np.array((_BASE[0], _BASE[1], _MEDIO * .45))

    def armar(a, abre):
        p = _cadena(base, _PULGAR, [abre - a[0], abre - a[0] - a[1], abre - a[0] - a[1] - a[2]])
        p[1, 2] = base[2] + (t_pulgar - base[2]) * .75
        p[2:, 2] = t_pulgar
        return p

    def libre(p):
        return (mano.holgura(p, _R_PULGAR, mano.dedos, palma=False)[4:] > 0).all()
    for abre in range(112, 176, 6):
        if libre(armar((0, 0, 0), abre)):
            return mano.cerrar(lambda a: armar(a, abre), topes, libre)[0]
    return None


def _pulgar_al_costado(mano):
    """El pulgar sale por el costado de la palma y sube hasta apretar el borde."""
    base = np.array((-.27, -.10, _MEDIO * .5))
    codo = np.array((-.15, -.098, _MEDIO + .055))

    def armar(a):
        p, ang = [base, codo], -4.0
        for l, x in zip(_PULGAR[1:], a):
            ang += x
            c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            p.append(p[-1] + l * np.array((.30 * c + .10, s, c)) / math.hypot(1, .3 * c + .1))
        return np.array(p)

    def libre(p):
        return (mano.holgura(p, _R_PULGAR, palma=False)[6:] > 0).all()
    return mano.cerrar(armar, (96.0, 45.0), libre)[0]


def _pulgar_pellizca(p_indice, r_indice, hueco):
    """El pulgar que pone su yema frente a la del índice, con `hueco` entre las dos: (articulaciones, el medio, la dirección)."""
    d = p_indice[3] - p_indice[2]
    phi = math.atan2(d[1], d[0])
    m = np.array((-math.sin(phi), math.cos(phi), 0))
    yema = p_indice[3] + m * r_indice[3]
    meta = yema + m * (hueco + _R_PULGAR[3])
    base = np.array((_BASE[0], _BASE[1], _MEDIO * .45))
    v = (meta - base)[:2]
    lejos, a, b = np.linalg.norm(v), 0.0, 75.0

    if lejos > sum(_PULGAR) * .985:
        return None, yema, m

    def punta(x):
        return _cadena((0, 0, 0), _PULGAR, [0, -x, -2 * x])[3][:2]
    for _ in range(40):
        x = (a + b) / 2
        a, b = (x, b) if np.linalg.norm(punta(x)) > lejos else (a, x)
    q = punta(x)
    g = math.degrees(math.atan2(v[1], v[0]) - math.atan2(q[1], q[0]))
    p = _cadena(base, _PULGAR, [g, g - x, g - 2 * x])
    p[1, 2], p[2, 2], p[3, 2] = base[2] + (meta[2] - base[2]) * .4, base[2] + (meta[2] - base[2]) * .8, meta[2]
    return p, yema + m * hueco / 2, m


# ----------------------------------------------------------------------------------- agarrar

def _apoyar(cosa, marco):
    """Aleja la mano lo justo para que la palma toque la cosa sin entrar en ella."""
    g = np.array([(f, 0, t) for f in np.linspace(-.30, 0, 7) for t in np.linspace(-_MEDIO * .8, _MEDIO * .8, 7)])
    for _ in range(8):
        h = float(cosa.dist(marco.mundo(g)).min()) / marco.s
        if h > -1e-3:
            return
        marco.corre((0, h, 0))


def agarrar(cosa, brazo, tam, lado='right', en=None, palma='in', agarre='auto'):
    """La mano cerrada sobre `cosa`. `brazo`: de dónde viene el antebrazo (el codo). Devuelve (piezas, informe): las piezas son
    cadenas (puntos del mundo, radios) y elipsoides que `ops.py` funde."""
    brazo = np.asarray(brazo, float)
    c = _centro(cosa, en)
    if np.linalg.norm(c - brazo) < tam * .3:
        raise SpecInvalido('arm está pegado a lo que agarra: es de donde viene el antebrazo (el codo), a más de media mano')
    p = PALMAS[palma] if isinstance(palma, str) else palma
    p = None if p is None else _u(np.asarray(p, float))
    eje = _eje(cosa, c, tam * .6)
    f, n, t = _ejes(brazo, c, lado, p, eje)

    def mide(d):
        return (_sale(cosa, c, d) + _sale(cosa, c, -d)) / tam
    ancho, hondo, alto = mide(f), mide(n), mide(t)
    if eje is None:
        # un rayo apenas inclinado sale enseguida por la cara de una bandeja: el ancho es el de todo lo que hay a la altura
        # de la mano (de un mango no: ahí vecino puede estar el resto de la cosa)
        q = (cosa.puntos - c) @ np.array([f, t]).T
        q = q[np.abs(q[:, 1]) < _MEDIO * tam, 0]
        ancho = max(ancho, float(np.ptp(q)) / tam) if len(q) else ancho
    if agarre == 'auto':
        if max(ancho, hondo) < .26 and alto < .6:
            agarre = 'pinch'
        elif eje is None and (p is not None and abs(p[2]) > .7 or p is None and ancho > .95):
            agarre = 'support'                # no cabe en la mano: va encima de la palma
            if p is None:
                f, n, t = _ejes(brazo, c, lado, np.array((0, 0, 1.0)), None)
                ancho, hondo, alto = mide(f), mide(n), mide(t)
        else:
            agarre = 'wrap'

    m = Marco(f, n, t, c, tam)
    mano = _Mano(cosa, m)
    abanico = min(1.0, max(0.0, (ancho - .45) / .6))
    if agarre == 'pinch':
        # la yema del pulgar frente a la del índice y los otros dedos abiertos; el índice dobla más si el pulgar no llega
        for x in range(0, 40, 2):
            mano.dedos = []
            _dedos(mano, 0, _TOPES, [(50 + x * .5, 46 + x * .6, 24 + x * .4), (36, 44, 24), (25, 38, 22), (15, 32, 18)])
            ind, r_ind, _ = mano.dedos[0]
            d = _pulgar_pellizca(ind, r_ind, .02)[2]
            dm = _u(d[0] * m.f + d[1] * m.n)
            hueco = min(.4, mide(dm))
            pul, medio, _ = _pulgar_pellizca(ind, r_ind, hueco)
            if pul is not None:
                break
        corre = c + dm * (_sale(cosa, c, dm) - _sale(cosa, c, -dm)) / 2 - m.mundo(medio)[0]
        m.o = m.o + corre
        mano.dedos = [(q, r, mano.toca(q, r)) for q, r, _ in mano.dedos]
    else:
        # la cara de la cosa que mira a la palma; si `c` está en su hueco (una taza), la de afuera
        cara = cosa.rayo(c, -n)
        if cara is not None and cosa.dist(c[None])[0] > 0:
            cara = cosa.rayo(cara - n * 1e-4 * tam, -n) if cosa.rayo(cara - n * 1e-4 * tam, -n) is not None else cara
        cara = c - n * _sale(cosa, c, -n) if cara is None else cara
        if agarre == 'support':               # la palma se apoya plana en la cara que sostiene
            e, q = np.eye(3) * 1e-3 * tam, cara - n * .02 * tam
            g = _u(np.array([cosa.dist((q + x)[None])[0] - cosa.dist((q - x)[None])[0] for x in e]))
            if np.dot(g, -n) > .8:
                m.n = -g
                m.f = _u(f - np.dot(f, m.n) * m.n)
                m.t = np.cross(m.f, m.n) * (1.0 if lado == 'right' else -1.0)
                f, n, t = m.f, m.n, m.t
        if agarre == 'wrap':
            # algo fino va en la raíz de los dedos; algo grueso, más adelante, para que el pulgar llegue por detrás
            fc = min(.34, max(-.07, _BASE[0] + .10 + ancho / 2))
            m.o = cara
            m.corre((-fc, 0, 0))
        else:
            # el borde de adelante, donde doblan los dedos; el del costado, al alcance del pulgar
            tc = min(.2, max(-.45, _MEDIO + .02 - _sale(cosa, c, t) / tam))
            # un borde en diagonal queda a otra distancia de cada dedo: manda el más lejano
            filas = [c + t * (x - tc) * tam for x in _T]
            fb = max([_sale(cosa, q, f) for q in filas if cosa.dist(q[None])[0] <= 0] or [_sale(cosa, c, f)]) / tam
            fc = min(.25, max(-.55, .10 - fb))
            m.o = cara
            m.corre((-fc, 0, -tc))
        _apoyar(cosa, m)
        _dedos(mano, abanico, _TOPES)
        if agarre == 'wrap':
            arriba = _sale(cosa, c, t) / tam
            afuera = _MEDIO + 1.3 * _R_PULGAR[2]
            pul = _pulgar_envuelve(mano, afuera if arriba > afuera + (0 if eje is not None else .25) else max(.05, arriba * .55))
        else:
            pul = None
        if pul is None:
            pul = _pulgar_al_costado(mano)
    toca = {nom: d[2] for nom, d in zip(_NOMBRES, mano.dedos)}
    toca['thumb'] = mano.toca(pul, _R_PULGAR)
    return _piezas(m, mano.dedos, pul, brazo), _informe(m, mano.dedos, pul, agarre, toca, (ancho, hondo, alto))


def suelta(muneca, brazo, tam, lado='right', palma='in', cierra=.25):
    """Una mano sin nada: abierta (`cierra` 0), relajada o en puño (1), con la muñeca en `muneca`."""
    brazo, w = np.asarray(brazo, float), np.asarray(muneca, float)
    p = PALMAS[palma] if isinstance(palma, str) else palma
    f, n, t = _ejes(brazo, w + (w - brazo) * 1e-3 if np.linalg.norm(w - brazo) > 1e-9 else w + (0, -1, 0), lado,
                    None if p is None else _u(np.asarray(p, float)), None)
    m = Marco(f, n, t, w, tam)
    m.corre((_PALMA, .128, 0))
    mano = _Mano(None, m)
    topes = [x * cierra for x in _TOPES]
    _dedos(mano, 1 - cierra, topes)
    k = min(1.0, .25 + cierra)
    pul = _pulgar_envuelve(mano, _MEDIO + .06, (48 * k, 58 * k, 70 * k)) if cierra > .5 else _pulgar_al_costado(mano)
    if cierra <= .5:                           # abierta: el pulgar acompaña a los dedos, un poco separado
        pul = np.array([(-.27, -.10, _MEDIO * .5), (-.15, -.07, _MEDIO + .05), (-.03, -.02 + .1 * cierra, _MEDIO + .15),
                        (.09, .02 + .2 * cierra, _MEDIO + .19)])
    return _piezas(m, mano.dedos, pul, brazo), _informe(m, mano.dedos, pul, 'open', {}, None)


def _informe(m, dedos, pul, agarre, toca, medidas):
    w = m.mundo((-_PALMA, -.128, 0))[0]
    inf = {'grip': agarre, 'wrist': [round(float(x), 4) for x in w],
           'fingertips': {nom: [round(float(x), 4) for x in m.mundo(d[0][3])[0]] for nom, d in zip(_NOMBRES, dedos)}}
    inf['fingertips']['thumb'] = [round(float(x), 4) for x in m.mundo(pul[3])[0]]
    inf['palm'] = [round(float(x), 3) for x in m.n]
    if medidas:
        inf['objectSize'] = [round(float(x) * m.s, 4) for x in medidas]
        inf['touching'] = [k for k in ('thumb',) + _NOMBRES if toca.get(k)]
    return inf


def _piezas(m, dedos, pul, brazo):
    """Lo que `ops.py` funde: ('cadena', puntos, radios) y ('bola', centro, ejes por su medida)."""
    s, P = m.s, []

    def cadena(p, r):
        P.append(('cadena', m.mundo(p), np.asarray(r) * s))
    for i, (p, r, _) in enumerate(dedos):
        cadena(p, r)
        # el dorso: del nudillo a la muñeca, un poco hundido entre uno y otro
        g = _DEDOS[i][0]
        cadena([(-.31, -.125, _T[i] * .62), (-.15, -.115, _T[i] * .88), p[0]], (g * 1.3, g * 1.32, g * 1.08))
    cadena(pul, _R_PULGAR)
    # el pliegue entre el pulgar y el índice, por detrás de la palma
    codo = np.array((min(-.13, pul[1][0]), min(-.075, pul[1][1]), min(_MEDIO, pul[1][2])))
    for q in np.linspace(0, 1, 5):
        cadena([(-.27, -.10, _MEDIO * .45), codo * (1 - q) + np.array((-.16, -.098, _T[0])) * q, (-.02 - .10 * q, -.088, _T[0] + .012 * (1 - q))],
               (.08, .066, .062))
    P.append(('bola', m.mundo((-.185, -.112, -.01))[0], np.array((m.f * .185, m.n * .108, m.t * (_MEDIO * .93))) * s))
    P.append(('bola', m.mundo((-.235, -.09, _MEDIO * .42))[0], np.array((m.f * .125, m.n * .085, m.t * .12)) * s))      # monte del pulgar
    w = m.mundo((-_PALMA + .03, -.128, 0))[0]
    d = _u(np.asarray(brazo) - w)
    atras = _u(-m.f)
    if np.dot(d, atras) < .35:                 # la muñeca dobla hasta donde puede
        d = _u(d - np.dot(d, atras) * atras + atras * .37 * np.linalg.norm(d - np.dot(d, atras) * atras))
    P.append(('cadena', np.array([m.mundo((-.16, -.118, -.005))[0], w, w + d * .36 * s]), np.array((.105, .128, .135)) * s))
    return P


# ----------------------------------------------------------------------------------- malla de las piezas

def tubo(puntos, radios, seg=28, n=9):
    """Un dedo por sus articulaciones: tramos casi rectos con los codos marcados, algo de cintura y las puntas redondas."""
    J, pts, rad = np.asarray(puntos, float), [], []
    for i in range(len(J) - 1):
        for k in range(n):
            u = k / n
            pts.append(J[i] + (J[i + 1] - J[i]) * u)
            rad.append((radios[i] + (radios[i + 1] - radios[i]) * u) * (1 - .085 * math.sin(math.pi * u)))
    pts, rad = np.array(pts + [J[-1]]), rad + [radios[-1]]
    for _ in range(4):
        pts[1:-1] = (pts[:-2] + 2 * pts[1:-1] + pts[2:]) / 4
    for fin in (False, True):
        o, v, r = (pts[-1], pts[-2], rad[-1]) if fin else (pts[0], pts[1], rad[0])
        d = _u(o - v)
        e = [(o + d * r * math.sin(a), max(r * math.cos(a), r * .04)) for a in np.linspace(0, math.pi / 2, 7)[1:]]
        e = e if fin else e[::-1]
        q, w = np.array([x[0] for x in e]), [x[1] for x in e]
        pts, rad = (np.vstack([pts, q]), rad + w) if fin else (np.vstack([q, pts]), w + rad)
    T = np.gradient(pts, axis=0)
    T /= np.maximum(np.linalg.norm(T, axis=1), 1e-12)[:, None]
    N = np.array((0, 0, 1.0)) if abs(T[0][2]) < .9 else np.array((1.0, 0, 0))
    ang = np.arange(seg) * 2 * math.pi / seg
    V = []
    for p, r, tg in zip(pts, rad, T):
        N = _u(N - np.dot(N, tg) * tg)
        B = np.cross(tg, N)
        V.append(p + r * (np.cos(ang)[:, None] * N + np.sin(ang)[:, None] * B))
    m = len(pts)
    F = [[i * seg + s, i * seg + (s + 1) % seg, (i + 1) * seg + (s + 1) % seg, (i + 1) * seg + s] for i in range(m - 1) for s in range(seg)]
    return np.vstack(V), F + [list(range(seg))[::-1], [(m - 1) * seg + s for s in range(seg)]]


def bola(c, ejes, nu=48, nv=28):
    V, F = [], []
    for j in range(nv):
        a = math.pi * (j + .5) / nv
        for i in range(nu):
            b = 2 * math.pi * i / nu
            V.append(c + math.sin(a) * math.cos(b) * ejes[0] + math.sin(a) * math.sin(b) * ejes[1] + math.cos(a) * ejes[2])
    F = [[j * nu + i, j * nu + (i + 1) % nu, (j + 1) * nu + (i + 1) % nu, (j + 1) * nu + i] for j in range(nv - 1) for i in range(nu)]
    return np.array(V), F + [list(range(nu)), [(nv - 1) * nu + i for i in range(nu)]]


def malla(piezas, engorda=0.0):
    """Vértices y caras de todas las piezas, sueltas (cada una cerrada), con `engorda` metros de más en cada radio."""
    V, F, k = [], [], 0
    for tipo, a, b in piezas:
        if tipo == 'cadena':
            v, f = tubo(a, np.asarray(b) + engorda)
        else:
            v, f = bola(a, np.array([e * (1 + engorda / np.linalg.norm(e)) for e in b]))
        V.append(v)
        F += [[i + k for i in c] for c in f]
        k += len(v)
    return np.vstack(V), F


def revisar(o):
    """Los errores de los parámetros de un `hand` (textos), sin mirar la escena."""
    mal = []

    def punto(k):
        v = o.get(k)
        return isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
    if not punto('arm'):
        mal.append('arm es el punto [x, y, z] de donde viene el antebrazo (el codo)')
    if o.get('at') is not None and not punto('at'):
        mal.append('at es el punto [x, y, z] por donde agarra')
    if not o.get('holds') and o.get('at') is None:
        mal.append('falta holds (el objeto que agarra) o, si va sin nada, at (dónde está la muñeca)')
    if o.get('hand', 'right') not in LADOS:
        mal.append('hand es "left" o "right", no %r' % (o.get('hand'),))
    if o.get('grip', 'auto') not in AGARRES:
        mal.append('grip es %s, no %r' % (', '.join(AGARRES), o.get('grip')))
    pal = o.get('palm', 'in')
    if not (isinstance(pal, str) and pal in PALMAS or punto('palm') and any(pal)):
        mal.append('palm (hacia dónde mira la palma) es "in", "up", "down" o una dirección [x, y, z], no %r' % (pal,))
    for k, lo, hi in (('size', 1e-4, 1e4), ('curl', 0, 1)):
        x = o.get(k)
        if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or not lo <= x <= hi):
            mal.append('%s tiene que ser un número%s, no %r' % (k, ' de 0 a 1' if k == 'curl' else ' en metros', x))
    return mal

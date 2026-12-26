"""Tomar, llevar y dejar cosas en una toma (`sequence`), sin Blender: por dónde se agarra cada cosa, dónde se para el
personaje y cuánto se agacha para alcanzarla, y los brazos y la cosa fotograma a fotograma. `rig.py` mide la escena y lo
lleva a Blender. Solo NumPy; se prueba con tests/test_manos.py.

El cuerpo lo mueve la toma (esqueleto.py) como siempre; los brazos ocupados se resuelven al final, encima de lo que haga
cada clip. La cosa no cuelga de la mano: va donde la mano puede llevarla, siempre derecha, y la mano va a buscarla."""
import math

import numpy as np

try:
    from . import esqueleto as E
    from .validar import SpecInvalido
except ImportError:              # fuera del add-on (los tests) se carga suelto
    import esqueleto as E
    from validar import SpecInvalido

HUESO = 'lleva_'                 # el hueso que mueve cada cosa: lleva_Tapa
AGARRES = ('top', 'side')
MANOS = ('L', 'R', 'both')
_LLEGA = 0.97                    # del largo del brazo: del todo estirado, el codo salta
_MUNECA = 40.0                   # lo que se dobla la muñeca
_CADERA, _COLUMNA, _PECHO = 52.0, 32.0, 28.0             # lo que se inclina cada uno, agachado del todo
_REJILLA = 36


# ----------------------------------------------------------------------------------- la escena

class Cosa:
    """Un objeto de la escena: sus puntos y triángulos en el mundo, su origen y su giro."""

    def __init__(self, nombre, v, t, origen=(0, 0, 0), giro=None, matriz=None):
        self.nombre, self.v, self.t = nombre, np.asarray(v, float), np.asarray(t, int)
        self.origen, self.giro = np.asarray(origen, float), np.eye(3) if giro is None else np.asarray(giro, float)
        self.matriz = matriz                         # del objeto al mundo, con su escala: para un `handle`

    def en(self, origen, giro):
        """La misma cosa en otro sitio."""
        r = giro @ self.giro.T
        c = Cosa(self.nombre, (self.v - self.origen) @ r.T + origen, self.t, origen, giro)
        c.matriz = None if self.matriz is None else (r @ self.matriz[0], r @ (self.matriz[1] - self.origen) + origen)
        return c


def alturas(v, t, x, y, arriba=True, tope=None):
    """La superficie más alta (o la más baja) de una malla sobre cada punto (x, y); nan donde no hay. `tope`: no mira
    lo que está más arriba (una repisa encima de la mesa)."""
    out = np.full(len(x), np.nan)
    if not len(t):
        return out
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    lo, hi = np.minimum(np.minimum(a, b), c), np.maximum(np.maximum(a, b), c)
    si = (lo[:, 0] <= x.max()) & (hi[:, 0] >= x.min()) & (lo[:, 1] <= y.max()) & (hi[:, 1] >= y.min())
    det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    si &= np.abs(det) > 1e-14
    a, b, c, det = a[si], b[si], c[si], det[si]
    mejor = np.fmax if arriba else np.fmin
    for i in range(0, len(a), 4000):
        p, q, r, d = a[i:i + 4000], b[i:i + 4000], c[i:i + 4000], det[i:i + 4000]
        dx, dy = x[:, None] - r[:, 0], y[:, None] - r[:, 1]
        u = ((q[:, 1] - r[:, 1]) * dx + (r[:, 0] - q[:, 0]) * dy) / d
        w = ((r[:, 1] - p[:, 1]) * dx + (p[:, 0] - r[:, 0]) * dy) / d
        z = u * p[:, 2] + w * q[:, 2] + (1 - u - w) * r[:, 2]
        z[(u < -1e-9) | (w < -1e-9) | (u + w > 1 + 1e-9)] = np.nan
        if tope is not None:
            z[z > tope] = np.nan
        nada = np.isnan(z).all(axis=1)
        z[nada] = -np.inf if arriba else np.inf
        z = np.nanmax(z, axis=1) if arriba else np.nanmin(z, axis=1)
        z[nada] = np.nan
        out = mejor(out, z)
    return out


def _rejilla(v, n=_REJILLA):
    """Puntos (x, y) repartidos bajo una cosa, sin caer justo en su borde."""
    lo, hi = v.min(0), v.max(0)
    u = (np.arange(n) + 0.5) / n
    x, y = np.meshgrid(lo[0] + (hi[0] - lo[0]) * u, lo[1] + (hi[1] - lo[1]) * u)
    return x.ravel(), y.ravel()


class Mundo:
    """Las cosas de la escena que no son del personaje. `piso`: la altura a la que pisa."""

    def __init__(self, cosas=(), piso=0.0):
        self.cosas, self.piso = {c.nombre: c for c in cosas}, piso
        self.reposo = dict(self.cosas)

    def copia(self):
        return Mundo(self.reposo.values(), self.piso)

    def posar(self, cosa, sobre=None, tope=None):
        """(cuánto hay que bajar la cosa para que se apoye en lo que tenga debajo, el nombre de eso o None si es el piso).
        No basta mirar el centro: una tapa se apoya en el borde del balde, no en su fondo."""
        x, y = _rejilla(cosa.v)
        debajo = alturas(cosa.v, cosa.t, x, y, False)
        baja, quien = float(cosa.v[:, 2].min()) - self.piso, None
        for n, c in self.cosas.items():
            if n == cosa.nombre or (sobre and n != sobre):
                continue
            hueco = debajo - alturas(c.v, c.t, x, y, True, tope)
            if np.isfinite(hueco).any() and np.nanmin(hueco) < baja - 1e-6:
                baja, quien = float(np.nanmin(hueco)), n
        return baja, quien

    def apoyo(self, nombre):
        """El contorno, visto desde arriba, de lo que tiene debajo una cosa apoyada (None si es el piso)."""
        c = self.cosas[nombre]
        baja, quien = self.posar(c, tope=float(c.v[:, 2].max()))
        if quien is None or abs(baja) > 0.05 * float(np.ptp(c.v[:, 2])) + 0.01:
            return None
        return self.contorno(quien, float(c.v[:, 2].min()))

    def contorno(self, nombre, alto):
        """El de una cosa que de verdad estorba a los pies: no el de una tabla del piso."""
        v = self.cosas[nombre].v
        return E.contorno(v, 48) if alto > self.piso + 0.03 else None


# ----------------------------------------------------------------------------------- el personaje

class Cuerpo:
    """Lo que hace falta saber del personaje para agarrar algo. `manos`: {lado: puntos de la mano en reposo}; `frente`:
    cuánto sale el cuerpo hacia adelante de la cadera; `suelas`: {lado: puntos}; `cabeza`: sus puntos."""

    def __init__(self, esq, manos=None, frente=None, suelas=None, cabeza=None):
        self.esq, self.suelas = esq, suelas
        self.L = min(esq.largo_pierna(l) for l in E.LADOS)
        self.eje = esq.h['root']['head'][:2]
        self.lados = [l for l in E.LADOS if 'hand.' + l in esq.h]
        self.brazo = {l: esq.largo('upper_arm.' + l) + esq.largo('forearm.' + l) for l in self.lados}
        pies = np.vstack([np.asarray((suelas or {}).get(l, [esq.h['foot.' + l]['tail']]), float) for l in E.LADOS])
        self.puntera = float(((pies[:, :2] - self.eje) @ E.ADELANTE[:2]).max())
        self.pisada = float(np.abs(pies[:, 0] - self.eje[0]).max())
        h = esq.h['head']
        c = [(h['head'] + h['tail']) / 2] if cabeza is None or not len(cabeza) else np.asarray(cabeza, float)
        self.craneo = (np.min(c, 0) + np.max(c, 0)) / 2  # la cabeza, como una bola: que no choque con lo que va a tomar
        self.radio = 0.45 * esq.largo('head') if cabeza is None or not len(cabeza) else 0.5 * float(np.sort(np.ptp(c, axis=0))[1])
        self.frente = 0.35 * self.L if frente is None else frente
        self.cuelga, self.mano, self.abierto, self._pechos = {}, {}, {}, {}
        for l in self.lados:
            s, h = 1.0 if l == 'L' else -1.0, esq.h['hand.' + l]
            d = esq.dir['hand.' + l]
            # de como está modelada a colgando, con la palma hacia el cuerpo (también si los brazos están en T)
            self.cuelga[l] = E.giro(esq.ejes('upper_arm.' + l)[1], -math.degrees(math.atan2(d[0] * s, -d[2])))
            b = esq.dir['upper_arm.' + l]
            self.abierto[l] = min(35.0, math.degrees(math.atan2(b[0] * s, -b[2])))
            p = (manos or {}).get(l)
            if p is None or len(p) < 4:
                r = 0.4 * esq.largo('hand.' + l)     # sin piezas: una mano del tamaño de su hueso
                p = (h['head'] + h['tail']) / 2 + r * np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)])
            q = (np.asarray(p, float) - h['head']) @ self.cuelga[l].T
            lo, hi = q.min(0), q.max(0)
            c = (lo + hi) / 2
            ancho = hi[0] - lo[0]
            palma = lo[0] + 0.12 * ancho if l == 'L' else hi[0] - 0.12 * ancho
            self.mano[l] = {'ancho': float(ancho), 'largo': float(hi[2] - lo[2]),
                            'abajo': np.array([c[0], c[1], lo[2]]), 'palma': np.array([palma, c[1], c[2]])}

    def hombro(self, l):
        return self.esq.h['upper_arm.' + l]['head']

    def pecho(self, inclina, baja):
        """(giro del pecho, su base, el centro de la cabeza) agachado así."""
        k = round(float(inclina), 4), round(float(baja), 4)
        if k not in self._pechos:
            fk = self.esq.fk(*self.agachado(*k))
            self._pechos[k] = fk['chest'][:2] + (fk['head'][1] + fk['head'][0] @ (self.craneo - self.esq.h['head']['head']),)
        return self._pechos[k]

    def agachado(self, inclina, baja):
        """La pose del cuerpo inclinado y agachado (los dos de 0 a 1), con los pies en su sitio."""
        e, L = self.esq, self.L
        A = (_CADERA + _COLUMNA + _PECHO) * inclina
        giros = {'hips': e.local('hips', {'forward': _CADERA * inclina}), 'spine': e.local('spine', {'forward': _COLUMNA * inclina}),
                 'chest': e.local('chest', {'forward': _PECHO * inclina}), 'head': e.local('head', {'forward': -0.42 * A})}
        for l in self.lados:                         # el brazo libre queda un poco atrás y afuera, para el equilibrio
            giros.update(E._brazo(e, {'armOut': self.abierto[l] + 0.1 * A}, l, 0.35 * A, 12.0))
        # el peso, sobre los pies: la cadera va hacia atrás
        mov = np.array([0.0, (0.2 * inclina + 0.08 * baja) * L, -0.62 * L * baja])
        for l in E.LADOS:
            cad = e.h['hips']['head'] + mov + giros['hips'] @ (e.h['thigh.' + l]['head'] - e.h['hips']['head'])
            llega = E._alcance(e, l, cad, e.h['foot.' + l]['head'])
            if llega is not None:
                mov[2] += min(0.0, llega - cad[2])
        for l in E.LADOS:
            cad = e.h['hips']['head'] + mov + giros['hips'] @ (e.h['thigh.' + l]['head'] - e.h['hips']['head'])
            giros.update(e.pierna(l, giros['hips'], cad, e.h['foot.' + l]['head'], np.eye(3), 32.0 * max(inclina, baja))[0])
        return giros, {'hips': mov}

    def muneca(self, l, g_pecho, hombro, contacto, ag):
        """Dónde va la muñeca para tocar `contacto` con la palma (o con la mano encima): (cabeceo de la mano en grados, muñeca,
        codo, lo que falta). La mano se dobla con el antebrazo hasta donde da la muñeca, sin dejar de tocar en el mismo punto.
        Todo visto por el personaje (mira a -Y), y de a uno o de a muchos: `hombro` y `contacto`, (…, 3); `g_pecho`, (…, 3, 3)."""
        s = 1.0 if l == 'L' else -1.0
        l1, l2 = self.esq.largo('upper_arm.' + l), self.esq.largo('forearm.' + l)
        polo = g_pecho @ np.array([0.5 * s, 0.7, -0.5])  # el codo, atrás, abajo y un poco afuera
        quiere = 0.0 if ag['grip'] == 'top' else 75.0
        toca = self.mano[l]['abajo'] + E.ARRIBA * ag['hondo'] if ag['grip'] == 'top' else self.mano[l]['palma']
        p = np.full(np.broadcast_shapes(hombro.shape, contacto.shape)[:-1], quiere)
        for i in range(7):
            c, n = np.cos(np.radians(p)), np.sin(np.radians(p))
            # `toca`, girado p grados: de colgar hacia abajo a apuntar hacia adelante
            m = contacto - np.stack([np.full_like(p, toca[0]), c * toca[1] + n * toca[2], c * toca[2] - n * toca[1]], -1)
            v = m - hombro
            largo = np.sqrt((v * v).sum(-1))
            d = np.clip(largo, abs(l1 - l2) + 1e-6, (l1 + l2) * (1 - 1e-7))
            u = v / np.maximum(largo, 1e-12)[..., None]
            q = polo - u * (polo * u).sum(-1)[..., None]
            q = q / np.maximum(np.sqrt((q * q).sum(-1)), 1e-12)[..., None]
            x = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
            codo = hombro + u * x[..., None] + q * np.sqrt(np.maximum(l1 * l1 - x * x, 0.0))[..., None]
            if i < 6:
                f = hombro + u * d[..., None] - codo
                va = np.degrees(np.arctan2(-f[..., 1], -f[..., 2]))
                p = p + 0.6 * (np.clip(quiere, va - _MUNECA, va + _MUNECA) - p)
        return p, hombro + u * d[..., None], codo, largo - _LLEGA * (l1 + l2)

    def alcanzar(self, l, g_pecho, hombro, contacto, rumbo, ag):
        """El brazo con la mano puesta en `contacto`: (giros locales, lo que faltó)."""
        p, llega, codo, falta = self.muneca(l, rumbo.T @ g_pecho, rumbo.T @ hombro, rumbo.T @ contacto, ag)
        g = rumbo @ E.giro([-1, 0, 0], float(p)) @ self.cuelga[l]
        return self.esq.estirar(('upper_arm.' + l, 'forearm.' + l, 'hand.' + l), g_pecho, hombro, rumbo @ codo, rumbo @ llega, g), \
            max(0.0, float(falta))


# ----------------------------------------------------------------------------------- por dónde se agarra

def _asa(v, ancho):
    """Cuánto se puede bajar desde lo más alto de una cosa antes de que sea más ancha que `ancho` (una perilla, un asa, o
    la cosa entera si es chica)."""
    z1, alto = float(v[:, 2].max()), float(np.ptp(v[:, 2]))
    punta = v[v[:, 2] > z1 - 0.02 * alto - 1e-9]
    c = (punta.min(0) + punta.max(0))[:2] / 2
    if np.ptp(punta[:, :2], axis=0).max() > ancho:
        return c, 0.0
    fuera = v[np.linalg.norm(v[:, :2] - c, axis=1) > 0.62 * ancho]
    return c, alto if not len(fuera) else z1 - float(fuera[:, 2].max())


def _de_costado(v, t, y, z, s):
    """Dónde toca una mano que viene de afuera (el lado `s` del personaje) a la altura z; None si pasa de largo."""
    # el mismo rayo de `alturas`, con los ejes cambiados: x hacia arriba
    x = alturas(v[:, [1, 2, 0]], t, np.array([y]), np.array([z]), s > 0)[0]
    return None if np.isnan(x) else float(x)


def agarre(cuerpo, cosa, rumbo, libres, pide):
    """Por dónde se agarra: {'hands', 'grip', 'contactos': {lado: punto, respecto del origen de la cosa y del rumbo}, 'hondo'}."""
    v = (cosa.v - cosa.origen) @ rumbo               # visto por el personaje: -Y es adelante
    lo, hi = v.min(0), v.max(0)
    ancho = min(m['ancho'] for m in cuerpo.mano.values())
    largo = min(m['largo'] for m in cuerpo.mano.values())
    centro, asa = _asa(v, ancho)
    mano, tipo = pide.get('hand'), pide.get('grip')
    w, h = float(hi[0] - lo[0]), float(hi[2] - lo[2])
    if tipo is None and pide.get('handle') is not None:
        tipo = 'top'
    if tipo is None:
        tipo = 'side' if mano == 'both' or (w <= 2 * ancho and h >= 0.8 * ancho and asa < 0.5 * largo or asa >= h and h >= 1.3 * ancho) \
            or (asa < 0.25 * largo and h >= 0.5 * ancho) else 'top'
    if mano is None:
        una = tipo == 'top' or w <= 2 * ancho or pide.get('handle') is not None
        mano = ('R' if 'R' in libres else 'L') if una else 'both'
    lados = E.LADOS if mano == 'both' else (mano,)
    out = {'hands': list(lados), 'grip': tipo, 'hondo': 0.0, 'contactos': {}}
    if pide.get('handle') is not None:
        m = cosa.matriz or (cosa.giro, cosa.origen)
        p = rumbo.T @ (m[0] @ np.asarray(pide['handle'], float) + m[1] - cosa.origen)
        out['hondo'] = 0.35 * largo if tipo == 'top' else 0.0
        out['contactos'][mano] = p + E.ARRIBA * (0.2 * largo if tipo == 'top' else 0.0)
        return out
    if tipo == 'top':
        z = alturas(v, cosa.t, np.array([centro[0]]), np.array([centro[1]]))[0]
        z = float(hi[2]) if np.isnan(z) else max(float(z), float(hi[2]) - 0.3 * h)
        out['hondo'] = min(0.55 * largo, 0.97 * asa)
        for l in lados:
            out['contactos'][l] = np.array([centro[0], centro[1], z])
        return out
    y = float(lo[1] + hi[1]) / 2
    # a media altura, pero la mano entera por encima de donde se apoya
    z = float(lo[2]) + max(0.5 * h, min(0.7 * ancho, 0.8 * h))
    for l in lados:
        s = 1.0 if l == 'L' else -1.0
        x = _de_costado(v, cosa.t, y, z, s)
        out['contactos'][l] = np.array([(hi[0] if s > 0 else lo[0]) if x is None else x, y, z])
    return out


# ----------------------------------------------------------------------------------- dónde se para

def _atras(puntos, x0, x1):
    """Lo más cerca del personaje (hacia +Y) que llega un contorno convexo en la franja por donde van los pies."""
    p = np.asarray(puntos, float)
    q = np.roll(p, -1, axis=0)
    u = np.linspace(0, 1, 40)[:, None, None]
    b = (p + (q - p) * u).reshape(-1, 2)
    b = b[(b[:, 0] >= x0) & (b[:, 0] <= x1)]
    return float(b[:, 1].max()) if len(b) else None


def _centro(ag):
    return sum(ag['contactos'].values()) / len(ag['contactos'])


def de_lado(cuerpo, ag):
    """Cuánto a un lado del personaje queda lo que agarra: frente al hombro de esa mano, o al medio con las dos."""
    if len(ag['hands']) > 1:
        return 0.0
    return 0.95 * float(cuerpo.hombro(ag['hands'][0])[0] - cuerpo.eje[0])


def pararse(cuerpo, ag, v, alto, apoyo):
    """Dónde pararse y cuánto agacharse para que las manos lleguen: ((inclina, baja, d), cuánto se le mete en la cabeza), con el
    punto de agarre `d` metros adelante; o (None, lo que falta). `v`: los puntos de la cosa respecto de su origen, vistos por el personaje; `alto`: a qué
    altura queda ese origen; `apoyo`: el contorno, también visto así, de lo que tiene debajo."""
    c, x = _centro(ag), de_lado(cuerpo, ag)
    franja = (c[0] - x - cuerpo.pisada, c[0] - x + cuerpo.pisada)
    cerca, L = [], cuerpo.L
    if v[:, 2].min() + alto < 0.6 * L:
        cerca.append((_atras(E.contorno(v), *franja), cuerpo.puntera))
    elif v[:, 2].max() + alto > 0.8 * L:
        cerca.append((_atras(E.contorno(v), *franja), cuerpo.frente))
    if apoyo is not None:
        cerca.append((_atras(apoyo, *franja), cuerpo.puntera))
    minimo = max([b - c[1] + p + 0.06 * L for b, p in cerca if b is not None] + [0.25 * L])
    largo = max(cuerpo.brazo[l] for l in ag['hands'])
    # todas las posturas por todas las distancias, de una vez; de las que llegan, la que menos se agacha y más cerca
    pq = sorted(((p, q) for p in np.linspace(0, 1, 21) for q in np.linspace(0, 1, 11)), key=lambda a: a[0] ** 2 + 1.3 * a[1] ** 2)
    ds = minimo + np.linspace(0, 1.0, 15) * largo
    g, pecho, cabeza = (np.array(a) for a in zip(*(cuerpo.pecho(p, q) for p, q in pq)))
    falta = np.zeros((len(pq), len(ds)))
    for l in ag['hands']:
        k = ag['contactos'][l] - c
        punto = np.stack([np.full_like(ds, cuerpo.eje[0] + x + k[0]), cuerpo.eje[1] - ds + k[1], np.full_like(ds, alto + c[2] + k[2])], -1)
        hombro = (pecho + g @ (cuerpo.hombro(l) - cuerpo.esq.h['chest']['head']))[:, None]
        # con la mano pegada al hombro, el codo no tiene dónde ir
        pegada = 0.55 * cuerpo.brazo[l] - np.sqrt(((punto - hombro) ** 2).sum(-1))
        falta = np.maximum(falta, np.maximum(cuerpo.muneca(l, g[:, None], hombro, punto, ag)[3], pegada))
    if (falta > 0).all():
        return None, float(falta.min())
    # que la cabeza no se meta en la cosa: si no hay cómo, lo menos posible
    lo, hi = v.min(0) - c, v.max(0) - c
    en = cabeza[:, None] - np.stack([np.full_like(ds, cuerpo.eje[0] + x), cuerpo.eje[1] - ds, np.full_like(ds, alto + c[2])], -1)
    choca = np.maximum(0.0, cuerpo.radio - np.sqrt(((en - np.clip(en, lo, hi)) ** 2).sum(-1)))
    choca[falta > 0] = np.inf
    sirven = np.argwhere(choca <= choca.min() + 0.01 * L)
    i, j = sirven[0]
    return (float(pq[i][0]), float(pq[i][1]), float(ds[j])), float(choca[i, j])


# ----------------------------------------------------------------------------------- la toma

class Manos:
    """Lo que las manos hacen en una toma. `secuencia` le pide el cuerpo de cada paso take y put, y al final los brazos."""

    def __init__(self, cuerpo, mundo, fps):
        self.c, self.mundo, self.fps = cuerpo, mundo.copia(), fps
        self.llevando, self.hechos = {}, []          # {cosa: agarre}, y todos en orden

    def libres(self):
        return [l for l in self.c.lados if all(l not in a['hands'] for a in self.llevando.values())]

    def rumbo_a(self, desde, punto, x, venia):
        """Hacia dónde mirar desde `desde` para que el punto quede `x` a un lado."""
        d = np.asarray(punto[:2], float) - desde
        largo = float(np.linalg.norm(d))
        if largo < 1e-3:
            return venia
        # el lado +X del personaje queda a su izquierda: para dejar ahí la cosa, gira hacia el otro
        return E._direccion(d) - math.degrees(math.asin(max(-1.0, min(1.0, x / max(largo, abs(x) + 1e-9)))))

    def planear(self, p, desde, venia):
        """Dónde se para y cuánto se agacha para el paso `p` (take o put), si viene desde el punto `desde` mirando a `venia`."""
        n = p.get('take') or p['put']
        que = '%s «%s»' % ('take' if 'take' in p else 'put', n)
        d, peor, mejor = p.get('direction'), None, None
        # de frente, como viene; si así no llega o se golpea la cabeza, más cerca del borde o rodeándola un poco
        angulos = (0,) if d or ('put' in p and p.get('at') is None) else (0, 15, -15, 30, -30, 45, -45, 60, -60, 90, -90)
        orillas = (0, 0.5, 0.9) if 'put' in p and isinstance(p.get('at'), str) else (0,)
        for corre, orilla in ((a, o) for a in angulos for o in orillas):
            plan = (self._tomar if 'take' in p else self._dejar)(p, que, np.asarray(desde, float), venia, E._direccion(d) if d else None, corre, orilla)
            r = E.giro(E.ARRIBA, plan['mira'])
            cosa, ag, sitio = self.mundo.cosas[n], plan['agarre'], plan['sitio']
            v = (cosa.v - cosa.origen) @ (plan['giro'] @ cosa.giro.T).T @ r
            alto = float(sitio[2]) if sitio is not None else self.mundo.piso - float(v[:, 2].min())
            apoyo = None if plan['apoyo'] is None else (plan['apoyo'] - sitio[:2]) @ r[:2, :2]
            pose, falta = pararse(self.c, ag, v, alto, apoyo)
            if pose and (mejor is None or falta < mejor[0] - 0.01 * self.c.L):
                k = _centro(ag)
                en = r @ np.array([de_lado(self.c, ag) - k[0], -pose[2] - k[1], 0.0])     # el origen de la cosa, desde los pies
                if sitio is None:
                    sitio = np.append(np.asarray(desde, float) + en[:2], alto)
                mejor = falta, dict(plan, paso=p, que=que, cosa=n, tomar='take' in p, inclina=pose[0], baja=pose[1], sitio=sitio,
                                    pie=sitio[:2] - en[:2])
                if falta < 0.01 * self.c.L:
                    break
            if not pose and (peor is None or falta < peor[0]):
                peor = falta, alto + _centro(ag)[2]
        if mejor:
            return mejor[1]
        raise SpecInvalido('%s: ni agachándose llega: le faltan %.2f m, con brazos de %.2f m y el punto de agarre a %.2f m del piso. Pon la '
                           'cosa más cerca del borde o a otra altura, o elige otro agarre (hand, grip, handle)'
                           % (que, max(peor[0], 0.01), max(self.c.brazo.values()), peor[1]))

    def _tomar(self, p, que, desde, venia, mira, corre, orilla):
        cosa = self.mundo.cosas[p['take']]
        h = venia if mira is None else mira
        for _ in range(3):                           # el agarre depende de por dónde se llega, y al revés
            r = E.giro(E.ARRIBA, h)
            ag = agarre(self.c, cosa, r, self.libres(), p)
            if mira is None:
                h = self.rumbo_a(desde, cosa.origen + r @ _centro(ag), de_lado(self.c, ag), venia) + corre
        r = E.giro(E.ARRIBA, h)
        ag = agarre(self.c, cosa, r, self.libres(), p)
        if any(l not in self.libres() for l in ag['hands']):
            raise SpecInvalido('%s: necesita %s y ya lleva otra cosa: déjala antes con put, o usa hand'
                               % (que, 'las dos manos' if len(ag['hands']) > 1 else 'esa mano'))
        ag.update(cosa=cosa.nombre, giro=r.T @ cosa.giro, matriz=cosa.matriz, carry=p.get('carry'))
        return {'agarre': ag, 'mira': h, 'sitio': cosa.origen, 'giro': cosa.giro, 'apoyo': self.mundo.apoyo(cosa.nombre)}

    def _dejar(self, p, que, desde, venia, mira, corre, orilla):
        cosa, ag, donde = self.mundo.cosas[p['put']], self.llevando[p['put']], p.get('at')
        if donde is None:                            # aquí mismo, en el piso
            h = venia if mira is None else mira
            return {'agarre': ag, 'mira': h, 'sitio': None, 'giro': E.giro(E.ARRIBA, h) @ ag['giro'], 'apoyo': None}
        sobre = donde if isinstance(donde, str) else None
        if sobre:
            v = self.mundo.cosas[sobre].v
            donde = (v.min(0) + v.max(0))[:2] / 2
        centro = np.asarray(donde, float)
        h = self.rumbo_a(desde, centro, de_lado(self.c, ag), venia) + corre if mira is None else mira
        giro = E.giro(E.ARRIBA, h) @ ag['giro']
        if len(centro) == 3:
            puesto = cosa.en(centro, giro)
            quien = self.mundo.posar(puesto, tope=float(puesto.v[:, 2].max()))[1]
        else:
            alto = self.mundo.piso + 100.0 * self.c.L
            if sobre:                                # queda centrada, aunque su origen no esté en su centro
                v = cosa.en(np.zeros(3), giro).v
                if orilla:                           # hacia quien la deja, sin que asome del borde
                    ac = E.giro(E.ARRIBA, h)[:2, :2] @ np.array([0.0, 1.0])
                    borde = E.contorno(self.mundo.cosas[sobre].v, 48) - centro
                    centro = centro + ac * orilla * max(0.0, float((borde @ ac).max() - (E.contorno(v, 48) @ ac).max()
                                                                   + (v.min(0) + v.max(0))[:2] / 2 @ ac))
                centro = centro - (v.min(0) + v.max(0))[:2] / 2
            puesto = cosa.en(np.append(centro, alto), giro)
            baja, quien = self.mundo.posar(puesto, sobre, None if sobre else self.mundo.piso + 3.2 * self.c.L)
            if sobre and quien is None:
                raise SpecInvalido('%s: no hay dónde apoyarla sobre «%s»' % (que, sobre))
            centro = np.append(centro, alto - baja)
        apoyo = self.mundo.contorno(quien, float(cosa.en(centro, giro).v[:, 2].min())) if quien else None
        return {'agarre': ag, 'mira': h, 'sitio': centro, 'giro': giro, 'apoyo': apoyo}

    def cerca_de(self, que, desde):
        """Dónde pararse para quedar frente a una cosa (o a un punto) sin pisarla, viniendo de `desde`."""
        if not isinstance(que, str):
            return np.asarray(que[:2], float)
        v = self.mundo.cosas[que].v
        centro = (v.min(0) + v.max(0))[:2] / 2
        atras = E.unidad(np.append(desde - centro, 0.0))[:2]
        borde = float(((E.contorno(v) - centro) @ atras).max())
        return centro + atras * (max(borde, 0.0) + self.c.puntera + 0.25 * self.c.L)

    def cuerpo(self, plan):
        """Los fotogramas del cuerpo que se agacha, llega y se endereza: [(n, giros, mueve)], y en cuáles agarra o suelta."""
        esfuerzo = max(plan['inclina'], plan['baja'])
        baja, quieto = round((0.42 + 0.38 * esfuerzo) * self.fps), max(2, round(0.12 * self.fps))
        sube = round((0.45 + 0.4 * esfuerzo) * self.fps)
        fases = [float(E.suave(i / baja)) for i in range(baja)] + [1.0] * quieto + [float(E.suave(1 - i / sube)) for i in range(sube + 1)]
        plan['fases'] = baja, baja + quieto - 1, len(fases) - 1
        return [(i + 1,) + self.c.agachado(plan['inclina'] * f, plan['baja'] * f) for i, f in enumerate(fases)]

    def anotar(self, plan, desde):
        """El paso ya está en la toma, desde el fotograma `desde`."""
        toca, deja, fin = (desde + x for x in plan['fases'])
        n, ag = plan['cosa'], plan['agarre']
        if plan['tomar']:
            ag.update(desde=desde, toma=toca, alza=deja, arriba=fin, de=(plan['sitio'], plan['giro']), a=None)
            self.llevando[n] = ag
            self.hechos.append(ag)
        else:
            ag.update(baja=desde, llega=toca, suelta=deja, fin=fin, a=(plan['sitio'], plan['giro']))
            self.llevando.pop(n)
            self.mundo.cosas[n] = self.mundo.cosas[n].en(plan['sitio'], plan['giro'])
        r = {'takeFrame' if plan['tomar'] else 'putFrame': toca, 'hands': ag['hands'], 'grip': ag['grip']}
        if not plan['tomar']:
            r['at'] = [round(float(x), 4) for x in plan['sitio']]
        return r

    # ------------------------------------------------------------------------------- los brazos

    def _ancla(self, ag):
        """Dónde lleva el centro del agarre, en el personaje en reposo: adelante, sin que la cosa toque el cuerpo, y a la
        altura del codo o lo que haya que subir para que el brazo llegue."""
        c, cosa = self.c, self.mundo.reposo[ag['cosa']]
        if ag.get('carry') is not None:
            return np.asarray(ag['carry'], float)
        v = (cosa.v - cosa.origen) @ (ag['giro'] @ cosa.giro.T).T
        k = _centro(ag)
        x = (1.25 if len(ag['hands']) == 1 else 0.0) * float(c.hombro(ag['hands'][0])[0] - c.eje[0])
        atras = float(v[:, 1].max() - k[1])
        largo = min(c.brazo[l] for l in ag['hands'])
        y = c.eje[1] - max(0.5 * largo, c.frente + atras + 0.05 * c.L)
        codo = np.mean([c.esq.h['forearm.' + l]['head'][2] for l in ag['hands']])
        hombro = np.mean([c.hombro(l)[2] for l in ag['hands']])
        if ag['grip'] == 'top':                      # la mano va encima: el agarre, un poco más abajo
            codo, hombro = codo - 0.5 * c.mano[ag['hands'][0]]['largo'], hombro - 0.5 * c.mano[ag['hands'][0]]['largo']
        pecho = c.esq.h['chest']['head']
        for u in np.linspace(0, 1, 9):
            p = np.array([c.eje[0] + x, y, codo + (hombro - codo) * u])
            if all(c.muneca(l, np.eye(3), c.hombro(l), p + ag['contactos'][l] - k, ag)[3] <= 0 for l in ag['hands']):
                return p
        # no llega con el brazo así de lejos: lo más adelante que se pueda, a media altura
        return np.array([c.eje[0] + x, y, (codo + hombro) / 2])

    def _llevada(self, ag, f, fk, rumbo):
        """(origen, giro) de la cosa en el fotograma f, entre que la toma y que la suelta."""
        giro = rumbo @ ag['giro']
        if f <= ag['alza']:
            return ag['de']
        if ag['a'] and f >= ag['llega']:
            return ag['a']
        g, pecho = fk['chest'][:2]
        # va delante de los hombros. Al agacharse, solo en parte con el pecho: si no, se le mete entre las piernas
        eje = np.mean([self.c.hombro(l) for l in ag['hands']], axis=0)
        p = pecho + g @ (eje - self.c.esq.h['chest']['head']) + E.mezcla(rumbo, g, 0.4) @ (ag['ancla'] - eje) - rumbo @ _centro(ag)
        # sube antes de venir hacia el cuerpo, y al dejarla baja al final: no arrastra nada por el borde
        def entre(sitio, u):
            xy, z = float(E.suave((u - 0.4) / 0.6)), float(E.suave(u / 0.75))
            return sitio + (p - sitio) * [xy, xy, z]
        if f < ag['arriba']:
            p = entre(ag['de'][0], (f - ag['alza']) / (ag['arriba'] - ag['alza']))
        if ag['a'] and f > ag['baja']:
            u = (ag['llega'] - f) / (ag['llega'] - ag['baja'])
            p = entre(ag['a'][0], u)
        for _ in range(6):                           # y nunca más lejos de lo que dan los brazos
            corre = np.zeros(3)
            for l in ag['hands']:
                hombro = pecho + g @ (self.c.hombro(l) - self.c.esq.h['chest']['head'])
                punto = p + rumbo @ ag['contactos'][l]
                falta = float(self.c.muneca(l, rumbo.T @ g, rumbo.T @ hombro, rumbo.T @ punto, ag)[3])
                if falta > 1e-5:
                    corre += E.unidad(hombro - punto) * falta
            if not corre.any():
                break
            p = p + corre / len(ag['hands']) * 1.05
        return p, giro

    def brazos(self, fotos):
        """Pone los brazos ocupados en [(giros, mueve)], y en `mueve` y `giros` el hueso de cada cosa."""
        esq, n = self.c.esq, len(fotos)
        for ag in self.hechos:
            ag['ancla'] = self._ancla(ag)
        falta = 0.0
        for i, (giros, mueve) in enumerate(fotos):
            f, fk = i + 1, esq.fk(giros, mueve)
            rumbo = E.giro(E.ARRIBA, E._mira(giros.get('root', np.eye(3))))
            g, pecho = fk['chest'][:2]
            for nombre in {a['cosa'] for a in self.hechos}:
                en = self.mundo.reposo[nombre].origen, self.mundo.reposo[nombre].giro
                for ag in (a for a in self.hechos if a['cosa'] == nombre and f >= a['toma']):
                    en = self._llevada(ag, f, fk, rumbo) if not ag['a'] or f <= ag['suelta'] else ag['a']
                ag = next((a for a in self.hechos if a['cosa'] == nombre and a['desde'] < f and f < a.get('fin', n + 1)), None)
                if ag:
                    p, giro = en
                    agarrada = f >= ag['toma'] and (not ag['a'] or f <= ag['suelta'])
                    u = 1.0
                    if f < ag['toma']:
                        p, giro = ag['de']
                        u = (f - ag['desde']) / (ag['toma'] - ag['desde'])
                    elif not agarrada:
                        p, giro = ag['a']
                        u = (ag['fin'] - f) / (ag['fin'] - ag['suelta'])
                    peso, lejos = float(E.suave(u / 0.7)), 1 - float(E.suave((u - 0.35) / 0.65))
                    for l in ag['hands']:
                        s = 1.0 if l == 'L' else -1.0
                        afuera = np.array([s, 0.3, 0.3]) if ag['grip'] == 'side' else np.array([0, 0.25, 1.0])
                        punto = p + giro @ ag['giro'].T @ ag['contactos'][l] + rumbo @ afuera * lejos * 0.9 * self.c.mano[l]['largo']
                        hombro = pecho + g @ (self.c.hombro(l) - esq.h['chest']['head'])
                        r, x = self.c.alcanzar(l, g, hombro, punto, rumbo, ag)
                        if agarrada:
                            falta = max(falta, x)
                        for k, v in r.items():
                            giros[k] = v if peso >= 1 else E.mezcla(giros.get(k, np.eye(3)), v, peso)
                r0 = self.mundo.reposo[nombre]
                giros[HUESO + nombre], mueve[HUESO + nombre] = en[1] @ r0.giro.T, en[0] - r0.origen
        return falta


def huesos(mundo, nombres):
    """Un hueso por cosa, suelto (no cuelga de ninguno), en su origen y con sus ejes."""
    out = []
    for n in nombres:
        c = mundo.reposo[n]
        largo = max(0.25 * float(np.ptp(c.v, axis=0).max()), 0.02)
        out.append({'name': HUESO + n, 'parent': None, 'head': c.origen, 'tail': c.origen + c.giro[:, 1] * largo, 'arriba': c.giro[:, 2]})
    return out


def cosas_de(clips):
    """Los nombres de lo que toman las tomas de un spec, sin repetir."""
    out = []
    for c in clips or []:
        for p in c.get('sequence') or []:
            if isinstance(p, dict) and p.get('take') and p['take'] not in out:
                out.append(p['take'])
    return out

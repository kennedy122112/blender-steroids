"""Los planos de una película: dónde va la cámara para ver algo de cerca, entero o con lo que lo rodea, cómo lo sigue, y qué
corte se vería mal. `montaje.py` mide la escena y pone las cámaras. Solo NumPy; se prueba con tests/test_planos.py.

La cámara nunca se tuerce para componer: apunta en la dirección pedida y se corre de lado, así lo que está derecho se ve
derecho. Con eso la distancia justa sale de una cuenta, sin probar."""
import math

import numpy as np

try:
    from .validar import _Revision, parecida
except ImportError:              # fuera del add-on (los tests) se carga suelto
    from validar import _Revision, parecida

SENSOR = 36.0                    # mm, el lado largo: el de una cámara de Blender
SPEC = frozenset(('shots', 'handheld'))
PLANO = frozenset('from camera of size angle height move push lens fstop handheld lead'.split())
# de cada tamaño: el aire que queda arriba, abajo y a los lados (parte de la imagen), y la lente en mm
TAMANOS = {'wide': (0.26, 0.2, 0.08, 35.0), 'full': (0.1, 0.08, 0.08, 45.0), 'medium': (0.1, 0.0, 0.1, 60.0),
           'close': (0.09, 0.04, 0.12, 85.0), 'detail': (0.2, 0.2, 0.2, 85.0)}
# desde dónde se ve, en grados alrededor del personaje (0 = de frente). Los que no son 0 ni 180 valen para los dos lados.
# scene: desde donde mira la cámara de la escena, que es para donde se armó el decorado
ANGULOS = {'scene': None, 'front': 0.0, 'three-quarter': 40.0, 'side': 85.0, 'over': 150.0, 'back': 180.0}
ALTURAS = {'low': -9.0, 'eye': 4.0, 'high': 24.0, 'top': 65.0}
MUEVE = ('still', 'follow', 'pan')
CORTO = 0.8                      # segundos: menos que eso no se llega a leer


# ----------------------------------------------------------------------------------- cuentas

def direccion(azimut, elevacion):
    """De lo que se mira hacia la cámara. Azimut 0 es -Y (de frente a un personaje sin girar) y crece hacia su izquierda."""
    a, e = math.radians(azimut), math.radians(elevacion)
    return np.array([math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)])


def ejes(d):
    """Los ejes de una cámara que mira en contra de `d`: derecha, arriba y hacia atrás, en columnas."""
    z = np.asarray(d, float) / np.linalg.norm(d)
    x = np.cross([0.0, 0.0, 1.0], z)
    x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-6 else np.array([1.0, 0.0, 0.0])
    return np.column_stack([x, np.cross(z, x), z])


def abertura(lente, aspecto):
    """La mitad de lo que se ve a un metro: (a lo ancho, a lo alto). `aspecto`: ancho entre alto."""
    m = SENSOR / 2 / lente
    return (m, m / aspecto) if aspecto >= 1 else (m * aspecto, m)


def encuadrar(puntos, d, lente, aspecto, aire):
    """Dónde poner la cámara, mirando en contra de `d`, para que los puntos entren justos dejando `aire` (arriba, abajo,
    izquierda, derecha; parte de la imagen). Del lado que sobra lugar, quedan al medio."""
    m = ejes(d)
    q = np.asarray(puntos, float) @ m
    tx, ty = abertura(lente, aspecto)
    arriba, abajo, izq, der = aire

    def lado(u, mas, menos):
        """La profundidad mínima, y con cualquier otra, el centro."""
        a, b = float((u + mas * q[:, 2]).max()), float((u - menos * q[:, 2]).min())
        return (a - b) / max(mas + menos, 1e-9), lambda z: ((a - mas * z) + (b + menos * z)) / 2
    zx, cx = lado(q[:, 0], tx * (1 - 2 * der), tx * (1 - 2 * izq))
    zy, cy = lado(q[:, 1], ty * (1 - 2 * arriba), ty * (1 - 2 * abajo))
    z = max(zx, zy, float(q[:, 2].max()) + 0.02)
    return m @ np.array([cx(z), cy(z), z])


def proyectar(puntos, camara, m, lente, aspecto):
    """Dónde cae cada punto en la imagen (de -1 a 1 en los dos ejes) y a qué profundidad. `m`: los ejes de la cámara."""
    q = (np.asarray(puntos, float) - camara) @ m
    tx, ty = abertura(lente, aspecto)
    hondo = -q[:, 2]
    seguro = np.where(hondo > 1e-6, hondo, 1e-6)
    return np.column_stack([q[:, 0] / seguro / tx, q[:, 1] / seguro / ty]), hondo


def suavizar(p, fps, segundos=0.35):
    """El recorrido de algo sin sus sacudidas: la cámara que lo sigue no rebota con cada paso. En las puntas sigue derecho,
    para que no arranque ni se frene por el corte."""
    p = np.asarray(p, float)
    s = segundos * fps
    n = int(3 * s)
    if len(p) < 3 or n < 1:
        return p.copy()
    k = np.exp(-0.5 * (np.arange(-n, n + 1) / s) ** 2)
    k /= k.sum()
    # fuera del tramo, reflejado por el punto de la orilla: conserva la velocidad
    i = np.arange(1, n + 1)
    antes = 2 * p[0] - p[np.minimum(i, len(p) - 1)][::-1]
    luego = 2 * p[-1] - p[np.maximum(len(p) - 1 - i, 0)]
    largo = np.vstack([antes, p, luego])
    return np.column_stack([np.convolve(largo[:, c], k, 'valid') for c in range(p.shape[1])])


def entre(f, fs, v):
    """Los valores `v`, medidos en los fotogramas `fs`, en cada fotograma de `f`."""
    v = np.asarray(v, float)
    return np.column_stack([np.interp(f, fs, v[:, c]) for c in range(v.shape[1])])


def diafragma(cerca, lejos, lente):
    """El f/ con el que se ve nítido de `cerca` a `lejos` (metros): lo demás se desenfoca lo que se desenfocaría de verdad."""
    s, f = 2 * cerca * lejos / (cerca + lejos), lente / 1000.0
    n = (lejos - cerca) * f * f / (2 * 3e-5 * s * s)
    return s, min(max(n, 1.8), 22.0)


# ----------------------------------------------------------------------------------- un plano

def aire(tamano, hacia=0.0, lead=0.07, entero=True):
    """El aire de un plano. `hacia`: a qué lado de la imagen mira o va lo que se ve (-1 a 1): de ese lado queda más. `entero`: lo
    que se ve no se corta (un objeto); de un personaje, el plano medio y el cercano terminan en el borde de abajo."""
    arriba, abajo, lado, _ = TAMANOS[tamano]
    if entero:
        abajo = max(abajo, 0.7 * arriba)
        if tamano == 'medium':
            arriba, abajo, lado = 0.2, 0.18, 0.16
    corre = lead * hacia
    return arriba, abajo, max(0.02, lado - corre), max(0.02, lado + corre)


def camino(regiones, fs, f0, f1, d, lente, aspecto, margen, fps, mueve='still', empuja=0.0):
    """La cámara en cada fotograma de f0 a f1: (lugares, ejes en cada uno). `regiones`: los puntos de lo que se ve, medidos en los
    fotogramas `fs`. still: quieta, y todo lo que pasa entra; follow: va con ello; pan: lo mira desde el mismo sitio."""
    f = np.arange(f0, f1 + 1)
    centros = np.array([(p.min(0) + p.max(0)) / 2 for p in regiones])
    m = ejes(d)
    if mueve == 'still':
        en = np.tile(encuadrar(np.vstack(regiones), d, lente, aspecto, margen), (len(f), 1))
        mira = np.tile(m, (len(f), 1, 1))
        centro = np.tile((np.vstack(regiones).min(0) + np.vstack(regiones).max(0)) / 2, (len(f), 1))
    else:
        centro = suavizar(entre(f, fs, centros), fps)
        relativa = encuadrar(np.vstack([p - centro[int(x) - f0] for p, x in zip(regiones, fs)]), d, lente, aspecto, margen)
        if mueve == 'follow':
            en, mira = centro + relativa, np.tile(m, (len(f), 1, 1))
        else:
            # desde donde lo seguiría a mitad del plano, y si al alejarse o acercarse no entra, más atrás
            medio = centro[len(f) // 2]
            hacia = relativa - m[:, 2] * float(relativa @ m[:, 2])       # adónde apunta, visto desde el centro
            for k in np.linspace(1.0, 2.0, 11):
                lugar = medio + relativa + m[:, 2] * float(relativa @ m[:, 2]) * (k - 1)
                mira = np.array([ejes(lugar - c - hacia) for c in centro])
                en = np.tile(lugar, (len(f), 1))
                if all(np.abs(proyectar(p, lugar, mira[int(x) - f0], lente, aspecto)[0]).max() <= 1.0 for p, x in zip(regiones, fs)):
                    break
    if empuja:
        # hacia adelante termina en el encuadre pedido; hacia atrás, empieza en él
        u = np.linspace(0, 1, len(f)) if len(f) > 1 else np.ones(1)
        u = u * u * (3 - 2 * u)
        lejos = ((en - centro) * mira[:, :, 2]).sum(1)
        k = empuja * (1 - u) if empuja > 0 else -empuja * u
        en = en + mira[:, :, 2] * (lejos * k)[:, None]
    return en, mira


def dentro(regiones, fs, f0, en, mira, lente, aspecto):
    """La parte de lo que se quiere ver que cae dentro de la imagen, en el peor fotograma, y cuál es."""
    peor = (1.0, int(fs[0]))
    for p, x in zip(regiones, fs):
        i = int(x) - f0
        uv, hondo = proyectar(p, en[i], mira[i], lente, aspecto)
        n = float(((np.abs(uv) <= 1.001).all(1) & (hondo > 0)).mean())
        if n < peor[0] - 1e-9:
            peor = n, int(x)
    return peor


# ----------------------------------------------------------------------------------- de un plano al otro

def lado(camara, centro, hacia):
    """De qué lado de la línea por la que mira (o va) el personaje está la cámara: de -1 a 1, y 0 justo encima de ella."""
    v = (np.asarray(camara, float) - centro)[:2]
    h = np.asarray(hacia, float)[:2]
    n = np.linalg.norm(v) * np.linalg.norm(h)
    return float(h[0] * v[1] - h[1] * v[0]) / n if n > 1e-9 else 0.0


def corte(a, b, va, vb):
    """Lo que se vería mal al cortar del plano `a` al `b`, los dos de lo mismo: None si nada. Cada uno: (cámara, centro, parte
    de la imagen que ocupa); `va` y `vb`: de qué lado de la línea está cada cámara en el corte."""
    if va * vb < 0 and min(abs(va), abs(vb)) > 0.2:
        return 'cruza la línea: el personaje pasa a mirar para el otro lado. Deja las dos cámaras del mismo lado, o pon en medio un ' \
               'plano de frente'
    u, v = a[0] - a[1], b[0] - b[1]
    c = float(u @ v) / max(np.linalg.norm(u) * np.linalg.norm(v), 1e-9)
    grados = math.degrees(math.acos(max(-1.0, min(1.0, c))))
    if grados < 25 and 0.7 < b[2] / max(a[2], 1e-9) < 1.45:
        return 'casi el mismo encuadre (%d° de diferencia): el corte se ve como un salto. Cambia el tamaño (size) o gira 30° o más' % round(grados)
    return None


# ----------------------------------------------------------------------------------- validar

def _numero(r, e, k, donde, lo, hi):
    v = e.get(k)
    if v is None:
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        r.error(donde, '%s va de %g a %g, no %r' % (k, lo, hi, v))


def _nombre_o_grados(r, v, k, nombres, donde):
    if v is None or isinstance(v, (int, float)) and not isinstance(v, bool) and -360 <= v <= 360:
        return
    if v not in list(nombres):
        r.error(donde, '%s es %s o grados, no %r%s' % (k, ', '.join('"%s"' % n for n in nombres), v, parecida(v, nombres)))


def sujetos(p):
    v = p.get('of')
    return v if isinstance(v, list) else [v]


def revisar(spec, objetos, camaras, inicio, fin, fps):
    """(errores, avisos) del spec de `shots`."""
    r = _Revision(set(objetos), None, 24, 1.0)
    if not r.dic(spec, 'spec', SPEC, ('shots',)):
        return r.errores, r.avisos
    antes = None
    for i, p in enumerate(r.lista(spec, 'shots')):
        en = 'shots[%d]' % i
        if not r.dic(p, en, PLANO, ('from',)):
            continue
        f = p['from']
        if isinstance(f, bool) or not isinstance(f, int):
            r.error(en, 'from es el fotograma en que empieza, un número entero, no %r' % (f,))
        else:
            if i == 0 and f != inicio:
                r.error(en, 'el primer plano empieza donde empieza la animación: from %d' % inicio)
            if f > fin:
                r.error(en, 'from %d: la animación termina en %d' % (f, fin))
            if antes is not None and f <= antes:
                r.error(en, 'from %d: los planos van en orden, y el anterior empieza en %d' % (f, antes))
            elif antes is not None and f - antes < CORTO * fps:
                r.avisos.append('shots[%d]: dura %.1f s: no se llega a ver. Dale un segundo o más' % (i - 1, (f - antes) / fps))
            antes = f
        if (p.get('camera') is None) == (p.get('of') is None):
            r.error(en, 'lleva of (qué se ve) o camera (una cámara que ya está en la escena), uno de los dos')
        elif p.get('camera') is not None:
            if p['camera'] not in camaras:
                r.error(en, 'no hay una cámara «%s»%s' % (p['camera'], parecida(p['camera'], camaras)))
            for k in sorted(set(p) & (PLANO - {'from', 'camera'})):
                r.error(en, '%s es para los planos con of: la cámara «%s» va como está' % (k, p['camera']))
            continue
        else:
            if not sujetos(p) or not all(isinstance(n, str) for n in sujetos(p)):
                r.error(en, 'of es el nombre de lo que se ve, o una lista de nombres')
            for n in sujetos(p):
                if isinstance(n, str):
                    r.existe(n, en, 'of')
        if p.get('size') is not None and p['size'] not in list(TAMANOS):
            r.error(en, 'size es %s, no %r%s' % (', '.join('"%s"' % n for n in TAMANOS), p['size'], parecida(p['size'], TAMANOS)))
        if p.get('move') is not None and p['move'] not in MUEVE:
            r.error(en, 'move es %s, no %r' % (', '.join('"%s"' % n for n in MUEVE), p['move']))
        _nombre_o_grados(r, p.get('angle'), 'angle', ANGULOS, en)
        _nombre_o_grados(r, p.get('height'), 'height', ALTURAS, en)
        for k, lo, hi in (('push', -0.6, 0.6), ('lens', 10, 300), ('fstop', 0.5, 64), ('lead', 0, 0.3)):
            _numero(r, p, k, en, lo, hi)
    if antes is not None and not r.errores and fin + 1 - antes < CORTO * fps:
        r.avisos.append('shots[%d]: dura %.1f s: no se llega a ver. Dale un segundo o más' % (len(spec['shots']) - 1, (fin + 1 - antes) / fps))
    return r.errores, r.avisos

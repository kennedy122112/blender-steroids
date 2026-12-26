"""El sonido de una animación, fabricado: golpes, pasos, roces, el ambiente y el eco de la sala, sin Blender y sin
grabaciones. `banda.py` lee de la escena cuándo suena cada cosa y desde dónde. Solo NumPy; se prueba con
tests/test_sonido.py.

Un golpe es la suma de los modos en que vibra el objeto, cada uno con su tono y su duración (síntesis modal): más chico,
más agudo; más fuerte, más brillante."""
import math
import wave

import numpy as np

try:
    from .validar import _Revision, parecida
except ImportError:              # fuera del add-on (los tests) se carga suelto
    from validar import _Revision, parecida

HZ = 48000

# tono (Hz por 1/m: el del primer modo es tono / tamaño), modos (veces el primero), cuánto dura el primero (s), cuánto
# menos duran los agudos, y cuánto ruido lleva el contacto
MATERIALES = {
    'metal': (150, (1, 1.58, 2.24, 2.92, 3.83, 4.9, 6.1, 7.7), 0.55, 0.45, 0.25),
    'glass': (95, (1, 2.32, 4.25, 6.63, 9.38), 0.4, 0.5, 0.15),
    'ceramic': (120, (1, 1.9, 2.87, 4.3, 5.9), 0.09, 0.4, 0.3),
    'wood': (75, (1, 1.72, 2.65, 3.9, 5.3), 0.045, 0.6, 0.45),
    'stone': (170, (1, 1.8, 2.7, 3.7), 0.025, 0.5, 0.8),
    'plastic': (90, (1, 1.6, 2.5, 3.6), 0.03, 0.7, 0.5),
    'soft': (28, (1, 1.5), 0.03, 0.8, 0.5),
}
# el piso contesta siempre igual, no según el tamaño: (Hz, cuánto, s) de cada modo, y el brillo del contacto (Hz). Casi
# todo por encima de 150 Hz: lo de abajo no sale por los parlantes de un portátil
PISOS = {
    'wood': (((95, 0.45, 0.04), (190, 1.0, 0.032), (315, 0.8, 0.022), (540, 0.6, 0.014), (930, 0.35, 0.008)), 3000),
    'stone': (((150, 0.5, 0.014), (430, 1.0, 0.008), (1150, 0.7, 0.004)), 5500),
    'soft': (((85, 0.7, 0.026), (170, 1.0, 0.018)), 1300),
}
ROCES = {'cloth': (900, 5200), 'air': (140, 900)}    # la banda del ruido, en Hz
AMBIENTES = {'room': (50, 420), 'wind': (90, 1100)}
SALAS = {'none': None, 'small': (0.35, -17), 'room': (0.7, -15), 'hall': (1.8, -12), 'outdoors': (0.25, -28)}    # (s, dB)

SPEC = frozenset('tracks room ambience ambienceLevel level'.split())
PISTA = frozenset('object sound on size pitch ring gain at seed'.split())
SONIDOS = tuple(MATERIALES) + ('step',) + tuple(ROCES)
# cuánto más bajo que un golpe suena cada cosa, en dB, si `gain` es 0
NIVEL = {'step': -10, 'cloth': -20, 'air': -22}
AGARRA = 0.35                    # cuánto queda de lo que venía sonando cuando el objeto vuelve a golpear
BLANDO = 0.6                     # el oído comprime: la mitad de velocidad se oye menos que la mitad de fuerte


def db(x):
    return 10 ** (x / 20)


def _dado(*semilla):
    return np.random.default_rng([abs(int(x)) for x in semilla])


def banda(x, desde, hasta):
    """El ruido `x` con solo lo que está entre dos frecuencias, con bordes suaves."""
    f = np.fft.rfftfreq(len(x), 1 / HZ)
    g = 1 / (1 + (f / hasta) ** 4) * (f / desde) ** 4 / (1 + (f / desde) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


def _modos(lista, dado):
    """La suma de [(Hz, cuánto, s)]: cada uno empieza en cero, así el golpe no hace clic."""
    n = int(HZ * min(6.0, 7 * max(t for _, _, t in lista))) + 1
    t = np.arange(n) / HZ
    y = np.zeros(n)
    for f, a, dura in lista:
        if f < 0.45 * HZ:
            y += a * np.exp(-t / dura) * np.sin(2 * math.pi * f * t + (0 if a > 0.99 else dado.uniform(-0.4, 0.4)))
    return y


def _contacto(dura, brillo, dado):
    """El chasquido de tocar: ruido muy corto."""
    n = int(HZ * dura * 8)
    return banda(dado.standard_normal(n), 60, brillo) * np.exp(-np.arange(n) / (HZ * dura))


def _suma(*ys):
    """Suma ondas de distinto largo, que empiezan a la vez o a los `s` segundos: (onda, s)."""
    ys = [(y, 0.0) if isinstance(y, np.ndarray) else y for y in ys]
    out = np.zeros(max(len(y) + int(s * HZ) for y, s in ys))
    for y, s in ys:
        i = int(s * HZ)
        out[i:i + len(y)] += y
    return out


def _a_uno(y):
    return y / max(float(np.abs(y).max()), 1e-12)


def golpe(material, tamano, fuerza=1.0, piso='wood', tono=1.0, dura=1.0, semilla=0):
    """Un objeto de `tamano` metros que golpea, con `fuerza` de 0 a 1 (la de su golpe más fuerte). Pico en 1."""
    hz, modos, larga, cae, ruido = MATERIALES[material]
    dado = _dado(semilla, 7)                         # la misma pieza vibra siempre en los mismos modos
    base = hz * tono / max(float(tamano), 1e-3)
    tope = base * (2.5 + 7 * fuerza)                 # un toque suave no llega a excitar los agudos
    lista = []
    for i, m in enumerate(modos):
        f = base * m * dado.uniform(0.985, 1.015)
        a = (1.0 if i == 0 else dado.uniform(0.45, 0.9)) * math.exp(-(f / tope) ** 2)
        t = larga * dura * m ** -cae
        if material in ('metal', 'glass'):           # dos modos casi iguales: por eso ondula al apagarse
            lista += [(f, a * 0.6, t), (f * (1 + dado.uniform(0.002, 0.006)), a * 0.4, t * 0.9)]
        else:
            lista.append((f, a, t))
    y = _a_uno(_modos(lista, dado))
    c = _a_uno(_contacto(0.0015 if material != 'soft' else 0.006, min(9000, max(tope, 1500)), _dado(semilla, 11)))
    modos_piso, brillo = PISOS[piso]
    p = _a_uno(_modos(modos_piso, dado))
    return _a_uno(_suma(y, ruido * (0.4 + 0.6 * fuerza) * c, 0.35 * fuerza * p))


def paso(piso, fuerza=1.0, tono=1.0, dura=1.0, semilla=0, salto=False):
    """Una pisada: el talón y enseguida la punta; al caer de un salto, todo el pie junto. Pico en 1."""
    dado = _dado(semilla, 13)
    modos, brillo = PISOS[piso]

    def apoyo(cuanto, luz):
        v = tono * dado.uniform(0.94, 1.06)          # ninguna pisada es igual a otra
        m = _a_uno(_modos([(f * v, a * dado.uniform(0.8, 1.0), t * dura) for f, a, t in modos], dado))
        return cuanto * _suma(m, 0.55 * _a_uno(_contacto(0.003, brillo * luz, dado)))
    talon, punta = apoyo(1.0, 0.6 + 0.4 * fuerza), apoyo(0.45, 0.5)
    n = int(HZ * 0.09)
    suela = 0.05 * _a_uno(banda(dado.standard_normal(n), 500, brillo) * np.hanning(n))
    return _a_uno(_suma(talon, (punta, 0.012 if salto else dado.uniform(0.07, 0.09)), (suela, 0.03)))


def roce(cual, rapidez, fps, largo, semilla=0):
    """Tela o aire: un ruido que crece con la rapidez (de 0 a 1) del objeto en cada fotograma."""
    y = banda(_dado(semilla, 17).standard_normal(largo), *ROCES[cual])
    t = np.arange(largo) / HZ * fps
    v = np.interp(t, np.arange(len(rapidez)), np.asarray(rapidez, float))
    if cual == 'cloth':                              # la tela suena a pliegues, no a viento parejo
        v = v * (0.6 + 0.4 * np.clip(_a_uno(banda(_dado(semilla, 19).standard_normal(largo), 3, 14)) * 1.6, -1, 1))
    return _a_uno(y) * np.clip(v, 0, 1)


def ambiente(cual, largo, semilla=3):
    """El fondo que siempre hay, en estéreo y con valor eficaz 1: sin él, entre golpe y golpe parece que se cortó."""
    out = []
    for lado in (0, 1):
        x = _dado(semilla, 23, lado).standard_normal(largo)
        f = np.maximum(np.fft.rfftfreq(largo, 1 / HZ), 1.0)
        x = banda(np.fft.irfft(np.fft.rfft(x) / np.sqrt(f), largo), *AMBIENTES[cual])
        if cual == 'wind':                           # ráfagas
            t = np.arange(largo) / HZ
            x = x * (1 + 0.45 * np.sin(2 * math.pi * 0.13 * t + 1) + 0.3 * np.sin(2 * math.pi * 0.31 * t))
        out.append(x)
    y = np.array(out)
    return y / max(float(np.sqrt((y ** 2).mean())), 1e-12)


def eco(y, sala, semilla=5):
    """`y` (2 x n) con el eco de una sala. El eco se apaga antes en los agudos."""
    if not SALAS[sala]:
        return y
    dura, nivel = SALAS[sala]
    n, largo = int(HZ * dura * 1.2), y.shape[1]
    t = np.arange(n) / HZ
    out = np.empty_like(y)
    m = 1 << (largo + n).bit_length()
    mono = np.fft.rfft(y.mean(0), m)
    for i in (0, 1):
        r = _dado(semilla, 29, i).standard_normal(n)
        ir = banda(r, 150, 1600) * np.exp(-6.9 * t / dura) + 0.35 * banda(r, 1600, 6000) * np.exp(-6.9 * t / (0.5 * dura))
        ir[:int(0.008 * HZ)] = 0                     # la primera pared está a un par de metros
        ir *= db(nivel) / math.sqrt(float((ir ** 2).sum()))
        out[i] = y[i] + np.fft.irfft(mono * np.fft.rfft(ir, m), m)[:largo]
    return out


def lados(pan):
    """Cuánto va a cada lado, de -1 (izquierda) a 1, sin que cambie la fuerza total."""
    a = (np.clip(pan, -1, 1) + 1) * math.pi / 4
    return np.array([np.cos(a), np.sin(a)]) * math.sqrt(2)


def nivel(v, tope):
    """Cuánto más bajo, en dB, suena un golpe a velocidad `v` que el más fuerte de su pista."""
    return 20 * BLANDO * math.log10(max(v, 1e-6) / tope)


def pista(p, golpes, largo, semilla=0):
    """(2 x largo) de una pista de golpes o pasos: [(s, velocidad, tamaño, pan, dB por la distancia)]."""
    y = np.zeros((2, largo))
    if not golpes:
        return y
    tope, piso = max(g[1] for g in golpes), p.get('on', 'wood')
    tono, dura, que = p.get('pitch', 1.0), p.get('ring', 1.0), p['sound']
    sale = db(p.get('gain', 0) + NIVEL.get(que, 0))
    for k, (s, v, tamano, pan, lejos) in enumerate(golpes):
        i, f = int(round(s * HZ)), (v / tope) ** BLANDO
        if not 0 <= i < largo:
            continue
        if que == 'step':
            junto = any(j != k and abs(g[0] - s) < 0.02 for j, g in enumerate(golpes))
            w = paso(piso, f, tono, dura, semilla * 1000 + k, junto) * (0.7 if junto else 1)
        else:
            w = golpe(que, tamano, f, piso, tono, dura, semilla)
            # el golpe nuevo corta parte de lo que venía sonando: el piso lo agarra
            n = min(int(0.004 * HZ), largo - i)
            y[:, i:i + n] *= np.linspace(1, AGARRA, n)
            y[:, i + n:] *= AGARRA
        w = w[:largo - i]
        y[:, i:i + len(w)] += lados(pan)[:, None] * w * f * sale * db(lejos)
    if que != 'step' and len(golpes) > 2:            # ya quieto y apoyado del todo, deja de vibrar pronto
        i = int(golpes[-1][0] * HZ)
        if 0 <= i < largo:
            y[:, i:] *= np.exp(-np.arange(largo - i) / (0.12 * HZ))
    return y


def mezcla(pistas, largo, sala='room', fondo=None, nivel_fondo=-52, pico=-1.0):
    """La banda sonora (2 x largo) con su punto más alto en `pico` dB. El fondo va `nivel_fondo` dB debajo de ese punto."""
    y = np.sum(pistas, axis=0) if len(pistas) else np.zeros((2, largo))
    y = eco(y, sala)
    alto = float(np.abs(y).max())
    y = y / alto if alto > 1e-9 else y
    if fondo:
        y = y + ambiente(fondo, largo) * db(nivel_fondo)
    n = min(largo // 2, int(0.03 * HZ))              # sin chasquido al empezar ni al cortar
    y[:, :n // 6] *= np.linspace(0, 1, n // 6)
    y[:, largo - n:] *= np.linspace(1, 0, n)
    alto = float(np.abs(y).max())
    return y * (db(pico) / alto) if alto > 1e-9 else y


def guardar(ruta, y):
    """WAV estéreo de 16 bits, con un poco de ruido para que lo muy bajo no suene a escalones."""
    d = _dado(31)
    x = y.T * 32767 + d.random(y.T.shape) - d.random(y.T.shape)
    with wave.open(ruta, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(HZ)
        w.writeframes(np.clip(np.round(x), -32768, 32767).astype('<i2').tobytes())


# ----------------------------------------------------------------------------------- validar

def _numero(r, d, k, donde, desde=None, hasta=None):
    v = d.get(k)
    if v is None:
        return
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
            or desde is not None and v < desde or hasta is not None and v > hasta:
        limites = '' if desde is None else ' de %g a %g' % (desde, hasta)
        r.error(donde, '%s tiene que ser un número%s, no %r' % (k, limites, v))


def _opcion(r, v, donde, k, opciones):
    if v is not None and (not isinstance(v, str) or v not in opciones):
        r.error(donde, '%s: no hay «%s»%s. Hay: %s' % (k, v, parecida(v, opciones), ', '.join(opciones)))


def revisar(spec, objetos):
    """(errores, avisos) del spec de `sound`. `objetos`: los nombres de la escena."""
    r = _Revision(set(objetos), None, 24, 1.0)
    if not r.dic(spec, 'spec', SPEC, ('tracks',)):
        return r.errores, r.avisos
    _opcion(r, spec.get('room'), 'spec', 'room', SALAS)
    _opcion(r, spec.get('ambience'), 'spec', 'ambience', AMBIENTES)
    _numero(r, spec, 'ambienceLevel', 'spec', -90, -12)
    _numero(r, spec, 'level', 'spec', -40, 0)
    pistas = r.lista(spec, 'tracks')
    if not pistas and not r.errores and not spec.get('ambience'):
        r.error('tracks', 'está vacío: di qué suena')
    for i, p in enumerate(pistas):
        donde = 'tracks[%d]' % i + (' «%s»' % p['object'] if isinstance(p, dict) and p.get('object') else '')
        if not r.dic(p, donde, PISTA, ('sound',)):
            continue
        _opcion(r, p['sound'], donde, 'sound', SONIDOS)
        _opcion(r, p.get('on'), donde, 'on', PISOS)
        for k, desde, hasta in (('size', 0.001, 100), ('pitch', 0.1, 10), ('ring', 0.05, 20), ('gain', -60, 40), ('seed', 0, 1e9)):
            _numero(r, p, k, donde, desde, hasta)
        if p.get('object') is not None:
            r.existe(p['object'], donde, 'object')
        elif p['sound'] in ROCES:
            r.error(donde, '%s suena según lo rápido que va algo: falta «object»' % p['sound'])
        elif p.get('at') is None:
            r.error(donde, 'falta «object» (suena con sus golpes o sus pasos) o «at» (los fotogramas en que suena)')
        if p.get('at') is not None:
            if p['sound'] in ROCES:
                r.error(donde, '%s no lleva at: suena mientras el objeto se mueve' % p['sound'])
            elif not isinstance(p['at'], list) or not p['at'] or not all(_momento(x) for x in p['at']):
                r.error(donde, 'at es una lista de fotogramas, o de [fotograma, fuerza]: [12, [40, 0.5]]')
    return r.errores, r.avisos


def _momento(x):
    x = x if isinstance(x, list) else [x]
    return len(x) in (1, 2) and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in x) \
        and (len(x) == 1 or x[1] > 0)

"""
Pruebas de las manos que se cierran sobre lo que agarran (agarre.py), sin Blender.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import agarre as A  # noqa: E402
import validar  # noqa: E402

S = 0.1                          # el largo de la mano de las pruebas


class Forma:
    """Una cosa por su distancia exacta a la superficie: la interfaz que ops.py arma con la malla."""

    def __init__(self, dist, media):
        self.dist = lambda p: dist(np.atleast_2d(np.asarray(p, float)))
        rnd = np.random.default_rng(1)
        p = rnd.uniform(-1, 1, (15000, 3)) * np.asarray(media) * 1.02
        for _ in range(12):                                  # a la superficie, por el gradiente
            p = p - self._grad(p) * self.dist(p)[:, None]
        self.puntos = p[np.abs(self.dist(p)) < 1e-4]

    def _grad(self, p, e=1e-5):
        g = np.stack([self.dist(p + d) - self.dist(p - d) for d in np.eye(3) * e], 1) / (2 * e)
        return g / np.maximum(np.linalg.norm(g, axis=1), 1e-9)[:, None]

    def rayo(self, p, d):
        q, d = np.array(p, float) + np.asarray(d) * 1e-6, np.asarray(d, float)
        s0 = np.sign(self.dist(q)[0])
        for _ in range(400):
            h = abs(self.dist(q)[0])
            if h < 1e-7:
                return q
            q = q + d * h
            if np.linalg.norm(q) > 5 or np.sign(self.dist(q)[0]) == -s0:
                return q if np.linalg.norm(q) < 5 else None
        return q

    def cercano(self, p):
        p = np.atleast_2d(p)
        return (p - self._grad(p) * self.dist(p)[:, None])[0]


def barra(r, media=.4):
    def d(p):
        a = np.stack([np.hypot(p[:, 0], p[:, 1]) - r, np.abs(p[:, 2]) - media], 1)
        return np.linalg.norm(np.maximum(a, 0), axis=1) + np.minimum(a.max(1), 0)
    return Forma(d, (r, r, media))


def pelota(r):
    return Forma(lambda p: np.linalg.norm(p, axis=1) - r, (r, r, r))


def caja(x, y, z):
    h = np.array((x, y, z)) / 2

    def d(p):
        a = np.abs(p) - h
        return np.linalg.norm(np.maximum(a, 0), axis=1) + np.minimum(a.max(1), 0)
    return Forma(d, h)


def toma(cosa, **k):
    return A.agarrar(cosa, k.pop('brazo', (0, .4, 0)), S, **k)


def entra(piezas, cosa):
    """Lo más que se mete un dedo en la cosa, en fracción de su radio."""
    peor = 0
    for tipo, p, r in piezas:
        if tipo == 'cadena' and len(p) == 4:
            q, w = A._muestras(p, r, 10)
            peor = max(peor, float(((w - cosa.dist(q)) / w).max()))
    return peor


class Tamanos(unittest.TestCase):
    def test_barras_de_todos_los_gruesos(self):
        antes = None
        for r in (.004, .008, .014, .02, .028, .036):
            cosa = barra(r)
            piezas, inf = toma(cosa)
            self.assertEqual(inf['grip'], 'wrap', r)
            self.assertEqual(sorted(inf['touching']), ['index', 'middle', 'pinky', 'ring', 'thumb'], r)
            self.assertLess(entra(piezas, cosa), .2, r)
            abre = np.linalg.norm(np.array(inf['fingertips']['middle']) - inf['wrist'])
            if antes is not None:                            # cuanto más gruesa, más abierta la mano
                self.assertGreater(abre, antes - .003, r)
            antes = abre

    def test_pelotas(self):
        for r in (.016, .02, .028, .036, .04, .046):
            cosa = pelota(r)
            piezas, inf = toma(cosa)
            self.assertIn('thumb', inf['touching'], r)
            self.assertGreaterEqual(len(inf['touching']), 3, r)
            self.assertLess(entra(piezas, cosa), .2, r)

    def test_algo_diminuto_se_pellizca(self):
        for r in (.002, .006, .012):
            cosa = pelota(r)
            piezas, inf = toma(cosa)
            self.assertEqual(inf['grip'], 'pinch', r)
            self.assertIn('thumb', inf['touching'], r)
            self.assertIn('index', inf['touching'], r)
            self.assertLess(entra(piezas, cosa), .2, r)

    def test_algo_que_no_cabe_va_sobre_la_palma(self):
        cosa = caja(.2, .2, .03)
        for sube in (0, -.05, -.15):                          # también con el brazo inclinado
            piezas, inf = toma(cosa, brazo=(0, .4, sube))
            self.assertEqual(inf['grip'], 'support', sube)
            self.assertGreater(inf['palm'][2], .9)
            self.assertLess(inf['wrist'][2], -.015)
            self.assertLess(entra(piezas, cosa), .3, sube)

    def test_sostener_una_cuna(self):
        cosa = caja(.08, .06, .035)
        piezas, inf = toma(cosa, palma='up')
        self.assertEqual(inf['grip'], 'support')
        self.assertGreaterEqual(len(inf['touching']), 4)
        self.assertIn('thumb', inf['touching'])
        self.assertLess(entra(piezas, cosa), .2)
        self.assertGreater(inf['fingertips']['middle'][2], -.0175)       # los dedos suben por delante


class Lados(unittest.TestCase):
    def test_las_manos_son_espejo(self):
        _, d = toma(barra(.01), lado='right')
        _, i = toma(barra(.01), lado='left')
        for k in d['fingertips']:
            a, b = d['fingertips'][k], i['fingertips'][k]
            np.testing.assert_allclose((a[0], a[1], a[2]), (-b[0], b[1], b[2]), atol=2e-3)

    def test_la_palma_mira_hacia_adentro_y_el_pulgar_arriba(self):
        _, d = toma(barra(.01), lado='right')                # la derecha: su palma mira a +X con el brazo hacia -Y
        self.assertGreater(d['palm'][0], .95)
        self.assertGreater(d['fingertips']['thumb'][2], d['fingertips']['pinky'][2])

    def test_barra_acostada_se_toma_por_arriba(self):
        b = barra(.01)
        acostada = Forma(lambda p: b.dist(p[:, [1, 2, 0]]), (.4, .01, .01))
        for lado in A.LADOS:
            _, inf = toma(acostada, lado=lado)
            self.assertLess(inf['palm'][2], -.9)

    def test_otro_tamano_de_mano(self):
        _, chica = A.agarrar(barra(.02), (0, .4, 0), .06)
        _, grande = A.agarrar(barra(.02), (0, .4, 0), .2)
        self.assertEqual(len(chica['touching']), 5)
        self.assertEqual(len(grande['touching']), 5)


class Suelta(unittest.TestCase):
    def test_abierta_y_puno(self):
        def largo(c):
            _, inf = A.suelta((0, 0, 0), (0, .3, 0), S, cierra=c)
            return np.linalg.norm(np.array(inf['fingertips']['middle']) - inf['wrist'])
        self.assertGreater(largo(0), .8 * S)
        self.assertLess(largo(1), .5 * S)


class Malla(unittest.TestCase):
    def test_piezas_cerradas(self):
        v, f = A.malla(toma(barra(.01))[0], .001)
        aristas = {}
        for c in f:
            for a, b in zip(c, c[1:] + c[:1]):
                aristas[min(a, b), max(a, b)] = aristas.get((min(a, b), max(a, b)), 0) + 1
        self.assertEqual(set(aristas.values()), {2})
        self.assertTrue(np.isfinite(v).all())


class Parametros(unittest.TestCase):
    def errores(self, **k):
        o = dict({'name': 'M', 'type': 'hand', 'holds': 'Palo', 'arm': [0, 1, 0]}, **k)
        return validar.revisar({'objects': [o]}, ['Palo'])

    def test_bien(self):
        self.assertEqual(self.errores(size=.1, palm='up', grip='support', hand='left'), ([], []))
        self.assertEqual(self.errores(holds=None, at=[0, 0, 0], curl=1), ([], []))

    def test_mal(self):
        for k in (dict(arm=None), dict(arm=[1, 2]), dict(hand='D'), dict(grip='puño'), dict(palm='lado'), dict(palm=[0, 0, 0]),
                  dict(size=0), dict(curl=2), dict(holds='Pal'), dict(holds=None)):
            self.assertEqual(len(self.errores(**k)[0]), 1, k)

    def test_brazo_pegado(self):
        with self.assertRaises(validar.SpecInvalido):
            toma(barra(.01), brazo=(0, .01, 0))


if __name__ == '__main__':
    unittest.main()

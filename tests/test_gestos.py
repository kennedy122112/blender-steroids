"""
Pruebas de las expresiones (addon/blender_steroids/gestos.py), sin Blender: que la cara neutra sea la que estaba, que cada
gesto deforme lo que dice, y que el tiempo de los gestos, el parpadeo y la mirada sea el pedido. La cara armada y medida en
la malla: tests/integration/personaje.py, grupo caras.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import gestos as G  # noqa: E402

OVALO = G.rejilla(np.sqrt(1 - G.T ** 2), -np.sqrt(1 - G.T ** 2))
LINEA = (0.4 * G.T ** 2 - 0.1, 0.4 * G.T ** 2 - 0.3)
alto = lambda p: float((p[:, -1, 1] - p[:, 0, 1]).max())
caras = {n: {p: e.get(p) for p in G.PARTES} for n, e in G.EXPRESIONES.items()}


class Formas(unittest.TestCase):
    def test_una_silueta_se_mide_por_columnas(self):
        a = np.linspace(0, 2 * np.pi, 64, endpoint=False)
        c, ancho, medio, arriba, abajo = G.tira(np.column_stack([3 + 2 * np.cos(a), 1 + 0.5 * np.sin(a)]),
                                               np.column_stack([np.arange(64), (np.arange(64) + 1) % 64]))
        np.testing.assert_allclose([*c, ancho, medio], [3, 1, 2, 0.5], atol=1e-6)
        np.testing.assert_allclose(arriba, np.sqrt(1 - (G.T * 0.999) ** 2), atol=0.06)
        np.testing.assert_allclose(arriba, -abajo, atol=1e-6)

    def test_neutral_no_cambia_nada(self):
        np.testing.assert_allclose(G.ojo(OVALO, {}, 1), OVALO, atol=1e-12)
        np.testing.assert_allclose(G.brillo(OVALO * 0.2 + [0.2, 0.4], np.array([0.2, 0.4]), {}, 1), OVALO * 0.2 + [0.2, 0.4])
        p, lengua = G.boca({}, LINEA, 0.1)
        np.testing.assert_allclose(p, G.rejilla(*LINEA), atol=1e-12)
        self.assertLess(alto(lengua), 1e-9)

    def test_ninguna_forma_se_da_vuelta(self):
        """Una columna con el borde de arriba debajo del de abajo dejaría la malla cruzada."""
        for n, e in list(caras.items()) + [('blink', {'eyes': G.PARPADEO['eyes']})]:
            for lado in (1, -1):
                p = G.ojo(OVALO, e.get('eyes'), lado)
                self.assertGreater((p[:, -1, 1] - p[:, 0, 1]).min(), -1e-9, n)
                self.assertTrue((np.diff(p[:, 0, 0]) > 0).all(), n)
            for q in G.boca(e.get('mouth'), LINEA, 0.1):
                self.assertGreater((q[:, -1, 1] - q[:, 0, 1]).min(), -1e-9, n)

    def test_cada_gesto_hace_lo_suyo(self):
        ojo = {n: G.ojo(OVALO, e['eyes'], 1) for n, e in caras.items()}
        boca = {n: G.boca(e['mouth'], LINEA, 0.1) for n, e in caras.items()}
        self.assertGreater(alto(ojo['scared']), 1.2 * alto(OVALO))
        self.assertLess(alto(ojo['laugh']), 0.2 * alto(OVALO))
        self.assertLess(alto(ojo['sleepy']), 0.7 * alto(OVALO))
        adentro, afuera = 20, G.COLUMNAS - 21                          # con la nariz del lado de +x
        self.assertLess(ojo['angry'][adentro, -1, 1], ojo['angry'][afuera, -1, 1] - 0.3)
        self.assertGreater(ojo['sad'][adentro, -1, 1], ojo['sad'][afuera, -1, 1] + 0.1)
        medio = G.COLUMNAS // 2
        sube = lambda n: float(boca[n][0][[1, -2]].mean((0, 1))[1] - boca[n][0][medio].mean(0)[1])
        self.assertGreater(sube('happy'), 0.3)
        self.assertLess(sube('sad'), -0.3)
        self.assertGreater(alto(boca['surprised'][0]), 1)
        self.assertGreater(alto(boca['laugh'][1]), 0.2)                # la lengua solo asoma al reír
        self.assertLess(alto(boca['happy'][1]), 1e-9)

    def test_la_lengua_no_se_sale_de_la_boca(self):
        for v in (caras['laugh']['mouth'], dict(caras['scared']['mouth'], tongue=1), dict(caras['surprised']['mouth'], tongue=1)):
            p, q = G.boca(v, LINEA, 0.1)
            x = q[:, 0, 0]
            self.assertTrue((q[:, 0, 1] >= np.interp(x, p[:, 0, 0], p[:, 0, 1]) - 1e-9).all())
            self.assertTrue((q[:, -1, 1] <= np.interp(x, p[:, 0, 0], p[:, -1, 1]) + 1e-9).all())

    def test_el_brillo_baja_con_el_parpado_sin_aplastarse(self):
        en = np.array([0.2, 0.45])
        g = OVALO * 0.25 + en
        q = G.brillo(g, en, caras['sleepy']['eyes'], 1)
        techo = np.interp(en[0], OVALO[:, 0, 0], G.ojo(OVALO, caras['sleepy']['eyes'], 1)[:, -1, 1])
        self.assertLess(q[..., 1].max(), techo + 0.02)
        self.assertAlmostEqual(alto(q), alto(g) * 0.7, places=6)

    def test_las_cejas_son_simetricas_salvo_que_se_pida(self):
        a, b = G.ceja(caras['angry']['brows'], 1, -1, 0.1), G.ceja(caras['angry']['brows'], -1, 1, 0.1)
        np.testing.assert_allclose(a[:, :, 1], b[::-1, :, 1], atol=1e-9)
        self.assertLess(a[1, 0, 1], a[-2, 0, 1])                       # el lado de la nariz, más abajo
        a, b = G.ceja(caras['thinking']['brows'], 1, -1, 0.1), G.ceja(caras['thinking']['brows'], -1, 1, 0.1)
        self.assertGreater(a[..., 1].mean(), b[..., 1].mean() + 0.4)


class Tiempo(unittest.TestCase):
    F = np.arange(1, 101)

    def test_un_gesto_empieza_y_termina_cuando_se_le_dice(self):
        p = G.pesos([{'frame': 20, 'expression': 'happy', 'blend': 10, 'amount': 0.8}, {'frame': 60, 'expression': 'neutral', 'blend': 0}],
                    ['happy', 'sad'], self.F)
        self.assertEqual([p['happy'][f - 1] for f in (1, 20, 30, 59, 60, 100)], [0, 0, 0.8, 0.8, 0, 0])
        self.assertAlmostEqual(p['happy'][24], 0.4)
        self.assertEqual(p['sad'].max(), 0)

    def test_si_otro_llega_antes_sale_de_donde_iba(self):
        p = G.pesos([{'frame': 10, 'expression': 'happy', 'blend': 20}, {'frame': 18, 'expression': 'scared', 'blend': 4}],
                    ['happy', 'scared'], self.F)
        self.assertLess(max(np.abs(np.diff(p[e])).max() for e in p), 0.45)
        self.assertLessEqual((p['happy'] + p['scared']).max(), 1 + 1e-9)
        self.assertEqual((p['happy'][30], p['scared'][30]), (0, 1))

    def test_parpadea_a_ritmo_de_persona_y_nunca_donde_no_debe(self):
        for s in range(8):
            g = G.parpadeos(1, 2400, 24, 3, s, [(500, 700)])
            self.assertTrue(18 < len(g) < 50, len(g))                  # cien segundos, uno cada tres más o menos
            self.assertGreater(np.std(np.diff(g)), 8)
            self.assertFalse([x for x in g if 500 <= x <= 700])
        self.assertEqual(G.parpadeos(1, 240, 24, 3, 5), G.parpadeos(1, 240, 24, 3, 5))

    def test_un_parpadeo_dura_lo_que_dura(self):
        for fps in (24, 60):
            c = G.cierre([50], self.F, fps)
            self.assertEqual(c[49], 1)
            self.assertTrue(0.12 * fps < (c > 0.02).sum() < 0.3 * fps, (fps, (c > 0.02).sum()))

    def test_mira_hacia_donde_esta_la_cosa(self):
        ejes = np.array([0, -1.0, 0]), np.array([0, 0, 1.0]), np.array([1.0, 0, 0])
        for d, bien in (((0, -1, 0), (0, 0)), ((1, -1, 0), (1, 0)), ((-0.2, -1, 0), (-0.28, 0)), ((0, -1, -5), (0, -1)), ((0, -1, 0.2), (0, 0.4))):
            np.testing.assert_allclose(G.mirada(*ejes, d), bien, atol=0.01)


class Validar(unittest.TestCase):
    BASE = {'head': 'Cabeza', 'eyes': ['OjoI', 'OjoD']}
    HAY = ['Cabeza', 'OjoI', 'OjoD', 'Boca', 'Tapa']

    def errores(self, **k):
        return G.revisar(dict(self.BASE, **k), self.HAY)[0]

    def test_lo_que_esta_bien_pasa_callado(self):
        self.assertEqual(G.revisar(dict(self.BASE, mouth='Boca', brows=True, blink={'every': 4}, look=[
            {'frame': 3, 'at': 'Tapa'}, {'frame': 9, 'at': 'camera'}, {'frame': 12, 'at': [0, 1, 2]}, {'frame': 20, 'at': None}],
            expressions={'picaro': {'from': 'smirk', 'mouth': {'curve': 0.5}}}, play=[{'frame': 1, 'expression': 'picaro', 'amount': 0.5}]),
            self.HAY), ([], []))

    def test_cada_error_se_dice(self):
        for k, texto in (({'head': 'Cabesa'}, '¿Cabeza?'), ({'mouth': 'OjoI'}, 'dos veces'), ({'eyes': 3}, 'eyes'),
                         ({'play': [{'frame': 1, 'expression': 'hapy'}]}, '¿happy?'), ({'play': [{'frame': 1}]}, 'expression'),
                         ({'play': [{'frame': 1, 'expression': 'happy', 'amount': 2}]}, 'amount'), ({'look': [{'frame': 1, 'at': 'Tapon'}]}, 'Tapon'),
                         ({'look': [{'frame': 1, 'at': [1, 2]}]}, 'at es'), ({'blink': {'every': 0}}, 'every'),
                         ({'expressions': {'x': {'from': 'y'}}}, 'from'), ({'expressions': {'neutral': {}}}, 'neutral'),
                         ({'expressions': {'x': {'mouth': {'open': 1, 'curve': 'a'}}}}, 'curve')):
            e = self.errores(**k)
            self.assertEqual(len(e), 1, (k, e))
            self.assertIn(texto, e[0])

    def test_una_expresion_propia_parte_de_otra(self):
        c = G.catalogo({'expressions': {'x': {'from': 'happy', 'mouth': {'curve': 0.1}}}})
        self.assertEqual(c['x']['eyes'], G.EXPRESIONES['happy']['eyes'])
        self.assertEqual(c['x']['mouth'], {'width': 1.35, 'curve': 0.1})


if __name__ == '__main__':
    unittest.main()

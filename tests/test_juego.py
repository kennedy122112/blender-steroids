"""
Pruebas de la versión para juegos (juego.py), la parte que no necesita Blender.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import juego as J  # noqa: E402


class Elegir(unittest.TestCase):
    curva = [(1000, 0.0), (600, 0.1), (360, 0.2), (216, 0.9), (130, 4.0)]

    def test_la_mas_ligera_que_no_se_nota(self):
        self.assertEqual([J.elegir(self.curva, t) for t in (0, 0.1, 0.5, 1, 9)], [0, 1, 2, 3, 4])

    def test_sin_tope_o_si_ya_cabe_no_cede(self):
        for tope in (None, 5000):
            self.assertEqual(J.repartir([self.curva, self.curva], [0.25, 0.05], tope), ([2, 0], 1.0))

    def test_con_tope_ceden_todas_por_igual(self):
        ix, k = J.repartir([self.curva, self.curva], [0.25, 0.25], 500)
        self.assertEqual(ix, [3, 3])
        self.assertAlmostEqual(k, 0.9 / 0.25, 2)

    def test_un_tope_imposible_da_lo_mas_ligero(self):
        ix, _ = J.repartir([self.curva], [0.25], 50)
        self.assertEqual(ix, [4])


class Medidas(unittest.TestCase):
    def test_distancia(self):
        d = J.distancia(1.0)
        self.assertAlmostEqual(d * 2 * np.tan(np.radians(J.CAMPO / 2)), 1.0)
        self.assertAlmostEqual(J.distancia(1.0, 0.25), 4 * d)

    def test_lado_de_la_imagen(self):
        self.assertEqual(J.lado_textura(1e-9, 1), 256)
        self.assertEqual(J.lado_textura(1e9, 1), 2048)
        self.assertEqual(J.lado_textura(0.5, 1), 1024)
        self.assertEqual(J.lado_textura(0.5, 1), J.lado_textura(0.5 * 100, 10))      # igual a cualquier tamaño

    def test_poses_distintas(self):
        a, b, c = [[1, 0, 0, 0]], [[0, 1, 0, 0]], [[0.9, 0.43589, 0, 0]]
        self.assertEqual(J.lejanas([a, a, c, b], 2), [3, 0])
        self.assertEqual(J.lejanas([a, a, c, b], 4), [3, 0, 2])                      # la repetida sobra
        self.assertEqual(len(J.lejanas([a, a, a], 3)), 1)                            # repetidas no cuentan


class Imagen(unittest.TestCase):
    def test_achicar_no_mezcla_el_fondo(self):
        im, p = np.zeros((4, 4, 3), 'f4'), np.zeros((4, 4), bool)
        im[:2, 0], p[:2, 0] = 0.8, True
        chica, q = J.achicar(im, p)
        self.assertTrue(np.allclose(chica[0, 0], 0.8))
        self.assertEqual(q.tolist(), [[True, False], [False, False]])

    def test_rellenar_estira_cada_isla_y_no_toca_lo_pintado(self):
        im, p = np.zeros((9, 20, 3), 'f4'), np.zeros((9, 20), bool)
        im[4, 3], im[4, 16], p[4, 3], p[4, 16] = 0.2, 0.9, True, True
        out = J.rellenar(im, p, 3)
        self.assertTrue(np.allclose(out[1:8, 0:7], 0.2) and np.allclose(out[1:8, 13:20], 0.9))
        self.assertTrue(np.allclose(out[0, 10], 0.55))                               # el resto, el color medio

    def test_srgb(self):
        self.assertTrue(np.allclose(J.srgb(np.array([0, 0.2140411, 1, 7])), [0, 0.5, 1, 1], atol=1e-4))


class Chocar(unittest.TestCase):
    def test_extremos(self):
        azar = np.random.default_rng(0)
        p = azar.normal(size=(5000, 3))
        p = p / np.linalg.norm(p, axis=1)[:, None] * (1, 0.5, 2) + (3, 0, 0)
        e = J.extremos(p)
        self.assertLessEqual(len(e), J.PUNTAS + 6)
        self.assertTrue(np.allclose(np.ptp(e, axis=0), np.ptp(p, axis=0)))           # no se achica

    def test_capsula(self):
        azar = np.random.default_rng(0)
        p = azar.uniform((-0.2, -0.1, 0), (0.2, 0.1, 1.7), (4000, 3))
        c = J.capsula(p)
        self.assertTrue(np.allclose([c[:, 2].min(), c[:, 2].max()], [p[:, 2].min(), p[:, 2].max()]))
        self.assertTrue(0.1 < np.ptp(c[:, 0]) / 2 < 0.25)
        bola = J.capsula(azar.uniform(-1, 1, (4000, 3)))                             # más ancha que alta: no pasa de bola
        self.assertLessEqual(np.ptp(bola[:, 0]), np.ptp(bola[:, 2]) * 1.001)


if __name__ == '__main__':
    unittest.main()

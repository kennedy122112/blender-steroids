"""
Pruebas de las cuentas de choques.py (piezas que se atraviesan al animar), sin Blender. Lo que usa mallas de
verdad está en tests/integration/comandos.py y personaje.py.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import choques as C  # noqa: E402

CUBO = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
CARAS = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4],
                  [1, 5, 7], [1, 7, 3]])


class Cuentas(unittest.TestCase):
    def test_los_puntos_estan_en_la_superficie_y_repartidos_por_area(self):
        largo = CUBO * [10, 1, 1]
        p = C.en_malla(largo, CARAS, C.muestrear(largo, CARAS, 420))
        en_cara = np.minimum(np.abs(p), np.abs(p - [10, 1, 1])).min(axis=1)
        self.assertLess(en_cara.max(), 1e-9)
        tapas = (np.minimum(p[:, 0], 10 - p[:, 0]) < 1e-9).sum()     # las tapas son 2 de 42 de área
        self.assertAlmostEqual(tapas, 20, delta=3)

    def test_siguen_a_la_malla_deformada(self):
        m = C.muestrear(CUBO, CARAS)
        np.testing.assert_allclose(C.en_malla(CUBO + [1, 2, 3], CARAS, m), C.en_malla(CUBO, CARAS, m) + [1, 2, 3])

    def test_una_malla_sin_area_no_da_puntos(self):
        self.assertEqual(len(C.muestrear(CUBO * 0, CARAS)[0]), 0)

    def test_cerrada(self):
        self.assertTrue(C.cerrada(CUBO, CARAS))
        self.assertFalse(C.cerrada(CUBO, CARAS[2:]))                 # sin una cara: no tiene interior
        self.assertFalse(C.cerrada(CUBO, CARAS[:2]))                 # una lámina
        sueltos = CUBO[CARAS.reshape(-1)]                            # cada triángulo con sus propios vértices
        self.assertTrue(C.cerrada(sueltos, np.arange(36).reshape(-1, 3)))

    def test_tramos(self):
        self.assertEqual(C.tramos([5, 3, 4, 9]), [[3, 5], [9, 9]])
        self.assertEqual(C.tramos([1, 4, 7, 20], 3), [[1, 7], [20, 20]])
        self.assertEqual(C.tramos([]), [])

    def test_el_texto_dice_donde(self):
        t = C.texto({'object': 'Mano', 'into': 'Cabeza', 'frames': [[3, 5], [9, 9]], 'worst': 4, 'depth': 0.05, 'joined': False})
        self.assertIn('«Mano» se mete 0.050 m en «Cabeza» (fotogramas 3-5, 9; lo peor, en el 4)', t)


if __name__ == '__main__':
    unittest.main()

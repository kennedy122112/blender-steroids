"""
Pruebas de los planos de una película (planos.py), sin Blender.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import planos as P  # noqa: E402

ANCHO = 16 / 9


def caja(c, medidas):
    return np.array([(a, b, d) for a in (-1, 1) for b in (-1, 1) for d in (-1, 1)]) * np.array(medidas) / 2 + c


def imagen(p, en, m, lente, aspecto=ANCHO):
    return P.proyectar(p, en, m, lente, aspecto)[0]


class Encuadre(unittest.TestCase):
    def test_entra_justo_con_el_aire_pedido(self):
        for d in (P.direccion(0, 0), P.direccion(40, 10), P.direccion(-130, 35), P.direccion(200, -9)):
            for medidas in ((0.4, 0.3, 1.1), (3, 0.5, 0.4)):
                for aspecto in (ANCHO, 1.0, 9 / 16):
                    p, aire = caja([2, -1, 0.6], medidas), (0.2, 0.05, 0.1, 0.15)
                    en = P.encuadrar(p, d, 50, aspecto, aire)
                    uv = imagen(p, en, P.ejes(d), 50, aspecto)
                    lo, hi = uv.min(0), uv.max(0)
                    sobra = [1 - 0.4 - hi[1], lo[1] + 1 - 0.1, lo[0] + 1 - 0.2, 1 - 0.3 - hi[0]]
                    self.assertGreater(min(sobra), -1e-6)
                    # justo: o a lo alto o a lo ancho, toca los dos bordes
                    self.assertLess(min(max(sobra[:2]), max(sobra[2:])), 1e-6)

    def test_lo_que_sobra_queda_repartido(self):
        d = P.direccion(0, 0)
        uv = imagen(caja([0, 0, 1], (0.2, 0.2, 2)), P.encuadrar(caja([0, 0, 1], (0.2, 0.2, 2)), d, 50, ANCHO, (0.1, 0.1, 0.1, 0.1)), P.ejes(d), 50)
        self.assertAlmostEqual(uv[:, 0].min(), -uv[:, 0].max(), places=6)

    def test_los_verticales_quedan_derechos(self):
        for az in (0, 70, 200):
            self.assertAlmostEqual(P.ejes(P.direccion(az, 0))[2, 0], 0, places=9)
            self.assertGreater(P.ejes(P.direccion(az, 30))[2, 1], 0.8)

    def test_hacia_donde_mira_queda_mas_lugar(self):
        _, _, izq, der = P.aire('medium', 1.0)
        self.assertGreater(der, izq)
        _, _, izq, der = P.aire('medium', -1.0)
        self.assertGreater(izq, der)

    def test_nitido_lo_que_se_ve_y_no_mas(self):
        s, n = P.diafragma(1.4, 1.6, 85)
        self.assertTrue(1.4 < s < 1.6)
        self.assertTrue(3 < n < 22)
        self.assertGreater(P.diafragma(1.0, 2.0, 85)[1], n)
        self.assertEqual(P.diafragma(5.0, 5.1, 35)[1], 1.8)


class Camino(unittest.TestCase):
    FS = list(range(1, 62, 2))

    def anda(self, rebota=0.04):
        """Algo que avanza 2 m y rebota con cada paso."""
        return [caja([(f - 1) / 60 * 2, 0, 0.5 + rebota * abs(np.sin(f / 4))], (0.3, 0.3, 1)) for f in self.FS]

    def camino(self, mueve, d=P.direccion(0, 5), empuja=0.0, regiones=None):
        r = regiones or self.anda()
        en, m = P.camino(r, self.FS, 1, 61, d, 50, ANCHO, (0.1, 0.1, 0.1, 0.1), 24, mueve, empuja)
        self.assertEqual((en.shape, m.shape), ((61, 3), (61, 3, 3)))
        self.assertGreater(P.dentro(r, self.FS, 1, en, m, 50, ANCHO)[0], 0.99)
        return en, m

    def test_quieta_ve_todo_el_recorrido(self):
        en, m = self.camino('still')
        self.assertEqual(np.abs(en - en[0]).max(), 0)

    def test_siguiendo_va_con_ello_sin_rebotar(self):
        en, m = self.camino('follow')
        self.assertAlmostEqual(en[-1][0] - en[0][0], 2, delta=0.05)
        self.assertLess(np.ptp(en[:, 2]), 0.02)
        paso = np.diff(en[:, 0])
        self.assertLess(np.ptp(paso), 0.002, 'arranca o se frena en el corte')
        self.assertLess(np.linalg.norm(en[0] - [0, 0, 0.5]), np.linalg.norm(self.camino('still')[0][0] - [1, 0, 0.5]))

    def test_paneando_gira_en_el_lugar(self):
        for az in (0, 80):
            en, m = self.camino('pan', P.direccion(az, 5))
            self.assertEqual(np.abs(en - en[0]).max(), 0)
            np.testing.assert_allclose(np.einsum('nji,njk->nik', m, m), np.tile(np.eye(3), (61, 1, 1)), atol=1e-9)
        self.assertGreater(np.abs(self.camino('pan')[1] - self.camino('pan')[1][0]).max(), 0.2)

    def test_acercarse_termina_en_el_encuadre_y_alejarse_empieza_en_el(self):
        quieto = [caja([0, 0, 0.5], (0.3, 0.3, 1))] * len(self.FS)
        fijo = self.camino('still', regiones=quieto)[0][0]
        entra, sale = (self.camino('still', empuja=k, regiones=quieto)[0] for k in (0.3, -0.3))
        np.testing.assert_allclose(entra[-1], fijo, atol=1e-9)
        np.testing.assert_allclose(sale[0], fijo, atol=1e-9)
        for lejos in (entra[0], sale[-1]):
            self.assertAlmostEqual(np.linalg.norm(lejos - [0, 0, 0.5]) / np.linalg.norm(fijo - [0, 0, 0.5]), 1.3, delta=0.02)

    def test_suavizar_no_corre_lo_que_va_parejo(self):
        p = np.column_stack([np.arange(40) * 0.1, np.zeros(40), np.ones(40)])
        np.testing.assert_allclose(P.suavizar(p, 24), p, atol=1e-9)
        self.assertEqual(len(P.suavizar(p[:2], 24)), 2)

    def test_un_plano_de_un_solo_fotograma(self):
        en, m = P.camino([caja([0, 0, 0], (1, 1, 1))], [7], 7, 7, P.direccion(0, 0), 50, ANCHO, (0.1,) * 4, 24, 'follow', 0.2)
        self.assertEqual(len(en), 1)


class Corte(unittest.TestCase):
    C, F = np.zeros(3), np.array([0, -1.0, 0])

    def corte(self, az1, az2, k=1.0):
        a, b = (P.direccion(az, 5) * 3 for az in (az1, az2))
        return P.corte((a, self.C, 1.0), (b, self.C, k), P.lado(a, self.C, self.F), P.lado(b, self.C, self.F))

    def test_cruzar_la_linea(self):
        self.assertIn('cruza la línea', self.corte(40, -40))
        self.assertIsNone(self.corte(40, 85))
        self.assertIsNone(self.corte(40, -5), 'casi de frente no molesta')

    def test_casi_el_mismo_encuadre(self):
        self.assertIn('salto', self.corte(40, 50, 1.1))
        self.assertIsNone(self.corte(40, 50, 2.0))
        self.assertIsNone(self.corte(40, 75, 1.1))


class Revisar(unittest.TestCase):
    def revisar(self, *planos, **mas):
        return P.revisar(dict({'shots': list(planos)}, **mas), ['Brizna', 'Tapa'], ['Camara'], 1, 100, 24)

    def test_bueno(self):
        self.assertEqual(self.revisar({'from': 1, 'of': ['Brizna', 'Tapa'], 'size': 'wide', 'angle': 'scene', 'height': 12, 'push': 0.1},
                                      {'from': 40, 'camera': 'Camara'}, {'from': 70, 'of': 'Tapa', 'angle': -30, 'move': 'follow'}), ([], []))
        self.assertEqual(self.revisar(), ([], []))

    def test_errores(self):
        uno = {'from': 1, 'of': 'Brizna'}
        for texto, planos in (('empieza donde empieza la animación', [{'from': 5, 'of': 'Brizna'}]), ('van en orden', [uno, dict(uno, **{'from': 1})]),
                              ('la animación termina en 100', [uno, dict(uno, **{'from': 101})]), ('uno de los dos', [{'from': 1}]),
                              ('uno de los dos', [dict(uno, camera='Camara')]), ('no hay una cámara «Camra» (¿Camara?)', [{'from': 1, 'camera': 'Camra'}]),
                              ('va como está', [{'from': 1, 'camera': 'Camara', 'size': 'wide'}]), ('no existe el objeto «Brisna»', [{'from': 1, 'of': 'Brisna'}]),
                              ('(¿medium?)', [dict(uno, size='mediun')]), ('move es', [dict(uno, move='fly')]), ('angle es', [dict(uno, angle='left')]),
                              ('height es', [dict(uno, height=True)]), ('push va de', [dict(uno, push=3)]), ('un número entero', [dict(uno, **{'from': 1.5})]),
                              ('of es el nombre', [dict(uno, of=[3])]), ('falta «from»', [{'of': 'Brizna'}])):
            errores, _ = self.revisar(*planos)
            self.assertTrue(any(texto in e for e in errores), (texto, errores))

    def test_avisa_de_un_plano_que_no_se_llega_a_ver(self):
        self.assertIn('no se llega a ver', self.revisar({'from': 1, 'of': 'Tapa'}, {'from': 10, 'of': 'Tapa'})[1][0])
        self.assertIn('shots[1]', self.revisar({'from': 1, 'of': 'Tapa'}, {'from': 95, 'of': 'Tapa'})[1][0])

    def test_nada_raro_lo_rompe(self):
        for v in (None, [], 'x', {}, 5, True):
            P.revisar(v, [], [], 1, 10, 24)
            P.revisar({'shots': v}, [], [], 1, 10, 24)
            self.revisar(v)
            for k in P.PLANO:
                self.revisar(dict({'from': 1, 'of': 'Tapa'}, **{k: v}))


if __name__ == '__main__':
    unittest.main()

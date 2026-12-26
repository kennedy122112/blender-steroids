"""
Pruebas del sonido (addon/blender_steroids/sonido.py), sin Blender: que cada cosa suene en su instante, con el tono, el
lado y la fuerza que le tocan. Cuándo golpea y pisa cada cosa en una escena: tests/integration/personaje.py.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import sonido as S  # noqa: E402


def tono(y):
    """El centro del espectro, en Hz."""
    p = np.abs(np.fft.rfft(y)) ** 2
    return float((p * np.fft.rfftfreq(len(y), 1 / S.HZ)).sum() / p.sum())


def dura(y):
    """Cuánto tarda en quedar 20 dB más bajo, en s."""
    return np.nonzero(np.abs(y) > 0.1)[0][-1] / S.HZ


class Sonidos(unittest.TestCase):
    def test_todos_suenan_y_terminan_apagados(self):
        for m in S.MATERIALES:
            for t in (0.01, 0.3, 3):
                y = S.golpe(m, t, 0.5)
                self.assertTrue(np.isfinite(y).all())
                self.assertAlmostEqual(np.abs(y).max(), 1)
                self.assertLess(np.abs(y[-20:]).max(), 0.01, (m, t))
        for p in S.PISOS:
            self.assertAlmostEqual(np.abs(S.paso(p)).max(), 1)

    def test_lo_chico_suena_mas_agudo_y_lo_fuerte_mas_brillante(self):
        for m in ('metal', 'glass', 'ceramic', 'wood'):
            self.assertGreater(tono(S.golpe(m, 0.1)), 1.5 * tono(S.golpe(m, 0.3)), m)
        self.assertGreater(tono(S.golpe('metal', 0.3, 1)), 1.2 * tono(S.golpe('metal', 0.3, 0.1)))
        self.assertGreater(tono(S.golpe('wood', 0.3, tono=2)), 1.5 * tono(S.golpe('wood', 0.3)))

    def test_el_metal_queda_sonando_y_la_madera_no(self):
        self.assertGreater(dura(S.golpe('metal', 0.3)), 4 * dura(S.golpe('wood', 0.3)))
        self.assertLess(dura(S.golpe('metal', 0.3, dura=0.2)), 0.5 * dura(S.golpe('metal', 0.3)))

    def test_una_pisada_se_oye_en_un_portatil(self):
        for p in ('wood', 'stone'):
            y = np.abs(np.fft.rfft(S.paso(p))) ** 2
            f = np.fft.rfftfreq(len(S.paso(p)), 1 / S.HZ)
            self.assertGreater(y[f > 150].sum() / y.sum(), 0.6, p)
        self.assertFalse(np.array_equal(S.paso('wood', semilla=1)[:900], S.paso('wood', semilla=2)[:900]))

    def test_el_roce_sigue_la_rapidez(self):
        y = np.abs(S.roce('cloth', [0] * 12 + [1] * 12 + [0] * 12, 24, S.HZ * 3 // 2))
        self.assertLess(y[:S.HZ // 3].max(), 1e-9)
        self.assertGreater(y[S.HZ // 2:S.HZ].max(), 0.2)


class Mezcla(unittest.TestCase):
    P = {'sound': 'wood', 'object': 'X'}

    def test_cada_golpe_en_su_instante(self):
        y = S.pista(self.P, [(0.5, 1, 0.2, 0, 0), (1.25, 0.5, 0.2, 0, 0)], 2 * S.HZ)[0]
        self.assertEqual(np.abs(y[:S.HZ // 2]).max(), 0)
        self.assertGreater(np.abs(y[S.HZ // 2:S.HZ // 2 + 240]).max(), 0.5)
        uno, dos = np.abs(y[S.HZ // 2:S.HZ]).max(), np.abs(y[int(1.25 * S.HZ):]).max()
        self.assertAlmostEqual(20 * np.log10(dos / uno), S.nivel(0.5, 1), delta=0.5)

    def test_lo_que_esta_a_la_derecha_suena_a_la_derecha(self):
        for pan in (-0.8, 0.8):
            izq, der = np.abs(S.pista(self.P, [(0, 1, 0.2, pan, 0)], S.HZ)).max(1)
            self.assertGreater((der - izq) * pan, 0.5)
        np.testing.assert_allclose((S.lados(0.3) ** 2).sum(), 2)

    def test_nada_satura_y_el_punto_mas_alto_es_el_pedido(self):
        ps = [S.pista(dict(self.P, gain=20), [(0.1 * i, 1, 0.2, 0, 0) for i in range(8)], S.HZ) for _ in range(3)]
        for sala in S.SALAS:
            y = S.mezcla(ps, S.HZ, sala, 'room', pico=-3)
            self.assertAlmostEqual(20 * np.log10(np.abs(y).max()), -3, places=3)

    def test_el_eco_dura_mas_en_una_sala_grande(self):
        cola = lambda sala: np.abs(S.mezcla([S.pista(self.P, [(0, 1, 0.2, 0, 0)], 2 * S.HZ)], 2 * S.HZ, sala)[:, S.HZ // 2:S.HZ]).max()
        self.assertEqual(cola('none'), 0)
        self.assertGreater(cola('hall'), 5 * cola('small'))

    def test_el_mismo_spec_da_el_mismo_archivo_del_largo_pedido(self):
        with tempfile.TemporaryDirectory() as d:
            for n in 'ab':
                S.guardar(os.path.join(d, n), S.mezcla([], S.HZ // 2, 'room', 'wind'))
            a, b = (open(os.path.join(d, n), 'rb') for n in 'ab')
            with a, b:
                self.assertEqual(a.read(), b.read())
            with wave.open(os.path.join(d, 'a')) as w:
                self.assertEqual((w.getnchannels(), w.getframerate(), w.getsampwidth(), w.getnframes()), (2, S.HZ, 2, S.HZ // 2))


class Validar(unittest.TestCase):
    def errores(self, *pistas, **k):
        return S.revisar(dict(k, tracks=list(pistas)), ['Tapa', 'Brizna'])[0]

    def test_lo_que_esta_bien_pasa_callado(self):
        self.assertEqual(S.revisar({'room': 'hall', 'ambience': 'wind', 'level': -3, 'tracks': [
            {'object': 'Tapa', 'sound': 'metal', 'on': 'stone', 'size': 0.3, 'gain': -4}, {'object': 'Brizna', 'sound': 'step'},
            {'sound': 'wood', 'at': [3, [8.5, 0.4]]}]}, ['Tapa', 'Brizna']), ([], []))
        self.assertEqual(S.revisar({'ambience': 'room', 'tracks': []}, []), ([], []))

    def test_cada_error_se_dice(self):
        for p, texto in (({'object': 'Tapa', 'sound': 'metl'}, '¿metal?'), ({'object': 'Tapo', 'sound': 'metal'}, '¿Tapa?'),
                         ({'object': 'Tapa', 'sound': 'metal', 'on': 'agua'}, 'on:'), ({'sound': 'metal'}, 'at'),
                         ({'sound': 'cloth'}, 'object'), ({'object': 'Tapa', 'sound': 'air', 'at': [1]}, 'no lleva at'),
                         ({'object': 'Tapa'}, 'sound'), ({'object': 'Tapa', 'sound': 'metal', 'size': 0}, 'size'),
                         ({'sound': 'metal', 'at': []}, 'at es'), ({'sound': 'metal', 'at': [[1, 0]]}, 'at es'),
                         ({'object': 'Tapa', 'sound': 'metal', 'gain': 'alto'}, 'gain'), ('Tapa', 'tiene que ser un objeto')):
            e = self.errores(p)
            self.assertEqual(len(e), 1, (p, e))
            self.assertIn(texto, e[0])
        self.assertIn('vacío', self.errores()[0])
        self.assertIn('room', self.errores({'object': 'Tapa', 'sound': 'metal'}, room='catedral')[0])


if __name__ == '__main__':
    unittest.main()

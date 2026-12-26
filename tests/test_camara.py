"""
Pruebas de la cámara en mano (addon/blender_steroids/camara.py) y de lo nuevo de luz y cámara en la validación, sin
Blender. Cómo se ve: tests/integration/comandos.py, grupo luz.
Ejecutar: python -m unittest discover -s tests
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import camara as C  # noqa: E402
import validar as V  # noqa: E402


def giro(o, fps=24, n=2400):
    """El cabeceo en grados, fotograma a fotograma."""
    ws = C.ondas(C.opciones(o), 2.0, fps)['rotation_euler', 0]
    return [math.degrees(C.valor(ws, f)) for f in range(n)]


class Ondas(unittest.TestCase):
    def test_nunca_pasa_del_tope_ni_se_queda_quieta(self):
        for seed in range(20):
            ws = C.ondas(C.opciones({'seed': seed}), 2.0, 24)
            for eje, tope in enumerate(C.GIRO):
                self.assertLessEqual(sum(a for a, _, _ in ws['rotation_euler', eje]), math.radians(tope) + 1e-9)
            for eje, tope in enumerate(C.VIAJE):
                self.assertLessEqual(sum(a for a, _, _ in ws['location', eje]), 2.0 * tope + 1e-9)
            v = giro({'seed': seed})
            self.assertGreater(max(v) - min(v), 0.5)
            for i in range(0, 2400, 48):                     # dos segundos cualesquiera: siempre se mueve
                self.assertGreater(max(v[i:i + 48]) - min(v[i:i + 48]), 0.05)

    def test_es_suave(self):
        v = giro(True)
        self.assertLess(max(abs(a - b) for a, b in zip(v, v[1:])), 0.08)

    def test_no_se_repite(self):
        v = giro(True)
        for salto in range(100, 1200):
            self.assertGreater(max(abs(v[i] - v[i + salto]) for i in range(240)), 0.05)

    def test_misma_semilla_mismo_pulso(self):
        self.assertEqual(giro({'seed': 3}), giro({'seed': 3}))
        self.assertNotEqual(giro({'seed': 3}), giro({'seed': 4}))

    def test_en_segundos_da_igual_a_cuantos_fps(self):
        for a, b in zip(giro(True, 24)[::24], giro(True, 48, 4800)[::48]):
            self.assertAlmostEqual(a, b)

    def test_cantidad_velocidad_y_distancia(self):
        for a, b in zip(giro(True), giro(2)):
            self.assertAlmostEqual(2 * a, b)
        for a, b in zip(giro(True)[::2], giro({'speed': 2})):
            self.assertAlmostEqual(a, b)
        cerca, lejos = (C.ondas(C.opciones(True), d, 24)['location', 0][0][0] for d in (1, 10))
        self.assertAlmostEqual(cerca * 10, lejos)


class Opciones(unittest.TestCase):
    def test_formas_de_pedirla(self):
        for v in (None, False, 0, {'amount': 0}):
            self.assertIsNone(C.opciones(v))
        self.assertEqual(C.opciones(True), {'amount': 1.0, 'speed': 1.0, 'seed': 0})
        self.assertEqual(C.opciones(0.5)['amount'], 0.5)
        self.assertEqual(C.opciones({'seed': 7}), {'amount': 1.0, 'speed': 1.0, 'seed': 7})
        for v in ('mucho', -1, 11, {'speed': 0}, {'amount': True}, {'seed': 'a'}, [1]):
            with self.assertRaises(ValueError):
                C.opciones(v)


class Validar(unittest.TestCase):
    def mirar(self, spec):
        return V.revisar(spec, ['Cam'])

    def test_lo_que_vale(self):
        for escena in ({'motionBlur': True}, {'motionBlur': 0.25}, {'motionBlur': False}, {'exposure': -1, 'reflections': True},
                       {'world': {'hdri': 'studio', 'turn': 90, 'background': '#202020'}}, {'world': {'hdri': None}}):
            self.assertEqual(self.mirar({'scene': escena}), ([], []), escena)
        for o in ({'type': 'camera', 'handheld': {'amount': 1, 'seed': 2}}, {'type': 'camera', 'handheld': False},
                  {'type': 'light', 'light': 'area', 'size': 1, 'sizeY': 2, 'spread': 90}):
            self.assertEqual(self.mirar({'objects': [dict(o, name='X')]}), ([], []), o)

    def test_errores(self):
        for spec, dice in (({'scene': {'motionBlur': 180}}, 'obturador'), ({'scene': {'world': {'hdri': 'studoi'}}}, '¿studio?'),
                           ({'scene': {'world': {'hdri': 'no-hay.exr'}}}, 'no-hay.exr'),
                           ({'objects': [{'name': 'X', 'type': 'camera', 'handheld': 99}]}, 'amount')):
            errores, _ = self.mirar(spec)
            self.assertEqual(len(errores), 1, spec)
            self.assertIn(dice, errores[0])

    def test_avisos(self):
        for o, dice in (({'type': 'camera', 'handheld': {'amuont': 2}}, '¿amount?'), ({'type': 'cube', 'handheld': True}, 'handheld'),
                        ({'type': 'cube', 'origin': 'top'}, 'bottom')):
            errores, avisos = self.mirar({'objects': [dict(o, name='X')]})
            self.assertEqual(errores, [])
            self.assertEqual(len(avisos), 1, avisos)
            self.assertIn(dice, avisos[0])


if __name__ == '__main__':
    unittest.main()

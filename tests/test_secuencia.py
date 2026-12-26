"""
Pruebas de las cuentas de secuencia.py (animaciones que se cortan y retoman), sin Blender. Cortar de verdad y
seguir está en tests/integration/comandos.py, grupo secuencia.
Ejecutar: python -m unittest discover -s tests
"""
import os
import struct
import sys
import tempfile
import unittest
import zlib

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import secuencia as S  # noqa: E402


def png(alto=40, ancho=40):
    trozo = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return (b'\x89PNG\r\n\x1a\n' + trozo(b'IHDR', struct.pack('>IIBBBBB', ancho, alto, 8, 2, 0, 0, 0))
            + trozo(b'IDAT', zlib.compress(os.urandom(alto * (ancho * 3 + 1)))) + trozo(b'IEND', b''))


class Archivos(unittest.TestCase):
    def test_entero(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.png')
            self.assertFalse(S.entero(p))
            b = png()
            for datos, vale in ((b, True), (b[:-20], False), (b[:len(b) // 2], False), (b'', False), (b'\0' * len(b), False),
                                (b'\xff\xd8' + b'x' * 100 + b'\xff\xd9', True), (b'\xff\xd8' + b'x' * 100, False)):
                with open(p, 'wb') as f:
                    f.write(datos)
                self.assertEqual(S.entero(p), vale, len(datos))

    def test_registro(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'r.json')
            self.assertEqual(S._leer(p), {})
            S._escribir(p, {'done': [1]})
            S._escribir(p, {'done': [1, 2]})
            self.assertEqual((S._leer(p), os.listdir(d)), ({'done': [1, 2]}, ['r.json']))

    def test_programa(self):
        self.assertTrue(S.programa(os.getpid()))
        self.assertEqual((S.programa(None), S.programa(2 ** 22 + 12345)), ('', ''))


class Cuentas(unittest.TestCase):
    def test_repartir(self):
        self.assertEqual(S.repartir(list(range(1, 101))), [1, 51, 100])
        self.assertEqual((S.repartir([4, 7]), S.repartir([])), ([4, 7], []))

    def test_ritmo_no_cuenta_la_preparacion(self):
        self.assertEqual((S.ritmo([30, 2, 3, 2]), S.ritmo([5]), S.ritmo([])), (2, 5, 0))


class Sospechosos(unittest.TestCase):
    def pelicula(self, n=24, velocidad=4):
        """Un cuadro claro que cruza un fondo con textura, y un corte a otra toma en el 16."""
        fondo = np.random.default_rng(1).uniform(60, 110, (S.ALTO, S.ANCHO))
        out = []
        for i in range(n):
            v = fondo.copy() if i < 16 else 200 - fondo
            v[30:60, 5 + i * velocidad:35 + i * velocidad] = 230
            out.append((i + 1, v))
        return out

    def test_un_movimiento_y_un_corte_no_son_fallas(self):
        for v in (0, 1, 4):
            self.assertEqual(S.sospechosos(self.pelicula(velocidad=v)), {}, v)

    def test_encuentra_uno_suelto_dos_seguidos_y_uno_en_negro(self):
        p = self.pelicula()
        p[5] = (6, p[5][1] + 25)
        p[10], p[11] = (11, p[10][1] * 0.6), (12, p[11][1] * 0.6)
        p[20] = (21, np.zeros((S.ALTO, S.ANCHO)))
        r = S.sospechosos(p)
        self.assertEqual(list(r), [6, 11, 12, 21])
        self.assertIn('un solo color', r[21])

    def test_una_escena_lisa_no_se_queja(self):
        self.assertEqual(S.sospechosos([(i, np.full((4, 4), 90.0)) for i in range(5)]), {})
        self.assertEqual(S.sospechosos([]), {})


if __name__ == '__main__':
    unittest.main()

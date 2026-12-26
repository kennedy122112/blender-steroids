"""Lo de blender-cli que no necesita Blender."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'bin'))
import blender_cli  # noqa: E402


class InformeDeCierre(unittest.TestCase):
    def test_lee_el_que_anuncia_blender(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, 'mi escena.crash.txt')
            with open(ruta, 'w', encoding='utf-8') as f:
                f.write('# backtrace\nblender(foo)')
            self.assertIn('foo', blender_cli.informe_de_cierre('Blender 4.2.23 LTS\nWriting: %s\n' % ruta))

    def test_sin_informe(self):
        for salida in ('', 'Blender quit', 'Writing: /no/existe/x.crash.txt\n'):
            self.assertIsNone(blender_cli.informe_de_cierre(salida))


if __name__ == '__main__':
    unittest.main()

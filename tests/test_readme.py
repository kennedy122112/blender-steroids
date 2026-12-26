"""Los archivos que enlaza el README existen: una imagen rota no la avisa nadie."""
import os
import re
import unittest
from urllib.parse import unquote

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Readme(unittest.TestCase):
    def test_enlaces_locales(self):
        with open(os.path.join(REPO, 'README.md'), encoding='utf-8') as f:
            texto = f.read()
        enlaces = re.findall(r'(?:src|href)="([^"]+)"', texto) + re.findall(r'\]\(([^)\s]+)\)', texto)
        locales = {unquote(re.split('[?#]', e)[0]) for e in enlaces if not re.match(r'https?:|mailto:|#', e)}
        self.assertTrue(any(e.startswith('docs/imagenes/') for e in locales))
        self.assertEqual(sorted(e for e in locales if not os.path.exists(os.path.join(REPO, e))), [])

    def test_imagenes_usadas_y_ligeras(self):
        # se descargan con cada instalación: ni imágenes sueltas ni pesadas
        carpeta = os.path.join(REPO, 'docs', 'imagenes')
        with open(os.path.join(REPO, 'README.md'), encoding='utf-8') as f:
            texto = f.read()
        archivos = os.listdir(carpeta)
        self.assertEqual([a for a in archivos if 'docs/imagenes/' + a not in texto], [])
        self.assertLess(sum(os.path.getsize(os.path.join(carpeta, a)) for a in archivos), 3_000_000)


if __name__ == '__main__':
    unittest.main()

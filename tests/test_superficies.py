"""
Pruebas de los materiales con desgaste (addon/blender_steroids/superficies.py) y de su validación, sin Blender.
Cómo se ven y cómo se arman los nodos: tests/integration/comandos.py, grupo superficies.
Ejecutar: python -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import formato  # noqa: E402
import superficies as S  # noqa: E402
import validar as V  # noqa: E402


class Tono(unittest.TestCase):
    def test_con_el_color_de_siempre_da_el_de_siempre(self):
        for a, b in zip(S.tono('#b98a58', '#b98a58', '#74502c'), formato.color('#74502c')):
            self.assertAlmostEqual(a, b)

    def test_sigue_al_color_pedido_y_no_se_pasa(self):
        azul = S.tono('#3f6f8f', '#b98a58', '#74502c')
        self.assertTrue(all(0 < x < y for x, y in zip(azul[:3], formato.color('#3f6f8f'))))
        self.assertTrue(azul[2] > azul[1] > azul[0])
        for c in ('#ffffff', '#000000', '#ff0000'):
            for b in ('#000000', '#ffffff'):
                self.assertTrue(all(0 <= x <= 1 for x in S.tono(c, b, '#ffffff')))


class Validar(unittest.TestCase):
    def revisar(self, **m):
        return V.revisar({'materials': [dict({'name': 'M'}, **m)]})

    def test_buenos(self):
        for s in list(S.TIPOS) + [{'type': 'wood', 'wear': 0, 'scale': 2, 'grain': 'z', 'seed': -3}, None,
                                  {'type': 'paint', 'under': 'wood', 'edges': 2, 'dirt': 0}, {'type': 'metal', 'under': '#aa3322', 'edges': 1}]:
            self.assertEqual(self.revisar(surface=s), ([], []), s)
        self.assertEqual(set(S.TIPOS), set(S._HACER))

    def test_errores(self):
        for texto, m in (('«wod» (¿wood?)', {'surface': 'wod'}), ('falta «type»', {'surface': {'wear': 1}}),
                         ('wear tiene que ser un número desde 0', {'surface': {'type': 'wood', 'wear': -1}}),
                         ('scale tiene que ser', {'surface': {'type': 'wood', 'scale': 0}}),
                         ('seed tiene que ser un número, no', {'surface': {'type': 'wood', 'seed': 'a'}}),
                         ('edges tiene que ser un número desde 0', {'surface': {'type': 'paint', 'edges': -1}}),
                         ('under es metal, wood', {'surface': {'type': 'paint', 'under': 'mader'}}),
                         ('under es metal, wood', {'surface': {'type': 'paint', 'under': {}}}),
                         ('grain es x, y o z', {'surface': {'type': 'wood', 'grain': 'largo'}}),
                         ('objeto { … }', {'surface': 5}),
                         ('usa uno', {'surface': 'wood', 'pixels': {'rows': ['a'], 'palette': {'a': '#fff'}}})):
            errores, _ = self.revisar(**m)
            self.assertTrue(any(texto in e for e in errores), (texto, errores))

    def test_una_clave_de_mas_avisa(self):
        errores, avisos = self.revisar(surface={'type': 'wood', 'wer': 1})
        self.assertEqual(errores, [])
        self.assertTrue('¿wear?' in avisos[0], avisos)


if __name__ == '__main__':
    unittest.main()

"""
Pruebas de la revisión del spec antes de tocar la escena (addon/blender_steroids/validar.py), sin Blender.
Ejecutar: python -m unittest discover -s tests
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import dynamics  # noqa: E402
import formato  # noqa: E402
import validar as V  # noqa: E402

EJEMPLOS = os.path.join(os.path.dirname(__file__), '..', 'examples')


def caja(**k):
    return dict({'name': 'Caja', 'type': 'cube'}, **k)


def mueve(**m):
    return {'objects': [caja()], 'animation': [{'object': 'Caja', 'property': 'rotation', 'motion': m}]}


class Base(unittest.TestCase):
    def avisos(self, spec, *a, **k):
        errores, avisos = V.revisar(spec, *a, **k)
        self.assertEqual(errores, [])
        return avisos

    def errores(self, spec, *a, **k):
        return V.revisar(spec, *a, **k)[0]


class Claves(Base):
    def test_un_tipeo_en_cada_seccion_sugiere_la_correcta(self):
        for spec, donde, bien in (
                ({'animacion': []}, 'spec', 'animation'),
                ({'scene': {'resolucion': [1, 1]}}, 'scene', 'resolution'),
                ({'scene': {'world': {'strenght': 1}}}, 'scene.world', 'strength'),
                ({'materials': [{'name': 'Rojo', 'roughnes': 1}]}, 'material «Rojo»', 'roughness'),
                ({'materials': [{'name': 'R', 'pixels': {'rows': ['a'], 'palette': {}, 'repeet': 1}}]}, 'pixels', 'repeat'),
                ({'collections': [{'name': 'A', 'parnt': 'B'}]}, 'collections[0]', 'parent'),
                ({'sheet': {'heigth': 1}}, 'sheet', 'height'),
                ({'objects': [caja(sise=1)]}, '«Caja»', 'size'),
                ({'objects': [caja(), caja(name='T', attach={'to': 'Caja', 'ofset': 1})]}, '«T» attach', 'offset'),
                ({'objects': [caja()], 'animation': [{'object': 'Caja', 'keys': [], 'interpolacion': 'x'}]},
                 'animation[0] «Caja»', 'interpolation'),
                (mueve(kind='oscillate', frequency=1, amplitude=1, phasee=3), 'motion', 'phase')):
            w = self.avisos(spec)
            self.assertEqual(len(w), 1, spec)
            self.assertIn(donde, w[0])
            self.assertIn('¿%s?' % bien, w[0])

    def test_una_clave_de_otro_tipo_avisa(self):
        w = self.avisos({'objects': [caja(radius=3)]})
        self.assertEqual(len(w), 1)
        self.assertIn('«radius» no es una clave que se use en un cube', w[0])
        w = self.avisos(mueve(kind='pendulum', length=1, amplitude=2))
        self.assertIn('«amplitude» no es una clave que se use en pendulum', w[0])

    def test_actualizar_sin_type_acepta_las_de_cualquiera(self):
        self.assertEqual(self.avisos({'objects': [{'name': 'Luz', 'energy': 5}]}, ['Luz']), [])
        self.assertEqual(len(self.avisos({'objects': [{'name': 'Luz', 'enrgy': 5}]}, ['Luz'])), 1)

    def test_sin_parecida_no_inventa_y_las_privadas_no_cuentan(self):
        w = self.avisos({'zzzqqq': 1, '_baseDir': 'x', 'objects': [caja(_nota='para mí')]})
        self.assertEqual(len(w), 1)
        self.assertNotIn('¿', w[0])

    def test_los_ejemplos_pasan_limpios(self):
        for nombre in sorted(os.listdir(EJEMPLOS)):
            if nombre.endswith('.json'):
                with open(os.path.join(EJEMPLOS, nombre), encoding='utf-8') as f:
                    self.assertEqual(V.revisar(json.load(f), (), EJEMPLOS), ([], []), nombre)

    def test_las_listas_coinciden_con_el_resto_del_add_on(self):
        self.assertEqual(set(V.TIPOS) - formato.PRIMITIVES, {'text', 'light', 'camera', 'empty'})
        self.assertLessEqual(formato.PRIMITIVES, set(V.TIPOS))
        self.assertEqual(set(V.MOVIMIENTOS), set(dynamics.KINDS))
        # si un parámetro de forma no está en GEOM_KEYS, cambiarlo no rehace la malla
        forma = set().union(*[V.TIPOS[t] for t in formato.PRIMITIVES])
        self.assertEqual(forma, set(formato.GEOM_KEYS) - {'type', 'origin'})


class Errores(Base):
    def uno(self, spec, *textos, **k):
        e = self.errores(spec, **k)
        self.assertEqual(len(e), 1, e)
        for t in textos:
            self.assertIn(t, e[0])

    def test_referencias_que_no_existen(self):
        for k, v in (('parent', 'Cuerp'), ('lookAt', 'Cuerp'), ('attach', {'to': 'Cuerp'}),
                     ('modifiers', [{'type': 'boolean', 'object': 'Cuerp'}])):
            self.uno({'objects': [caja(**{k: v})]}, '«Caja»', 'no existe el objeto «Cuerp»', '¿Cuerpo?',
                     objetos=['Cuerpo'])
        self.uno({'objects': [{'name': 'C', 'type': 'camera', 'frame': ['X']}]}, '«C»', 'frame')

    def test_vale_lo_que_crea_el_mismo_spec_en_cualquier_orden(self):
        self.assertEqual(self.errores({'objects': [caja(parent='Base'), caja(name='Base')]}), [])

    def test_lo_que_borra_el_spec_ya_no_cuenta(self):
        self.uno({'delete': ['Base'], 'objects': [caja(parent='Base')]}, '«Base»', objetos=['Base'])

    def test_movimientos(self):
        self.uno(mueve(kind='oscillate', amplitude=1), 'animation[0] «Caja»', 'necesita frequency')
        self.uno(mueve(kind='oscillate', frequency=1), 'necesita amplitude')
        self.uno(mueve(kind='oscilate', frequency=1), 'motion kind')
        self.uno(mueve(kind='oscillate', frequency=30, amplitude=1), 'aliasing')
        self.uno(mueve(kind='follow', frequency=2, leader='Nadie'), 'leader', '«Nadie»')
        self.uno({'animation': [{'object': 'Caja', 'keys': []}]}, 'no existe el objeto «Caja»')
        self.uno({'objects': [caja()], 'animation': [{'object': 'Caja', 'keys': [{'frame': 1}]}]}, 'falta «value»')

    def test_los_fps_son_los_del_spec_o_los_de_la_escena(self):
        s = mueve(kind='oscillate', frequency=20, amplitude=1)
        self.uno(s, 'aliasing')
        self.assertEqual(self.errores(s, fps=60), [])
        self.assertEqual(self.errores(dict(s, scene={'fps': 60})), [])

    def test_forma_del_spec(self):
        self.uno({'objects': [{'type': 'cube'}]}, 'objects[0]', 'falta «name»')
        self.uno({'objects': [caja(type='cubo')]}, 'desconocido: cubo')
        self.uno({'objects': caja()}, 'objects', 'lista')
        self.uno({'objects': [caja(attach='Cabeza')]}, 'attach', 'Cabeza')
        self.uno({'materials': [{'color': '#fff'}]}, 'materials[0]', 'falta «name»')
        self.assertEqual(self.errores({'objects': None, 'animation': None, 'scene': None}), [])

    def test_imagenes_que_faltan(self):
        self.uno({'materials': [{'name': 'L', 'texture': 'no.png'}]}, 'material «L»', 'no.png')
        s = {'sheet': {'front': 'no.png'}, 'objects': [{'name': 'B', 'type': 'stroke'}]}
        self.uno(s, '«B»', 'no.png')
        self.assertEqual(self.errores(s, objetos=['B']), [])     # ya existe: su malla puede conservarse

    def test_se_juntan_todos_en_un_error(self):
        e = self.errores({'objects': [caja(parent='A'), {'type': 'cube'}], 'materials': [{}]})
        self.assertEqual(len(e), 3)
        with self.assertRaises(V.SpecInvalido) as c:
            V.exigir(e)
        self.assertIn('3 errores', str(c.exception))
        V.exigir([])


class Golpes(Base):
    def spec(self, *anim):
        return {'objects': [caja(), caja(name='Bola')], 'animation': [
            {'object': o, 'property': 'location', 'motion': m} for o, m in anim]}

    def test_knock_necesita_un_golpe_antes(self):
        cae, tiembla = ('Bola', {'kind': 'fall', 'height': 1}), ('Caja', {'kind': 'knock', 'leader': 'Bola', 'frequency': 3})
        self.assertEqual(self.avisos(self.spec(cae, tiembla)), [])
        for s in (self.spec(tiembla), self.spec(tiembla, cae)):
            self.assertIn('no golpea nada', V.revisar(s)[0][0])
        self.assertEqual(V.revisar({'objects': [caja()], 'animation': self.spec(tiembla)['animation']}, ['Bola'])[0], [])

    def test_los_parametros_se_revisan(self):
        for m in ({'kind': 'fall'}, {'kind': 'rock', 'initial': 90, 'radius': 1}, {'kind': 'snap', 'initial': 5, 'bounce': 2}):
            self.assertTrue(V.revisar(self.spec(('Bola', m)))[0], m)


if __name__ == '__main__':
    unittest.main()

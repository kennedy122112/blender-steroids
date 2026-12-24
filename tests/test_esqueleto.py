"""
Pruebas del esqueleto (addon/blender_steroids/esqueleto.py), sin Blender: los huesos que salen de las
articulaciones, los pesos de las piezas blandas, qué significa cada giro, las piernas, la caminata y la
revisión del spec.
Ejecutar: python -m unittest discover -s tests
"""
import copy
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import esqueleto as E  # noqa: E402
from validar import SpecInvalido  # noqa: E402

COLGANDO = {
    'hips': [0, 0, 0.5], 'neck': [0, 0, 0.85], 'head': [0, 0, 0.9], 'top': [0, 0, 1.2],
    'shoulder.L': [0.15, 0, 0.8], 'elbow.L': [0.2, 0, 0.62], 'wrist.L': [0.24, -0.02, 0.46], 'hand.L': [0.26, -0.03, 0.38],
    'hip.L': [0.08, 0, 0.48], 'knee.L': [0.08, -0.01, 0.28], 'ankle.L': [0.08, 0, 0.08], 'toe.L': [0.08, -0.13, 0.02]}
EN_T = dict(COLGANDO, **{'elbow.L': [0.33, 0, 0.8], 'wrist.L': [0.5, 0, 0.8], 'hand.L': [0.58, 0, 0.8]})


def esq(j=COLGANDO, extra=()):
    return E.Esqueleto(E.huesos(j, extra))


class Huesos(unittest.TestCase):
    def test_el_otro_lado_sale_por_simetria_y_el_padre_va_antes(self):
        lista = E.huesos(COLGANDO, [{'name': 'cola', 'parent': 'hips', 'head': [0, 0.1, 0.5], 'tail': [0, 0.3, 0.5]}])
        h = {x['name']: x for x in lista}
        self.assertEqual(len(lista), 6 + 6 + 6 + 1)
        np.testing.assert_allclose(h['shin.R']['head'], [-0.08, -0.01, 0.28])
        vistos = set()
        for x in lista:
            self.assertTrue(x['parent'] is None or x['parent'] in vistos, x['name'])
            vistos.add(x['name'])
        self.assertEqual([x['name'] for x in lista if x['name'] not in E.nombres_de(COLGANDO, [{'name': 'cola'}])], [])

    def test_la_simetria_es_respecto_de_la_cadera(self):
        j = {k: [v[0] + 2, v[1], v[2]] for k, v in COLGANDO.items()}
        h = {x['name']: x for x in E.huesos(j)}
        self.assertAlmostEqual(h['thigh.R']['head'][0], 2 - 0.08)

    def test_sin_brazos_y_sin_cuello(self):
        j = {k: v for k, v in COLGANDO.items() if k != 'head' and k.split('.')[0] not in E.BRAZO}
        n = [x['name'] for x in E.huesos(j)]
        self.assertNotIn('neck', n)
        self.assertFalse([x for x in n if 'arm' in x])
        self.assertEqual(sorted(n), sorted(E.nombres_de(j)))


class Pesos(unittest.TestCase):
    def setUp(self):
        h = esq().h
        self.brazo = [h['upper_arm.L'], h['forearm.L']]

    def tubo(self, pasos):
        a, b, c = self.brazo[0]['head'], self.brazo[0]['tail'], self.brazo[1]['tail']
        t = np.linspace(0, 1, pasos)[:, None]
        eje = np.vstack([a + (b - a) * t, b + (c - b) * t[1:]])
        return np.vstack([eje + d for d in ([0, 0.03, 0], [0, -0.03, 0])])

    def test_suman_uno_y_pasan_de_un_hueso_al_otro_sin_saltos(self):
        w, secas = E.pesos(self.tubo(20), self.brazo)
        self.assertEqual(secas, [])
        np.testing.assert_allclose(w.sum(axis=1), 1)
        fila = w[:39, 1]                                     # a lo largo del brazo, el antebrazo solo gana
        self.assertTrue((np.diff(fila) >= -1e-9).all())
        self.assertEqual((fila[0], fila[-1]), (0, 1))
        self.assertAlmostEqual(E.pesos([self.brazo[1]['head']], self.brazo)[0][0, 1], 0.5)

    def test_avisa_si_no_hay_puntos_donde_doblar(self):
        self.assertEqual(E.pesos(self.tubo(2)[[0, 2, 3, 5]], self.brazo)[1], ['forearm.L'])

    def test_un_solo_hueso(self):
        np.testing.assert_allclose(E.pesos([[0, 0, 0], [1, 1, 1]], self.brazo[:1])[0], 1)


class Giros(unittest.TestCase):
    def punta(self, e, hueso, **g):
        """Hacia dónde se movió la punta del hueso con ese giro."""
        return e.fk({hueso: e.local(hueso, g)})[hueso][2] - e.h[hueso]['tail']

    def test_adelante_es_adelante_en_cualquier_pose_y_lado(self):
        for j in (COLGANDO, EN_T):
            for h in ('upper_arm.L', 'upper_arm.R', 'forearm.L', 'thigh.L', 'thigh.R', 'spine', 'head'):
                self.assertLess(self.punta(esq(j), h, forward=30)[1], -0.01, h)

    def test_el_pie_sube_la_punta(self):
        for l in E.LADOS:
            self.assertGreater(self.punta(esq(), 'foot.' + l, forward=20)[2], 0.02)

    def test_side_abre_los_dos_brazos(self):
        self.assertGreater(self.punta(esq(), 'upper_arm.L', side=40)[0], 0.05)
        self.assertLess(self.punta(esq(), 'upper_arm.R', side=40)[0], -0.05)
        self.assertGreater(self.punta(esq(EN_T), 'upper_arm.L', side=40)[2], 0.05)     # desde la T, sube
        self.assertGreater(self.punta(esq(), 'head', side=20)[0], 0.02)               # el centro, a su izquierda

    def test_bend_dobla_como_se_dobla(self):
        self.assertLess(self.punta(esq(), 'forearm.L', bend=60)[1], -0.05)
        self.assertGreater(self.punta(esq(), 'shin.R', bend=60)[1], 0.05)

    def test_turn_mira_a_su_izquierda_y_abre_los_pies(self):
        e = esq()
        g = e.local('head', {'turn': 40})
        self.assertGreater((g @ E.ADELANTE)[0], 0.5)
        for l, s in (('L', 1), ('R', -1)):
            self.assertGreater((e.local('thigh.' + l, {'turn': 40}) @ E.ADELANTE)[0] * s, 0.5)

    def test_los_dos_lados_son_espejo(self):
        e, g = esq(), {'forward': 25, 'side': 30, 'turn': 15}
        m = np.diag([-1.0, 1, 1])
        for h in ('upper_arm', 'thigh', 'foot'):
            np.testing.assert_allclose(e.local(h + '.R', g), m @ e.local(h + '.L', g) @ m, atol=1e-12)


class Piernas(unittest.TestCase):
    def test_en_reposo_no_cambia_nada(self):
        e = esq()
        r, falta = e.pierna('L', np.eye(3), e.h['thigh.L']['head'], e.h['foot.L']['head'], np.eye(3))
        self.assertEqual(falta, 0)
        for g in r.values():
            np.testing.assert_allclose(g, np.eye(3), atol=1e-6)

    def test_agacharse_deja_los_pies_quietos_y_la_rodilla_va_adelante(self):
        e = esq()
        clip = {'name': 'x', 'keys': [{'frame': 1}, {'frame': 11, 'pose': {'hips': {'move': [0.02, 0.03, -0.12], 'forward': 15}}}]}
        fotos, avisos = E.clip_de_poses(e, clip, {})
        self.assertEqual((len(fotos), avisos), (11, []))
        for _, g, m in fotos:
            fk = e.fk(g, m)
            for l in E.LADOS:
                np.testing.assert_allclose(fk['foot.' + l][1], e.h['foot.' + l]['head'], atol=1e-9)
                np.testing.assert_allclose(fk['foot.' + l][0], np.eye(3), atol=1e-9)
        self.assertLess(fk['shin.L'][1][1], -0.05)

    def test_saltar_avisa_que_los_pies_no_llegan(self):
        clip = {'name': 'x', 'keys': [{'frame': 1}, {'frame': 3, 'pose': {'hips': {'move': [0, 0, 0.2]}}}]}
        self.assertIn('faltan', E.clip_de_poses(esq(), clip, {})[1][0])

    def test_una_pierna_que_la_pose_mueve_queda_libre_y_la_otra_plantada(self):
        e = esq()
        clip = {'name': 'x', 'keys': [{'frame': 1}, {'frame': 5, 'pose': {'thigh.R': {'forward': 60}, 'shin.R': {'bend': 50}}}]}
        fk = e.fk(*E.clip_de_poses(e, clip, {})[0][-1][1:])
        self.assertGreater(fk['foot.R'][1][2], 0.12)
        np.testing.assert_allclose(fk['foot.L'][1], e.h['foot.L']['head'], atol=1e-9)

    def test_sin_lado_son_los_dos_y_el_lado_manda(self):
        p = E._pose_completa(esq(), {'upper_arm.R': {'side': 5}, 'upper_arm': {'side': 80, 'forward': 1}})
        self.assertEqual(p, {'upper_arm.L': {'side': 80, 'forward': 1}, 'upper_arm.R': {'side': 5, 'forward': 1}})


class Caminata(unittest.TestCase):
    def medir(self, j=COLGANDO, **w):
        e = esq(j)
        suelas = {l: [e.h['foot.' + l]['head'] + d for d in ([0, 0.05, -0.08], [0, -0.16, -0.08], [0, -0.16, 0])] for l in E.LADOS}
        fotos, info = E.caminata(e, dict({'cycle': 20, 'cycles': 2}, **w), suelas)
        fks = [e.fk(g, m) for _, g, m in fotos]
        zs = [min(float((((s - e.h['foot.' + l]['head']) @ fk['foot.' + l][0].T) + fk['foot.' + l][1])[2])
                  for l in E.LADOS for s in np.array(suelas[l])) for fk in fks]
        return e, fotos, info, fks, zs

    def test_el_pie_de_apoyo_no_patina_ni_nada_atraviesa_el_piso(self):
        for w in ({}, {'direction': [1, 0]}, {'step': 0.2, 'turn': 12, 'sway': 0.03, 'lift': 0.0}):
            e, fotos, info, fks, zs = self.medir(**w)
            self.assertEqual(len(fotos), 41)
            self.assertGreater(min(zs), -1e-9)
            self.assertLess(max(zs), 1e-9)                   # siempre hay un pie en el piso
            for i in range(40):
                for l in set(info['_apoyo'][i]) & set(info['_apoyo'][i + 1]):
                    a, b = ((fk['foot.' + l][0] @ (info['_borde'][l] - e.h['foot.' + l]['head']) + fk['foot.' + l][1])
                            for fk in fks[i:i + 2])
                    np.testing.assert_allclose(a, b, atol=1e-9)

    def test_avanza_lo_que_dice_y_cierra_el_ciclo(self):
        _, fotos, info, fks, _ = self.medir(direction=[1, 0])
        np.testing.assert_allclose(fks[-1]['hips'][1] - fks[0]['hips'][1], [info['distance'], 0, 0], atol=1e-4)
        for n, g in fotos[0][1].items():
            np.testing.assert_allclose(g, fotos[20][1][n], atol=1e-9)

    def test_en_el_lugar(self):
        _, _, info, fks, _ = self.medir(travel=False)
        self.assertEqual(info['distance'], 0)
        np.testing.assert_allclose(fks[-1]['hips'][1], fks[0]['hips'][1], atol=1e-9)

    def test_las_rodillas_doblan_hacia_adelante_y_las_piernas_no_saltan(self):
        e, fotos, info, fks, _ = self.medir(travel=False)
        self.assertTrue(25 < info['kneeMax'] < 100, info)
        for fk in fks:
            for l in E.LADOS:
                cad, rod, tob = fk['thigh.' + l][1], fk['shin.' + l][1], fk['foot.' + l][1]
                eje = E.unidad(tob - cad)
                v = rod - cad
                self.assertLess((v - eje * (v @ eje))[1], 1e-6)
        z = np.array([fk['shin.L'][1] for fk in fks])
        self.assertLess(np.abs(np.diff(z, 2, axis=0)).max(), 0.03)       # sin tirones

    def test_los_brazos_van_al_reves_y_bajan_de_la_t(self):
        for j in (COLGANDO, EN_T):
            _, _, _, fks, _ = self.medir(j, travel=False)
            fk = fks[1]                                      # el pie izquierdo, adelante
            self.assertLess(fk['foot.L'][1][1], fk['foot.R'][1][1])
            self.assertGreater(fk['forearm.L'][1][1], fk['forearm.R'][1][1])
            self.assertLess(fk['hand.L'][1][2], 0.65)        # el brazo cuelga

    def test_un_paso_imposible_lo_dice(self):
        with self.assertRaisesRegex(SpecInvalido, 'demasiado largo'):
            self.medir(step=0.9)


class Revisar(unittest.TestCase):
    SPEC = {'joints': COLGANDO, 'parts': {'Cabeza': 'head', 'Brazo': ['upper_arm.L', 'forearm.L']},
            'poses': {'hola': {'upper_arm.R': {'side': 120}, 'forearm': {'bend': 20}}},
            'clips': [{'name': 'Saludo', 'keys': [{'frame': 1, 'pose': 'rest'}, {'frame': 9, 'pose': 'hola'}]},
                      {'name': 'Caminar', 'walk': {'cycle': 24}}], 'active': 'Caminar'}

    def revisar(self, cambia=None, objetos=('Cabeza', 'Brazo', 'Rotulo'), mallas=('Cabeza', 'Brazo')):
        s = copy.deepcopy(self.SPEC)
        if cambia:
            cambia(s)
        return E.revisar(s, objetos, mallas)

    def error(self, texto, cambia):
        errores, _ = self.revisar(cambia)
        self.assertTrue(any(texto in e for e in errores), errores)

    def test_uno_bueno_no_dice_nada(self):
        self.assertEqual(self.revisar(), ([], []))

    def test_errores(self):
        self.error('no existe el objeto «Cabza» (¿Cabeza?)', lambda s: s['parts'].update(Cabza='head'))
        self.error('no existe el hueso «haed» (¿head?)', lambda s: s['parts'].update(Cabeza='haed'))
        self.error('no nace de', lambda s: s['parts'].update(Brazo=['upper_arm.L', 'hand.L']))
        self.error('solo una malla', lambda s: s['parts'].update(Rotulo=['hips', 'spine']))
        self.error('no hay una pose «holaa» (¿hola?)', lambda s: s['clips'][0]['keys'][1].update(pose='holaa'))
        self.error('falta «hips»', lambda s: s['joints'].pop('hips'))
        self.error('a la pierna le faltan puntos', lambda s: s['joints'].pop('knee.L'))
        self.error('mide cero', lambda s: s['joints'].update({'knee.L': s['joints']['hip.L']}))
        self.error('va del lado +X', lambda s: [s['joints'].update({k: [-v[0], v[1], v[2]]})
                                               for k, v in list(s['joints'].items()) if k.endswith('.L')])
        self.error('uno de los dos', lambda s: s['clips'][1].update(keys=[]))
        self.error('al menos dos keys', lambda s: s['clips'][0]['keys'].pop())
        self.error('mismo fotograma', lambda s: s['clips'][0]['keys'][1].update(frame=1))
        self.error('no hay un clip «Correr»', lambda s: s.update(active='Correr'))
        self.error('move es solo para', lambda s: s['poses']['hola'].update(head={'move': [0, 0, 1]}))
        self.error('tiene que ser un punto', lambda s: s['joints'].update(neck=[0, 0]))
        self.error('tiene que ser 4 o más', lambda s: s['clips'][1]['walk'].update(cycle=2))
        self.error('ya hay un hueso', lambda s: s.update(extra=[
            {'name': 'head', 'parent': 'hips', 'head': [0, 0, 0], 'tail': [0, 0, 1]}]))
        self.error('objeto { … }', lambda s: s.update(joints=[]))

    def test_avisos(self):
        for texto, cambia in (('«foward» no es una clave que se use (¿forward?)', lambda s: s['poses']['hola'].update(head={'foward': 5})),
                              ('detrás de la línea', lambda s: s['joints'].update({'knee.L': [0.08, 0.05, 0.28]}))):
            errores, avisos = self.revisar(cambia)
            self.assertEqual(errores, [])
            self.assertTrue(any(texto in a for a in avisos), avisos)

    def test_nada_raro_lo_rompe(self):
        for v in (None, [], 'x', {}, 5):
            for k in self.SPEC:
                self.revisar(lambda s: s.update({k: v}))
            for k in ('hips', 'knee.L'):
                self.revisar(lambda s: s['joints'].update({k: v}))
            self.revisar(lambda s: s['parts'].update(Cabeza=v))
            self.revisar(lambda s: s['clips'][0].update(keys=v))
            self.revisar(lambda s: s['clips'][1].update(walk=v))
            self.revisar(lambda s: s['clips'].append(v))
            self.revisar(lambda s: s['poses'].update(hola=v))


if __name__ == '__main__':
    unittest.main()

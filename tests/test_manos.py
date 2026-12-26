"""
Pruebas de lo que las manos toman y dejan (manos.py), sin Blender.
Ejecutar: python -m unittest discover -s tests
"""
import copy
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids'))
import esqueleto as E  # noqa: E402
import manos as M  # noqa: E402
from validar import SpecInvalido  # noqa: E402

JOINTS = {'hips': [0, 0, 0.44], 'neck': [0, 0, 0.72], 'head': [0, 0, 0.77], 'top': [0, 0, 1.13], 'shoulder.L': [0.12, 0, 0.67],
          'elbow.L': [0.205, -0.001, 0.557], 'wrist.L': [0.268, -0.019, 0.425], 'hand.L': [0.29, -0.033, 0.34], 'hip.L': [0.077, 0, 0.42],
          'knee.L': [0.083, -0.006, 0.262], 'ankle.L': [0.085, 0, 0.1], 'toe.L': [0.085, -0.13, 0.03]}
CLIPS = [{'name': 'Caminar', 'walk': {'cycle': 24}}]
ESQ = E.Esqueleto(E.huesos(JOINTS))


def torno(nombre, perfil, en=(0, 0, 0), n=24):
    """Una cosa de torno, con su origen en el piso."""
    a = np.arange(n) * 2 * np.pi / n
    v = np.array([(r * np.cos(x), r * np.sin(x), z) for r, z in perfil for x in a]) + en
    t = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(perfil) - 1) for j in range(n)]
    t += [(i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(perfil) - 1) for j in range(n)]
    return M.Cosa(nombre, v, t, en)


def caja(nombre, en, medidas):
    x, y, z = np.array(medidas, float) / [2, 2, 1]
    v = np.array([(a * x, b * y, c * z) for a in (-1, 1) for b in (-1, 1) for c in (0, 1)]) + en
    t = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    return M.Cosa(nombre, v, t, en)


def lata(en=(0.9, -0.4, 0)):
    return torno('Lata', [(0, 0), (0.035, 0), (0.035, 0.12), (0, 0.12)], en)


def tapa(en=(0.9, -0.4, 0)):
    return torno('Tapa', [(0, 0), (0.15, 0), (0.08, 0.04), (0.012, 0.05), (0.012, 0.07), (0.024, 0.08), (0.024, 0.09), (0, 0.095)], en)


def balde(en=(1.8, -0.4, 0)):
    return torno('Balde', [(0, 0), (0.1, 0), (0.14, 0.23), (0.13, 0.23), (0.09, 0.02), (0, 0.02)], en)


def bola(centro, radios):
    u = np.random.default_rng(0).normal(size=(300, 3))
    return u / np.linalg.norm(u, axis=1)[:, None] * radios + centro


SUELA = {s: [(k * 0.03, -0.17, 0), (k * 0.14, -0.17, 0), (k * 0.03, 0.05, 0), (k * 0.14, 0.05, 0)] for s, k in (('L', 1), ('R', -1))}
CUERPO = M.Cuerpo(ESQ, {l: bola([k * 0.283, -0.028, 0.385], [0.0425, 0.0375, 0.05]) for l, k in (('L', 1), ('R', -1))}, 0.145, SUELA)


def toma(cosas, pasos, cuerpo=CUERPO):
    manos = M.Manos(cuerpo, M.Mundo(cosas), 24)
    fotos, info, avisos = E.secuencia(cuerpo.esq, {'name': 'T', 'sequence': pasos}, CLIPS, {}, cuerpo.suelas, 24, manos)
    return fotos, info, avisos, manos


def donde(fotos, cosa):
    """El origen de la cosa en cada fotograma, y su giro."""
    n = M.HUESO + cosa.nombre
    return np.array([m[n] + cosa.origen for _, _, m in fotos]), [g[n] @ cosa.giro for _, g, _ in fotos]


def toque(foto, ag, l, p, rumbo_giro, cuerpo=CUERPO):
    """Cuánto se aparta la mano de donde agarra."""
    _, giros, mueve = foto
    g, muneca = cuerpo.esq.fk(giros, mueve)['hand.' + l][:2]
    m = cuerpo.mano[l]
    toca = m['abajo'] + E.ARRIBA * ag['hondo'] if ag['grip'] == 'top' else m['palma']
    return float(np.linalg.norm(muneca + g @ cuerpo.cuelga[l].T @ toca - (p + rumbo_giro @ ag['giro'].T @ ag['contactos'][l])))


class Alturas(unittest.TestCase):
    def test_la_superficie_de_arriba_y_la_de_abajo(self):
        c = caja('C', (1, 2, 0.5), (0.4, 0.2, 0.3))
        x, y = np.array([1.0, 1.19, 1.21]), np.array([2.0, 2.09, 2.0])
        for arriba, z in ((True, 0.8), (False, 0.5)):
            np.testing.assert_allclose(M.alturas(c.v, c.t, x, y, arriba), [z, z, np.nan], atol=1e-9)
        self.assertTrue(np.isnan(M.alturas(c.v, c.t, x, y, True, 0.4)).all())

    def test_una_tapa_se_apoya_en_el_borde_y_no_en_el_fondo(self):
        m = M.Mundo([balde(), tapa()])
        baja, quien = m.posar(m.cosas['Tapa'].en(np.array([1.8, -0.4, 5.0]), np.eye(3)))
        self.assertEqual(quien, 'Balde')
        self.assertAlmostEqual(5 - baja, 0.23, delta=0.005)

    def test_sin_nada_debajo_va_al_piso(self):
        baja, quien = M.Mundo([lata()], piso=0.1).posar(lata((3, 3, 2)))
        self.assertIsNone(quien)
        self.assertAlmostEqual(baja, 1.9)

    def test_con_tope_no_mira_la_repisa_de_arriba(self):
        m = M.Mundo([caja('Mesa', (0, 0, 0), (1, 1, 0.4)), caja('Repisa', (0, 0, 1.5), (1, 1, 0.05))])
        c = lata((0, 0, 9))
        self.assertAlmostEqual(9 - m.posar(c)[0], 1.55)
        self.assertAlmostEqual(9 - m.posar(c, tope=1.2)[0], 0.4)


class Agarre(unittest.TestCase):
    def agarre(self, cosa, **pide):
        return M.agarre(CUERPO, cosa, np.eye(3), ['L', 'R'], pide)

    def test_cada_cosa_se_agarra_como_corresponde(self):
        for cosa, manos, tipo in ((lata(), 1, 'side'), (tapa(), 1, 'top'), (caja('C', (0, 0, 0), (0.24, 0.2, 0.2)), 2, 'side'),
                                  (caja('Moneda', (0, 0, 0), (0.05, 0.05, 0.02)), 1, 'top')):
            ag = self.agarre(cosa)
            self.assertEqual((len(ag['hands']), ag['grip']), (manos, tipo), cosa.nombre)

    def test_toca_la_superficie_del_lado_de_esa_mano(self):
        ag = self.agarre(caja('C', (5, 1, 0), (0.24, 0.2, 0.2)))
        self.assertAlmostEqual(ag['contactos']['L'][0], 0.12, places=6)
        self.assertAlmostEqual(ag['contactos']['R'][0], -0.12, places=6)

    def test_lo_que_se_pide_manda(self):
        self.assertEqual(self.agarre(lata(), hand='L', grip='top')['grip'], 'top')
        ag = self.agarre(tapa(), hand='both')
        self.assertEqual((ag['hands'], ag['grip']), (['L', 'R'], 'side'))
        ag = self.agarre(lata(), hand='L', handle=[0, 0, 0.3])
        self.assertEqual(ag['grip'], 'top')
        self.assertGreater(ag['contactos']['L'][2], 0.29)


class Brazo(unittest.TestCase):
    def test_la_mano_llega_justo_donde_agarra(self):
        for tipo in M.AGARRES:
            for l, s in (('L', 1), ('R', -1)):
                ag = {'grip': tipo, 'hondo': 0.02, 'contactos': {l: np.zeros(3)}, 'giro': np.eye(3)}
                for h in (0, 70, 200):
                    r = E.giro(E.ARRIBA, h)
                    punto = r @ np.array([s * 0.14, -0.2, 0.5])
                    giros, falta = CUERPO.alcanzar(l, r, r @ CUERPO.hombro(l), punto, r, ag)
                    self.assertEqual(falta, 0)
                    foto = 1, dict(giros, root=r), {}
                    self.assertLess(toque(foto, ag, l, punto, np.eye(3)), 1e-6)

    def test_si_no_llega_lo_dice(self):
        ag = {'grip': 'side', 'hondo': 0.0}
        self.assertGreater(CUERPO.alcanzar('L', np.eye(3), CUERPO.hombro('L'), np.array([0.1, -0.9, 0.6]), np.eye(3), ag)[1], 0.4)

    def test_agachado_los_pies_no_se_mueven_y_el_cuerpo_baja(self):
        for p, q in ((0, 0), (0.5, 0.2), (1, 1)):
            fk = ESQ.fk(*CUERPO.agachado(p, q))
            for l in E.LADOS:
                np.testing.assert_allclose(fk['foot.' + l][1], ESQ.h['foot.' + l]['head'], atol=1e-6)
                np.testing.assert_allclose(fk['foot.' + l][0], np.eye(3), atol=1e-6)
        self.assertLess(fk['chest'][1][2], 0.35)


class Toma(unittest.TestCase):
    PASOS = [{'clip': 'Caminar', 'to': 'Tapa'}, {'take': 'Tapa'}, {'clip': 'Caminar', 'to': 'Balde'}, {'put': 'Tapa', 'at': 'Balde'},
             {'clip': 'Caminar', 'cycles': 1, 'direction': [0, 1]}]

    @classmethod
    def setUpClass(cls):
        cls.tapa = tapa()
        cls.fotos, cls.info, cls.avisos, cls.manos = toma([cls.tapa, balde()], cls.PASOS)
        cls.ag = cls.manos.hechos[0]
        cls.p, cls.g = donde(cls.fotos, cls.tapa)

    def test_camina_hasta_alli_y_no_se_queja(self):
        self.assertEqual(self.avisos, [])
        self.assertEqual([p['clip'] for p in self.info['steps']], ['Caminar', 'take Tapa', 'Caminar', 'put Tapa', 'Caminar'])
        self.assertEqual(self.info['steps'][1]['takeFrame'], self.ag['toma'])

    def test_hasta_que_la_toma_y_desde_que_la_deja_no_se_mueve(self):
        a, b = self.ag['toma'] - 1, self.ag['llega'] - 1
        np.testing.assert_allclose(self.p[:a + 1], np.tile(self.tapa.origen, (a + 1, 1)), atol=1e-9)
        np.testing.assert_allclose(self.p[b:], np.tile(self.p[b], (len(self.p) - b, 1)), atol=1e-9)
        np.testing.assert_allclose(self.p[-1], [1.8, -0.4, 0.23], atol=0.006)

    def test_la_mano_no_la_suelta_en_todo_el_camino(self):
        for f in range(self.ag['toma'], self.ag['suelta'] + 1):
            self.assertLess(toque(self.fotos[f - 1], self.ag, 'R', self.p[f - 1], self.g[f - 1]), 1e-4, f)

    def test_va_siempre_derecha_y_sin_saltos(self):
        self.assertTrue(all(abs(g[2, 2] - 1) < 1e-9 for g in self.g))
        self.assertLess(np.linalg.norm(np.diff(self.p, axis=0), axis=1).max(), 0.06)
        mano = np.array([ESQ.fk(g, m)['hand.R'][1] for _, g, m in self.fotos])
        self.assertLess(np.linalg.norm(np.diff(mano, axis=0), axis=1).max(), 0.09)

    def test_los_pies_no_pisan_lo_que_va_a_tomar(self):
        for f in range(1, self.ag['toma']):
            _, giros, mueve = self.fotos[f - 1]
            fk = ESQ.fk(giros, mueve)
            for l in E.LADOS:
                s = fk['foot.' + l][1] + (np.array(SUELA[l]) - ESQ.h['foot.' + l]['head']) @ fk['foot.' + l][0].T
                self.assertGreater(np.linalg.norm((s - self.tapa.origen)[:, :2], axis=1).min(), 0.15, f)

    def test_repetir_da_lo_mismo_y_no_cambia_el_mundo(self):
        mundo = M.Mundo([tapa(), balde()])
        for _ in range(2):
            m = M.Manos(CUERPO, mundo, 24)
            f, *_ = E.secuencia(ESQ, {'sequence': self.PASOS}, CLIPS, {}, SUELA, 24, m)
            np.testing.assert_allclose(donde(f, self.tapa)[0], self.p, atol=1e-9)


class Casos(unittest.TestCase):
    def test_las_dos_manos_y_sobre_una_mesa(self):
        c, mesa = caja('Caja', (0.2, -0.9, 0), (0.24, 0.18, 0.16)), caja('Mesa', (1.2, -0.9, 0), (0.5, 0.5, 0.36))
        fotos, info, avisos, manos = toma([c, mesa], [{'clip': 'Caminar', 'to': 'Caja'}, {'take': 'Caja'}, {'clip': 'Caminar', 'to': 'Mesa'},
                                                      {'put': 'Caja', 'at': 'Mesa'}])
        ag, (p, g) = manos.hechos[0], donde(fotos, c)
        self.assertEqual((avisos, ag['hands']), ([], ['L', 'R']))
        for f in range(ag['toma'], ag['suelta'] + 1):
            for l in E.LADOS:
                self.assertLess(toque(fotos[f - 1], ag, l, p[f - 1], g[f - 1]), 1e-4, (f, l))
        fin = c.en(p[-1], g[-1]).v
        self.assertAlmostEqual(fin[:, 2].min(), 0.36, places=6)
        self.assertTrue((np.abs(fin[:, :2] - [1.2, -0.9]) <= 0.2501).all(), 'asoma del borde')

    def test_una_cosa_en_cada_mano_y_tomar_dos_veces_la_misma(self):
        a, b = lata((0.1, -0.5, 0)), caja('Taco', (-0.15, -0.5, 0), (0.06, 0.06, 0.1))
        fotos, info, avisos, manos = toma([a, b], [{'take': 'Lata'}, {'take': 'Taco'}, {'put': 'Lata'}, {'put': 'Taco'}, {'take': 'Lata', 'hand': 'L'}])
        self.assertEqual([h['hands'] for h in manos.hechos], [['R'], ['L'], ['L']])
        p, _ = donde(fotos, a)
        self.assertAlmostEqual(p[manos.hechos[0]['suelta']][2], 0, places=6)
        self.assertGreater(p[-1][2], 0.3)

    def test_una_persona_con_los_brazos_en_t(self):
        j = {'hips': [0, 0, 0.95], 'neck': [0, 0, 1.45], 'head': [0, 0, 1.53], 'top': [0, 0, 1.75], 'shoulder.L': [0.19, 0, 1.4],
             'elbow.L': [0.47, 0.01, 1.4], 'wrist.L': [0.73, 0, 1.4], 'hand.L': [0.9, 0, 1.4], 'hip.L': [0.1, 0, 0.92],
             'knee.L': [0.1, -0.01, 0.5], 'ankle.L': [0.1, 0, 0.09], 'toe.L': [0.1, -0.17, 0.02]}
        suela = {s: [(k * 0.05, -0.18, 0), (k * 0.15, -0.18, 0), (k * 0.05, 0.07, 0), (k * 0.15, 0.07, 0)] for s, k in (('L', 1), ('R', -1))}
        cuerpo = M.Cuerpo(E.Esqueleto(E.huesos(j)), None, 0.13, suela)
        c, mesa = caja('Caja', (0.5, -2, 0), (0.4, 0.3, 0.3)), caja('Mesa', (2.5, -2, 0), (1.2, 0.7, 0.75))
        fotos, _, avisos, manos = toma([c, mesa, lata((2.2, -1.8, 0.75))], [
            {'clip': 'Caminar', 'to': 'Caja'}, {'take': 'Caja'}, {'clip': 'Caminar', 'to': 'Mesa'}, {'put': 'Caja', 'at': [2.7, -1.8]},
            {'clip': 'Caminar', 'to': 'Lata'}, {'take': 'Lata'}], cuerpo)
        self.assertEqual((avisos, [h['hands'] for h in manos.hechos]), ([], [['L', 'R'], ['R']]))
        ag, (p, g) = manos.hechos[0], donde(fotos, c)
        for f in range(ag['toma'], ag['suelta'] + 1):
            for l in E.LADOS:
                self.assertLess(toque(fotos[f - 1], ag, l, p[f - 1], g[f - 1], cuerpo), 1e-3, (f, l))
        self.assertAlmostEqual(p[-1][2], 0.75, places=6)
        # con la palma hacia adentro: el pulgar no queda para abajo ni la mano al revés
        _, giros, mueve = fotos[ag['arriba']]
        palma = cuerpo.esq.fk(giros, mueve)['hand.L'][0] @ [0, 0, -1]         # en T, la palma mira al piso
        self.assertGreater(palma @ E.unidad(p[ag['arriba']] + [0, 0, 0.15] - cuerpo.esq.fk(giros, mueve)['hand.L'][1]), 0.5)

    def test_lo_que_no_se_puede_se_explica(self):
        for texto, cosas, pasos in (('"to": "Lata"', [lata((3, 0, 0))], [{'take': 'Lata'}]),
                                    ('ni agachándose llega', [lata((0.5, 0, 1.6))], [{'clip': 'Caminar', 'to': 'Lata'}, {'take': 'Lata'}]),
                                    ('necesita las dos manos', [lata((0.1, -0.5, 0)), caja('Caja', (-0.2, -0.5, 0), (0.24, 0.2, 0.2))],
                                     [{'take': 'Lata'}, {'take': 'Caja'}])):
            with self.assertRaises(SpecInvalido) as e:
                toma(cosas, pasos)
            self.assertIn(texto, str(e.exception))

    def test_to_lleva_a_un_punto(self):
        for meta in ([1.0, -0.6], [-0.4, 0.8]):
            _, info, avisos, _ = toma([], [{'clip': 'Caminar', 'to': meta}])
            np.testing.assert_allclose(info['steps'][0]['position'], meta, atol=2e-3)
        self.assertIn('ya está', toma([], [{'pose': 'reposo'}, {'clip': 'Caminar', 'to': [0, 0.01]}])[2][0])


class Revisar(unittest.TestCase):
    SPEC = {'joints': JOINTS, 'parts': {'Cabeza': 'head'}, 'poses': {'hola': {'upper_arm.L': {'side': 60}}},
            'clips': CLIPS + [{'name': 'Hola', 'keys': [{'frame': 1}, {'frame': 9, 'pose': 'hola'}]}]}

    def revisar(self, pasos, joints=None):
        s = copy.deepcopy(self.SPEC)
        s['clips'].append({'name': 'T', 'sequence': pasos})
        if joints:
            s['joints'] = joints
        return E.revisar(s, ['Cabeza', 'Lata', 'Mesa'], ['Cabeza'])

    def test_bueno(self):
        self.assertEqual(self.revisar([{'clip': 'Caminar', 'to': 'Lata'}, {'take': 'Lata', 'hand': 'R', 'handle': [0, 0, 1]}, 'Hola',
                                       {'put': 'Lata', 'at': [1, 2]}, {'take': 'Lata'}, {'put': 'Lata', 'at': 'Mesa'}]), ([], []))

    def test_errores(self):
        for texto, pasos in (('no lleva «Lata»', [{'put': 'Lata'}]), ('ya lleva «Lata»', [{'take': 'Lata'}, {'take': 'Lata'}]),
                             ('no existe el objeto «Lta» (¿Lata?)', [{'take': 'Lta'}]), ('pieza del personaje', [{'take': 'Cabeza'}]),
                             ('hand es "L" o "R" o "both"', [{'take': 'Lata', 'hand': 'left'}]), ('grip es', [{'take': 'Lata', 'grip': 1}]),
                             ('va con una mano', [{'take': 'Lata', 'hand': 'both', 'handle': [0, 0, 0]}]),
                             ('esa mano ya lleva', [{'take': 'Lata', 'hand': 'L'}, {'take': 'Mesa', 'hand': 'L'}]),
                             ('uno solo', [{'take': 'Lata', 'put': 'Lata'}]), ('at va en un paso de put', [{'take': 'Lata', 'at': [0, 0]}]),
                             ('hand va en un paso de take', [{'clip': 'Caminar', 'hand': 'L'}]), ('to es para clips', [{'clip': 'Hola', 'to': 'Lata'}]),
                             ('sobra direction', [{'clip': 'Caminar', 'to': 'Lata', 'direction': [1, 0]}]),
                             ('es el nombre de un objeto, [x, y]', [{'take': 'Lata'}, {'put': 'Lata', 'at': 5}]),
                             ('no puede ser ella misma', [{'take': 'Lata'}, {'put': 'Lata', 'at': 'Lata'}])):
            errores, _ = self.revisar(pasos)
            self.assertTrue(any(texto in e for e in errores), (texto, errores))
        sin_brazos = {k: v for k, v in JOINTS.items() if k.split('.')[0] not in E.BRAZO}
        self.assertTrue(any('hacen falta brazos' in e for e in self.revisar([{'take': 'Lata'}], sin_brazos)[0]))

    def test_avisa_si_un_clip_mueve_la_mano_ocupada(self):
        self.assertIn('no se va a ver', self.revisar([{'take': 'Lata', 'hand': 'L'}, 'Hola'])[1][0])
        self.assertEqual(self.revisar([{'take': 'Lata', 'hand': 'R'}, 'Hola'])[1], [])

    def test_nada_raro_lo_rompe(self):
        for v in (None, [], 'x', {}, 5, True):
            for k in ('take', 'put'):
                self.revisar([{k: v}])
            for k in ('hand', 'grip', 'handle', 'carry', 'direction'):
                self.revisar([{'take': 'Lata', k: v}])
            self.revisar([{'take': 'Lata'}, {'put': 'Lata', 'at': v}])
            self.revisar([{'clip': 'Caminar', 'to': v}])


if __name__ == '__main__':
    unittest.main()

"""
Pruebas del motor de movimiento (addon/blender_steroids/dynamics.py), sin Blender ni NumPy:

    python -m unittest discover -s tests -v
"""
import importlib.util
import math
import os
import unittest

_RUTA = os.path.join(os.path.dirname(__file__), '..', 'addon', 'blender_steroids', 'dynamics.py')
_spec = importlib.util.spec_from_file_location('dynamics', _RUTA)
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)


def tiempos(seg, fps=24):
    return [i / fps for i in range(int(round(seg * fps)) + 1)]


class Integrador(unittest.TestCase):
    def test_estado_quieto(self):
        ys = D.integrate(lambda t, y: [0.0], [3.5], tiempos(2), 0.01)
        self.assertTrue(all(abs(y[0] - 3.5) < 1e-15 for y in ys))

    def test_exponencial(self):
        ys = D.integrate(lambda t, y: [-0.7 * y[0]], [2.0], tiempos(3), 0.01)
        t = tiempos(3)
        self.assertLess(max(abs(y[0] - 2.0 * math.exp(-0.7 * ti)) for y, ti in zip(ys, t)), 1e-9)

    def test_orden_cuatro(self):
        # al dividir el paso por 2 el error cae ~16 veces
        def err(h):
            ys = D.integrate(lambda t, y: [y[1], -y[0]], [1.0, 0.0], [0.0, 5.0], h)
            return abs(ys[-1][0] - math.cos(5.0))
        r = err(0.1) / err(0.05)
        self.assertGreater(r, 12)
        self.assertLess(r, 20)


class Modelos(unittest.TestCase):
    def test_oscilar(self):
        m = {'kind': 'oscillate', 'frequency': 2, 'amplitude': 25, 'phase': 90}
        v, info = D.simulate(m, tiempos(1, 48))
        self.assertAlmostEqual(v[0], 25, places=9)               # fase 90°: arranca arriba
        self.assertAlmostEqual(v[12], -25, places=9)             # medio ciclo después (1/4 s)
        self.assertEqual(info['mode'], 'kinematic')
        self.assertEqual(info['frames'], 49)

    def test_resorte_vs_exacto(self):
        m = {'kind': 'spring', 'mass': 1.0, 'stiffness': 20.0, 'damping': 0.5, 'initial': 0.15}
        t = tiempos(4, 30)
        v, info = D.simulate(m, t)
        self.assertEqual(info['mode'], 'ode_simulated')
        self.assertLess(max(abs(a - D.spring_exact(m, ti)) for a, ti in zip(v, t)), 1e-7)
        self.assertLess(abs(v[-1]), 0.05)                        # se va asentando

    def test_resorte_por_frecuencia(self):
        m = {'kind': 'spring', 'frequency': 1.5, 'dampingRatio': 0.2, 'initial': 10}
        t = tiempos(3, 60)
        v, _ = D.simulate(m, t)
        self.assertLess(max(abs(a - D.spring_exact(m, ti)) for a, ti in zip(v, t)), 1e-6)
        self.assertAlmostEqual(D.natural_frequency(m), 1.5)

    def test_sin_amortiguar_conserva_energia(self):
        m = {'kind': 'spring', 'mass': 2.0, 'stiffness': 50.0, 'initial': 0.3}
        ys = D.integrate(lambda t, y: [y[1], -25.0 * y[0]], [0.3, 0.0], tiempos(20, 24), 1 / 480)
        e = [0.5 * 2.0 * y[1] ** 2 + 0.5 * 50.0 * y[0] ** 2 for y in ys]
        self.assertLess(abs(e[-1] - e[0]) / e[0], 1e-4)

    def test_pendulo_periodo(self):
        # ángulo chico: T = 2π√(L/g); ángulo grande (60°): ~7 % más largo
        for ang, factor in ((2, 1.0), (60, 1.0732)):
            m = {'kind': 'pendulum', 'length': 1.0, 'initial': ang}
            t = [i / 1000 for i in range(4001)]
            v, _ = D.simulate(m, t)
            cruces = [t[i] for i in range(1, len(v)) if v[i - 1] > 0 >= v[i]]
            T = 2 * math.pi * math.sqrt(1 / 9.81) * factor
            self.assertAlmostEqual(cruces[1] - cruces[0], T, delta=0.004)

    def test_follow_se_inclina_y_vuelve(self):
        t = tiempos(4, 60)
        a = [3.0 if ti < 0.5 else 0.0 for ti in t]               # el guía arranca y luego va parejo
        v, info = D.simulate({'kind': 'follow', 'frequency': 2, 'dampingRatio': 0.3, 'gain': 5}, t, a)
        self.assertLess(min(v), -0.5)                            # se inclina hacia atrás
        self.assertLess(abs(v[-1]), 0.05)                        # y se asienta

    def test_aliasing(self):
        self.assertIsNotNone(D.aliasing(15, 24)[0])              # 1.6 fotogramas por ciclo: error
        self.assertIsNotNone(D.aliasing(8, 24)[1])               # 3: aviso
        self.assertEqual(D.aliasing(2, 24), (None, None))

    def test_entradas_invalidas(self):
        malos = [{'kind': 'volar'}, {'kind': 'oscillate', 'amplitude': 1},
                 {'kind': 'spring', 'mass': 0, 'stiffness': 1}, {'kind': 'spring', 'stiffness': -1},
                 {'kind': 'pendulum', 'length': float('nan')}, {'kind': 'follow', 'frequency': 2},
                 {'kind': 'oscillate', 'frequency': 1, 'amplitude': 90, 'maxAbs': 45}]
        for m in malos:
            with self.assertRaises(ValueError):
                D.simulate(m, tiempos(1))
        with self.assertRaises(ValueError):
            D.simulate({'kind': 'oscillate', 'frequency': 1, 'amplitude': 1}, [0.0] * (D.MAX_FRAMES + 1))




class Ruido(unittest.TestCase):
    def test_amplitud_y_semilla(self):
        t = tiempos(5, 30)
        a, _ = D.simulate({'kind': 'noise', 'frequency': 1.5, 'amplitude': 7, 'seed': 3}, t)
        b, _ = D.simulate({'kind': 'noise', 'frequency': 1.5, 'amplitude': 7, 'seed': 3}, t)
        c, info = D.simulate({'kind': 'noise', 'frequency': 1.5, 'amplitude': 7, 'seed': 4}, t)
        self.assertEqual(a, b)                                   # repetible
        self.assertNotEqual(a, c)
        self.assertAlmostEqual(max(abs(x) for x in a), 7, places=9)
        self.assertEqual(info['mode'], 'kinematic')

    def test_suave(self):
        # ningún salto entre fotogramas mayor que lo que permite su componente más rápida (2f)
        t = tiempos(5, 60)
        v, _ = D.simulate({'kind': 'noise', 'frequency': 1, 'amplitude': 1}, t)
        salto = max(abs(b - a) for a, b in zip(v, v[1:]))
        self.assertLess(salto, 2 * math.pi * 2 * 1 / 60 * 1.5)
        self.assertAlmostEqual(D.natural_frequency({'kind': 'noise', 'frequency': 1}), 2)


class Robustez(unittest.TestCase):
    """Hallazgos de la auditoría BS-REVIEW-005 (R5, R6)."""

    def test_tiempos_invalidos(self):
        m = {'kind': 'spring', 'frequency': 1, 'initial': 1}
        for malos in ([0, 0.1, 0.05], [0, 0.1, 0.1], [0, float('nan'), 0.2], [0, float('inf')], []):
            with self.assertRaises(ValueError):
                D.simulate(m, malos)

    def test_resorte_rigido_estable(self):
        # 300 Hz con el paso por defecto (1/480 s) es inestable para RK4: el paso se ajusta solo
        m = {'kind': 'spring', 'frequency': 300, 'dampingRatio': 0.05, 'initial': 1}
        t = tiempos(0.5, 24)
        v, info = D.simulate(m, t)
        self.assertLess(max(abs(x) for x in v), 1.0 + 1e-9)
        self.assertLess(max(abs(a - D.spring_exact(m, ti)) for a, ti in zip(v, t)), 1e-6)
        self.assertGreater(info['substeps'], 0)

    def test_tope_de_subpasos(self):
        with self.assertRaises(ValueError):
            D.simulate({'kind': 'spring', 'frequency': 1, 'initial': 1, 'step': 1e-7}, tiempos(60, 24))

    def test_follow_igual_y_lineal(self):
        import time
        t = tiempos(100, 24)                                     # 2401 fotogramas
        a = [math.sin(3 * x) + 0.3 * math.sin(11 * x) for x in t]
        m = {'kind': 'follow', 'frequency': 3, 'dampingRatio': 0.3, 'gain': 2}
        t0 = time.perf_counter()
        v, info = D.simulate(m, t, a)
        dt = time.perf_counter() - t0
        self.assertLess(dt, 2.0)                                 # antes: 8 s (búsqueda lineal)
        # referencia: la misma ecuación con la aceleración interpolada por búsqueda lineal
        w, z = 2 * math.pi * 3, 0.3

        def acel(tt):
            for i in range(1, len(t)):
                if tt <= t[i]:
                    u = (tt - t[i - 1]) / (t[i] - t[i - 1])
                    return a[i - 1] * (1 - u) + a[i] * u
            return a[-1]
        ref = D.integrate(lambda tt, y: [y[1], -w * w * 2 * acel(tt) - 2 * z * w * y[1] - w * w * y[0]],
                          [0.0, 0.0], t[:241], info['step'])
        self.assertLess(max(abs(x - r[0]) for x, r in zip(v[:241], ref)), 1e-9)
        self.assertIn('elapsedMs', info)


class Golpes(unittest.TestCase):
    def test_caida_libre(self):
        # 20 cm tardan un quinto de segundo; el primer golpe llega a raíz de 2gh
        t, v = D.hits({'kind': 'fall', 'height': 0.2, 'bounce': 0.5})[0]
        self.assertAlmostEqual(t, math.sqrt(0.4 / 9.81), places=12)
        self.assertAlmostEqual(v, math.sqrt(2 * 9.81 * 0.2), places=12)
        vals, info = D.simulate({'kind': 'fall', 'height': 0.2}, [0, 0.1])
        self.assertAlmostEqual(vals[1], 0.2 - 0.5 * 9.81 * 0.01, places=12)
        self.assertEqual(info['mode'], 'ode_exact')

    def test_cada_bote_sube_lo_que_deja_el_anterior(self):
        m = {'kind': 'fall', 'height': 1, 'bounce': 0.7}
        g = D.hits(m)
        for n in range(4):
            medio = (g[n][0] + g[n + 1][0]) / 2
            self.assertAlmostEqual(D.simulate(m, [0, medio])[0][1], 0.7 ** (2 * (n + 1)), places=9)
        v, info = D.simulate(m, tiempos(12, 240))
        self.assertGreaterEqual(min(v), 0)                       # nunca atraviesa el piso
        self.assertEqual((v[-1], info['warnings']), (0, []))
        self.assertLess(max(abs(b - a) for a, b in zip(v, v[1:])), 4.5 / 240)     # sin saltos

    def test_sin_rebote_y_con_espera(self):
        v, _ = D.simulate({'kind': 'fall', 'height': 0.5, 'bounce': 0, 'delay': 1}, tiempos(3))
        self.assertEqual((v[0], v[24], v[-1]), (0.5, 0.5, 0))
        self.assertEqual(len(D.hits({'kind': 'fall', 'height': 0.5, 'bounce': 0})), 1)

    def test_avisa_si_no_termina(self):
        self.assertIn('todavía se mueve', D.simulate({'kind': 'fall', 'height': 2, 'bounce': 0.8}, tiempos(1))[1]['warnings'][0])

    def test_un_plato_se_mece_cada_vez_mas_rapido(self):
        m = {'kind': 'rock', 'initial': 8, 'radius': 0.1}
        g = [t for t, _ in D.hits(m)]
        huecos = [b - a for a, b in zip(g, g[1:])]
        self.assertTrue(all(b < a for a, b in zip(huecos, huecos[1:])))
        v, _ = D.simulate(m, [0] + [(a + b) / 2 for a, b in zip(g, g[1:])])
        self.assertTrue(all(a * b < 0 for a, b in zip(v[:6], v[1:6])))        # de un borde al otro
        sube, _ = D.simulate(m, [0, 9], lift=True)
        self.assertAlmostEqual(sube[0], 0.1 * math.sin(math.radians(8)), places=12)
        self.assertEqual(sube[1], 0)

    def test_una_tapa_se_cierra_a_su_hora(self):
        for inicial in (-105, 60):
            m = {'kind': 'snap', 'initial': inicial, 'duration': 0.4, 'bounce': 0.2}
            self.assertAlmostEqual(D.hits(m)[0][0], 0.4, places=12)
            v, _ = D.simulate(m, tiempos(2, 100))
            self.assertAlmostEqual(v[0], inicial)
            self.assertTrue(all(x * inicial >= 0 for x in v) and v[-1] == 0)

    def test_deslizar_frena_en_su_reposo(self):
        for v0 in (1.5, -1.5):
            v, _ = D.simulate({'kind': 'slide', 'velocity': v0, 'friction': 0.4}, tiempos(2, 100))
            self.assertAlmostEqual(v[0], -math.copysign(1.5 ** 2 / (2 * 0.4 * 9.81), v0), places=9)
            self.assertAlmostEqual((v[1] - v[0]) * 100, v0, delta=0.05)       # sale a esa velocidad
            self.assertEqual(v[-1], 0)

    def test_un_golpe_hace_temblar_y_se_apaga(self):
        m = {'kind': 'knock', 'frequency': 4, 'dampingRatio': 0.1, 'gain': 2}
        t = tiempos(4, 200)
        v, _ = D.simulate(m, t, golpes=[(0.5, 1.0)])
        self.assertTrue(all(x == 0 for x, ti in zip(v, t) if ti <= 0.5))
        doble, _ = D.simulate(m, t, golpes=[(0.5, 2.0)])
        self.assertTrue(all(abs(2 * a - b) < 1e-12 for a, b in zip(v, doble)))
        self.assertGreater(max(map(abs, v)), 1)
        self.assertLess(abs(v[-1]), 0.01)

    def test_entradas_invalidas(self):
        for m in ({'kind': 'fall'}, {'kind': 'fall', 'height': -1}, {'kind': 'fall', 'height': 1, 'bounce': 1},
                  {'kind': 'rock', 'initial': 80, 'radius': 0.1}, {'kind': 'rock', 'initial': 5}, {'kind': 'snap', 'initial': 0},
                  {'kind': 'slide', 'velocity': 1, 'friction': 0}, {'kind': 'knock', 'frequency': 2, 'dampingRatio': 1},
                  {'kind': 'fall', 'height': 1, 'delay': -1}):
            with self.assertRaises(ValueError, msg=m):
                D.simulate(m, tiempos(1))


if __name__ == '__main__':
    unittest.main()

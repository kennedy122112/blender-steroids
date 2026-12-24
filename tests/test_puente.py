"""Pruebas de la conexión en vivo sin Blender: la clave, y que ningún cliente haga esperar al puente."""
import json
import os
import socket
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'addon', 'blender_steroids'))

import puente  # noqa: E402

CLAVE = 'la-clave-de-la-prueba'


class ConPuente(unittest.TestCase):
    def setUp(self):
        self.pedidos = []
        self.p = puente.Puente(0, self.despachar, CLAVE, '9.9.9')
        self.addCleanup(self.p.cerrar)

    def despachar(self, req):
        self.pedidos.append(req)
        if req['cmd'] == 'falla':
            raise RuntimeError('roto')
        return {'ok': True, 'eco': req['args']}

    def conectar(self, datos=b''):
        s = socket.create_connection(('127.0.0.1', self.p.puerto), timeout=5)
        self.addCleanup(s.close)
        if datos:
            s.sendall(datos)
        return s

    def respuesta(self, s, segundos=5):
        """Da vueltas al puente, como el timer de Blender, hasta que cierre esa conexión."""
        s.setblocking(False)
        d, limite = b'', time.monotonic() + segundos
        while time.monotonic() < limite:
            self.paso()
            try:
                c = s.recv(1 << 16)
            except BlockingIOError:
                time.sleep(0.001)
                continue
            except ConnectionError:
                return d
            if not c:
                return d
            d += c
        self.fail('el puente no cerró la conexión')

    def paso(self):
        t = time.monotonic()
        self.p.paso()
        self.assertLess(time.monotonic() - t, 1, 'el puente hizo esperar a Blender')

    def pedir(self, **campos):
        return json.loads(self.respuesta(self.conectar(linea(**campos))))


def linea(**campos):
    return json.dumps(dict({'cmd': 'x', 'args': {}, 'clave': CLAVE}, **campos), ensure_ascii=False).encode('utf-8') + b'\n'


class Pedidos(ConPuente):
    def test_con_la_clave_se_atiende_y_la_clave_no_llega_al_comando(self):
        self.assertEqual(self.pedir(args={'a': 'ñ'}), {'ok': True, 'eco': {'a': 'ñ'}})
        self.assertEqual(self.pedidos, [{'cmd': 'x', 'args': {'a': 'ñ'}}])

    def test_sin_la_clave_no_se_ejecuta_nada(self):
        for clave in (None, '', 'otra', CLAVE[:-1], CLAVE + 'x', 'ñ', 5, [CLAVE], {'a': 1}, '\ud800', True):
            with self.subTest(clave=clave):
                s = self.conectar(json.dumps({'cmd': 'x', 'args': {}, 'clave': clave}).encode('ascii') + b'\n')
                r = json.loads(self.respuesta(s))
                self.assertIs(r['ok'], False)
                self.assertIs(r['auth'], False)
                self.assertEqual(r['_bridge'], {'version': '9.9.9'})     # blender-cli avisa si es otra versión
                self.assertNotIn(CLAVE, json.dumps(r))
        self.assertIs(json.loads(self.respuesta(self.conectar(b'{"cmd": "x"}\n')))['auth'], False)
        self.assertEqual(self.pedidos, [])

    def test_lo_que_no_es_un_pedido_se_cierra_sin_responder(self):
        for datos in (b'GET / HTTP/1.1\r\n\r\n', b'[1]\n', b'\n', b'\xff\xfe\n', b'[' * 100000 + b'\n'):
            with self.subTest(datos=datos[:20]):
                self.assertEqual(self.respuesta(self.conectar(datos)), b'')
        self.assertEqual(self.pedidos, [])

    def test_un_pedido_roto_no_apaga_el_puente(self):
        self.assertIn('roto', self.pedir(cmd='falla')['error'])
        self.assertTrue(self.pedir()['ok'])

    def test_un_pedido_en_pedazos_o_sin_fin_de_linea(self):
        s, datos = self.conectar(), linea(args={'a': 'ñandú'})
        for i in range(0, len(datos), 7):
            s.sendall(datos[i:i + 7])
            self.paso()
        self.assertEqual(json.loads(self.respuesta(s))['eco'], {'a': 'ñandú'})
        s = self.conectar(linea()[:-1])
        s.shutdown(socket.SHUT_WR)
        self.assertTrue(json.loads(self.respuesta(s))['ok'])


class SinEsperas(ConPuente):
    def test_las_conexiones_mudas_no_frenan_a_las_demas(self):
        self.conectar()
        self.conectar(b'{"cmd": ')
        t = time.monotonic()
        self.assertTrue(self.pedir()['ok'])
        self.assertLess(time.monotonic() - t, 2)

    def test_quien_no_lee_la_respuesta_no_frena_a_las_demas(self):
        s = self.conectar()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        s.setblocking(False)
        self.p.despachar = lambda req: {'ok': True, 'eco': 'x' * req['args']}
        s.sendall(linea(args=20 << 20))
        for _ in range(50):
            self.paso()
        self.assertEqual(len(self.p.conexiones), 1)             # sigue a medio enviar
        self.assertEqual(self.pedir(args=3)['eco'], 'xxx')
        self.assertEqual(len(json.loads(self.respuesta(s, 20))['eco']), 20 << 20)   # y al leer, llega entera

    def test_una_conexion_muda_se_cierra_a_los_pocos_segundos(self):
        s = self.conectar()
        self.paso()
        with mock.patch.object(puente, 'ESPERA', 0.05):
            time.sleep(0.1)
            self.assertEqual(self.respuesta(s), b'')
        self.assertEqual(self.p.conexiones, [])

    def test_si_hay_demasiadas_se_cierra_la_mas_vieja(self):
        socks = [self.conectar() for _ in range(puente.MAX_CONEXIONES)]
        self.paso()
        self.assertTrue(self.pedir()['ok'])
        self.assertEqual(self.respuesta(socks[0]), b'')
        self.assertEqual(len(self.p.conexiones), puente.MAX_CONEXIONES - 1)

    def test_un_pedido_enorme_se_rechaza(self):
        with mock.patch.object(puente, 'MAX_PEDIDO', 1000):
            r = self.respuesta(self.conectar(b'x' * 1500))
        self.assertIs(json.loads(r)['ok'], False)
        self.assertEqual(self.pedidos, [])

    def test_esperar_a_un_comando_largo_no_cierra_a_los_que_vienen_detras(self):
        self.p.despachar = lambda req: time.sleep(0.2) or {'ok': True}
        with mock.patch.object(puente, 'ESPERA', 0.1):
            a, b = self.conectar(linea()), self.conectar(linea())
            time.sleep(0.05)
            self.assertTrue(json.loads(self.respuesta(a))['ok'])
            self.assertTrue(json.loads(self.respuesta(b))['ok'])

    def test_solo_un_puente_por_puerto(self):
        with self.assertRaises(OSError):
            puente.Puente(self.p.puerto, self.despachar, 'otra')
        self.assertTrue(self.pedir()['ok'])


class Clave(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.dict(os.environ, {'HOME': d.name, 'USERPROFILE': d.name})
        p.start()
        self.addCleanup(p.stop)
        self.casa = d.name

    def test_se_guarda_en_la_carpeta_personal_y_se_borra_solo_la_propia(self):
        self.assertIsNone(puente.leer_clave(9777))
        puente.borrar_clave(9777, 'nada')
        a, b = puente.nueva_clave(), puente.nueva_clave()
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 40)
        puente.guardar_clave(9777, a)
        puente.guardar_clave(9778, b)
        self.assertTrue(puente.ruta_clave(9777).startswith(self.casa))
        self.assertEqual((puente.leer_clave(9777), puente.leer_clave(9778)), (a, b))
        self.assertEqual(len(os.listdir(os.path.dirname(puente.ruta_clave(9777)))), 2)      # sin temporales
        puente.borrar_clave(9777, b)            # la guardó otro Blender
        self.assertEqual(puente.leer_clave(9777), a)
        puente.borrar_clave(9777, a)
        self.assertIsNone(puente.leer_clave(9777))

    @unittest.skipIf(os.name == 'nt', 'en Windows la protege el permiso de la carpeta personal')
    def test_solo_la_lee_el_usuario(self):
        puente.guardar_clave(9777, 'x')
        self.assertEqual(stat.S_IMODE(os.stat(puente.ruta_clave(9777)).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(puente.ruta_clave(9777))).st_mode), 0o700)


if __name__ == '__main__':
    unittest.main()

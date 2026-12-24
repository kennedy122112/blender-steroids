"""La conexión en vivo, sin Blender: un puerto en 127.0.0.1, la clave que hay que mandar en cada pedido y
la lectura y el envío sin esperas. Solo biblioteca estándar; lo usan server.py (dentro de Blender) y
blender-cli (para saber dónde está la clave). Se prueba con tests/test_puente.py.

Protocolo: una conexión por pedido, una línea JSON {"cmd", "args", "clave"} y una línea JSON de respuesta.

La clave es nueva cada vez que se abre el puente y queda en un archivo de la carpeta personal del
usuario, que solo su cuenta puede leer. Sin ella no se ejecuta nada: `exec` corre Python, y llegar al
puerto no puede bastar para eso. No protege de un programa que ya corra con la cuenta del usuario y lea
sus archivos: ese no necesita a Blender para hacer daño."""
import hmac
import json
import os
import secrets
import socket
import time

MAX_PEDIDO = 32 << 20       # bytes: un spec o un script nunca se acercan
MAX_CONEXIONES = 16         # a medio leer; si llega otra, se cierra la más vieja
ESPERA = 15                 # s sin que llegue (o salga) nada antes de cerrar una conexión
TROZO = 1 << 16


# ----------------------------------------------------------------------------------- la clave

def ruta_clave(puerto):
    # en la carpeta personal y no en AppData: lo que una app empaquetada escribe en AppData solo lo ve ella
    return os.path.join(os.path.expanduser('~'), '.config', 'blender-steroids', 'puente-%d.clave' % puerto)


def leer_clave(puerto):
    try:
        with open(ruta_clave(puerto), encoding='ascii') as f:
            return f.read().strip() or None
    except (OSError, ValueError):
        return None


def nueva_clave():
    return secrets.token_urlsafe(32)


def guardar_clave(puerto, clave):
    """La deja donde solo la cuenta del usuario puede leerla."""
    p = ruta_clave(puerto)
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    tmp = '%s.%d' % (p, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as f:
        f.write(clave)
    os.replace(tmp, p)          # de una vez: nadie lee una clave a medio escribir


def borrar_clave(puerto, clave):
    if leer_clave(puerto) == clave:     # si ya es de otro Blender, no se toca
        try:
            os.remove(ruta_clave(puerto))
        except OSError:
            pass


# ----------------------------------------------------------------------------------- el puente

class _Conexion:
    def __init__(self, sock, ahora):
        self.sock, self.entrada, self.salida, self.ultimo = sock, bytearray(), None, ahora

    def leer(self, ahora):
        """Lo que haya llegado, sin esperar. Devuelve la línea del pedido cuando está entera (o al
        cerrar el otro lado), None si falta, y ValueError si se pasa del tamaño."""
        while True:
            try:
                trozo = self.sock.recv(TROZO)
            except BlockingIOError:
                return None
            self.ultimo = ahora
            desde = len(self.entrada)
            self.entrada += trozo
            fin = self.entrada.find(b'\n', desde)
            if fin >= 0:
                return bytes(self.entrada[:fin])
            if not trozo:
                return bytes(self.entrada)
            if len(self.entrada) > MAX_PEDIDO:
                raise ValueError('El pedido pasa de %d MB' % (MAX_PEDIDO >> 20))

    def enviar(self, ahora):
        """Manda lo que se pueda sin esperar. Devuelve si ya salió todo."""
        while self.salida:
            try:
                n = self.sock.send(self.salida[:TROZO])
            except BlockingIOError:
                return False
            self.salida, self.ultimo = self.salida[n:], ahora
        return True


class Puente:
    """`despachar(pedido)` se llama desde `paso`, en el hilo que lo llame (en Blender, el principal: el
    único donde bpy es seguro). Ningún cliente puede hacer esperar a `paso`: ni uno que no manda nada, ni
    uno que no lee la respuesta."""

    def __init__(self, puerto, despachar, clave, version=None):
        self.despachar, self.clave, self.version = despachar, clave.encode('ascii'), version
        self.conexiones = []
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            elif os.name == 'posix':    # si no, tras «Detener» habría que esperar un minuto para «Activar»
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(('127.0.0.1', puerto))
            s.listen(MAX_CONEXIONES)
            s.setblocking(False)
        except OSError:
            s.close()
            raise
        self.sock, self.puerto = s, s.getsockname()[1]

    def cerrar(self):
        for c in self.conexiones:
            c.sock.close()
        self.conexiones = []
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def paso(self):
        """Atiende lo que haya, sin esperar, y como mucho un pedido. Devuelve en cuántos segundos volver."""
        self._aceptar()
        atendido = False
        for c in list(self.conexiones):
            try:
                if c.salida is None and not atendido:
                    linea = c.leer(time.monotonic())
                    if linea is not None:
                        atendido = True
                        c.salida = memoryview(self._responder(linea))
                        c.ultimo = time.monotonic()     # atenderlo pudo tardar minutos
                if c.salida is not None and c.enviar(time.monotonic()):
                    self._soltar(c)
                elif time.monotonic() - c.ultimo > ESPERA and not atendido:
                    self._soltar(c)
            except ValueError as e:
                c.salida = memoryview(self._linea({'ok': False, 'error': str(e)}))
            except OSError:                             # se cortó del otro lado
                self._soltar(c)
        return 0.01 if self.conexiones else 0.1

    def _aceptar(self):
        while self.sock is not None:
            try:
                s, _ = self.sock.accept()
            except OSError:                             # BlockingIOError: no hay más
                return
            s.setblocking(False)
            leyendo = [c for c in self.conexiones if c.salida is None]
            if len(leyendo) >= MAX_CONEXIONES:
                self._soltar(min(leyendo, key=lambda c: c.ultimo))
            self.conexiones.append(_Conexion(s, time.monotonic()))

    def _soltar(self, c):
        c.sock.close()
        if c in self.conexiones:
            self.conexiones.remove(c)

    @staticmethod
    def _linea(resp):
        return json.dumps(resp, ensure_ascii=False, default=str).encode('utf-8') + b'\n'

    def _responder(self, linea):
        try:
            req = json.loads(linea.decode('utf-8'))
            if not isinstance(req, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return b''          # p. ej. un navegador que prueba el puerto: no es un pedido de blender-steroids
        clave = str(req.pop('clave', '') or '').encode('utf-8', 'replace')
        if not hmac.compare_digest(clave, self.clave):
            return self._linea({'ok': False, 'auth': False, '_bridge': {'version': self.version},
                                'error': 'Falta la clave del puente, o no es la de este Blender.'})
        try:
            return self._linea(self.despachar(req))
        except Exception as e:  # un pedido roto no debe matar el servidor
            return self._linea({'ok': False, 'error': '%s: %s' % (type(e).__name__, e)})

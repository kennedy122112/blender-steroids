"""
Servidor local de blender-steroids: un timer de bpy atiende el puente (puente.py) en el hilo principal
de Blender, que es el único donde bpy es seguro. Solo acepta conexiones de esta PC que traigan la clave.
"""
import bpy
import os

from . import ops, puente
from .version import VERSION

PORT = int(os.environ.get('BLENDER_STEROIDS_PORT', '9777'))
_puente = None


def running():
    return _puente is not None


def _tick():
    if _puente is None:
        return None
    try:
        return _puente.paso()
    except Exception as e:  # un fallo de la conexión no debe apagar el timer
        print('blender-steroids:', e)
        return 0.5


def start(port=None):
    global _puente, PORT
    if _puente is not None:
        return PORT
    PORT = int(port or PORT)
    # primero el puerto: si ya lo tiene otro Blender, la clave guardada es la suya
    clave = puente.nueva_clave()
    p = puente.Puente(PORT, ops.dispatch, clave, VERSION)
    try:
        puente.guardar_clave(PORT, clave)
    except OSError:
        p.cerrar()
        raise
    _puente = p
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.1, persistent=True)
    print('blender-steroids: escuchando en 127.0.0.1:%d' % PORT)
    return PORT


def stop():
    global _puente
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    if _puente is not None:
        p, _puente = _puente, None
        puente.borrar_clave(PORT, p.clave.decode('ascii'))
        p.cerrar()

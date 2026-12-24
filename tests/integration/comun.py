"""
Lo que comparten las pruebas de integración: llamar a blender-cli, anotar cada comprobación y el
resumen en JSON del final (código de salida 1 si algo falla). Solo biblioteca estándar.
"""
import json
import os
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
EJEMPLOS = os.path.join(REPO, 'examples')
CLI = [sys.executable, os.path.join(REPO, 'bin', 'blender_cli.py')]
TMP = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='bs-pruebas-')
os.makedirs(TMP, exist_ok=True)
resultados, fallas = {}, []


def cli(*args):
    p = subprocess.run(CLI + [str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {'ok': False, 'error': 'salida no JSON', 'stdout': p.stdout[-800:], 'stderr': p.stderr[-800:]}


def check(nombre, cond, detalle=None):
    resultados[nombre] = 'ok' if cond else 'FALLA'
    if not cond:
        fallas.append({nombre: detalle})


def ruta(n):
    return os.path.join(TMP, n)


def script(nombre, codigo):
    p = ruta(nombre)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(codigo)
    return p


def spec(nombre, datos):
    return script(nombre, json.dumps(datos, ensure_ascii=False))


def png(path):
    """(ancho, alto) de un PNG, o None si no existe o no es un PNG."""
    try:
        with open(path, 'rb') as f:
            b = f.read(24)
    except OSError:
        return None
    return struct.unpack('>II', b[16:24]) if b[:8] == b'\x89PNG\r\n\x1a\n' else None


def correr(grupos):
    """Los grupos de una prueba, varios a la vez (o solo los nombrados en el segundo argumento), y el resumen."""
    if len(sys.argv) > 2:
        grupos = [g for g in grupos if g.__name__ in sys.argv[2].split(',')]

    def seguro(grupo):
        try:
            grupo()
        except Exception as e:
            fallas.append({grupo.__name__: '%s: %s' % (type(e).__name__, e)})

    with ThreadPoolExecutor(max(2, min(4, (os.cpu_count() or 4) // 2))) as ex:
        list(ex.map(seguro, grupos))
    terminar()


def terminar():
    print(json.dumps({'ok': not fallas, 'carpeta': TMP, 'pruebas': resultados, 'fallas': fallas},
                     ensure_ascii=False, indent=1, default=str))
    sys.exit(1 if fallas else 0)

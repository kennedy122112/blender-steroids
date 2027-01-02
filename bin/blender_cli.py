"""
blender_cli.py - puente local entre el agente y Blender. Sin MCP, sin nube, solo biblioteca estándar.

Dos formas de trabajar:
  en vivo       con Blender abierto y el puente activo (add-on o `launch`): los cambios se ven al momento
  sin interfaz  con --file <archivo.blend>: Blender corre en segundo plano sobre ese archivo

Uso (toda salida es JSON por stdout):
  status                                    ¿Blender instalado? ¿abierto? ¿puente activo?
  doctor                                    revisa todo (Python, Blender, add-on, puerto, versión, copia,
                                            unidades de red) y dice cómo arreglar cada problema
  setup                                     instala y activa el add-on en el Blender de esta PC
  launch [--file x.blend]                   abre Blender con el puente activo y espera a que responda
  info | scene [--object nombre]            qué hay en la escena
  build --spec escena.json [--save x.blend] crea o actualiza objetos, materiales, luces, cámara, animación
  exec --script código.py [--save x.blend]  ejecuta Python con bpy (deja la respuesta en `result`)
  save [--path x.blend] | open --path x.blend
  render --path img.png [--preview] [--view iso|front|top|right|left|back] [--engine eevee|cycles|workbench]
         [--samples N] [--resolution 1920x1080] [--percentage 50] [--camera nombre] [--frame N]
         [--animation [--frames 1-120]] [--transparent] [--shadow-pool 1024]
  render ... --animation --estimate         dibuja tres fotogramas y dice cuánto falta (tiempo y disco)
  render ... --animation --resume [--max-minutes 8]   sigue donde quedó; --redraw 12,40 rehace solo esos
  export --path modelo.glb|fbx|obj|stl|ply|usd [--objects a,b] [--game [--triangles N] [--texture N] [--lods N] [--collision]]
  contour --image silueta.png [--lathe [--side left]] [--preview vista.png]
                                            analiza una silueta sin construir: método, orden, error
  compare --reference ref.png --path comparar.png [--view front|...] [--objects a,b] [--preview]
          [--fit-view] [--no-align] [--no-overlay] [--no-guides] [--holes fill|keep]
                                            referencia | render alineado a su figura | siluetas
                                            superpuestas, con guías cada 10 % y medidas (IoU, anchos)
  check [--objects a,b] [--tolerance 0.004] piezas que flotan, enterradas o que se atraviesan
  check --animation [--frames 1-48]         piezas que se atraviesan al moverse, y en qué fotogramas
  walk --spec caminata.json [--save x.blend] ciclo de caminata sin huesos (pies planos, rebote medido)
  rig --spec esqueleto.json [--save x.blend] esqueleto para un personaje de dos piernas: une sus piezas a los
                                            huesos y hace sus clips (poses y caminata con rodillas)
  face --spec cara.json [--save x.blend]    expresiones para una cara hecha de piezas: gestos, parpadeo y mirada
  sound --spec sonido.json --path toma.wav [--frames 1-120]
                                            la banda sonora de la animación: golpes, pasos, roces y ambiente,
                                            en el instante en que pasan (se fabrica; no descarga nada)
  render ... --retro [--retro-width 320] [--retro-scale 4]   look de consola de 32 bits
  import --path modelo.glb|fbx|obj|stl|ply|usd [--name n] [--height 0.5] [--location x,y,z] [--save x.blend]
                                            trae un modelo como base: agrupado, escalado y apoyado en el suelo
  asset search --type hdri|texture|model [--query madera] [--limit 10]
  asset get --id nombre --type hdri|texture|model [--res 1k|2k|4k] [--apply] [--material nombre]
                                            recursos libres (CC0) de Poly Haven; --apply los usa en la escena
  fit --reference ref.png [--reference perfil.png ...] --parts partes.json
      [--view right ... | --fit-view] [--budget 400] [--colors [--color-weight 0.3]] [--save x.blend]
                                            (cada --view va con su --reference, en orden; las que falten
                                            se buscan con --fit-view)
                                            ajusta escala y posición de las piezas hasta que la silueta
                                            se parezca a la de la referencia (lo más posible)
  build ... --patch ajuste.json             aplica location/scale por nombre (la salida `parts` de fit)

Con --file la orden se aplica a ese .blend sin interfaz (si no existe, se crea vacío y --save
lo guarda ahí). render y export, en vivo, trabajan sobre una copia: no congelan tu Blender.
Las opciones también se aceptan al estilo PowerShell: -Path, -Spec, -File...
"""
import argparse
import glob
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_DIR = os.path.join(ROOT, 'addon')
PORT = int(os.environ.get('BLENDER_STEROIDS_PORT', '9777'))
APPDATA = os.environ.get('APPDATA', os.path.expanduser('~'))
HOME_INSTALL = os.path.join(os.path.expanduser('~'), '.blender-steroids')


def _read_version():
    try:
        with open(os.path.join(ADDON_DIR, 'blender_steroids', 'version.py'), encoding='utf-8') as f:
            return re.search(r"VERSION = '([^']+)'", f.read()).group(1)
    except (OSError, AttributeError):
        return None


def _modulo(nombre):
    """Un módulo del add-on que no necesita Blender (el paquete entero sí: importa bpy)."""
    spec = importlib.util.spec_from_file_location('bs_' + nombre, os.path.join(ADDON_DIR, 'blender_steroids', nombre + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


puente = _modulo('puente')
VERSION = _read_version()
WARNINGS = []          # avisos que acompañan a cualquier respuesta (copia distinta, add-on desactualizado)
LAST_CONNECT_ERROR = None

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass


def out(obj, code=0):
    if WARNINGS and isinstance(obj, dict):
        obj.setdefault('warnings', [])
        obj['warnings'] = list(dict.fromkeys(obj['warnings'] + WARNINGS))
    print(json.dumps(obj, ensure_ascii=False, indent=1, default=str))
    sys.stdout.flush()
    sys.exit(code)


def _same(a, b):
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))
    except OSError:
        return False


def copy_warning():
    """Avisa si este blender-cli no es el instalado en ~/.blender-steroids (p. ej. una copia que un
    agente descargó en su carpeta temporal): sus cambios no llegan a las skills ni al add-on."""
    if os.path.isdir(HOME_INSTALL) and not _same(ROOT, HOME_INSTALL):
        return ('Estás usando una copia de blender-steroids en %s; la instalada es %s (%s). '
                'Usa la instalada para que coincida con las skills y el add-on.'
                % (ROOT, HOME_INSTALL, os.path.realpath(HOME_INSTALL)))
    return None


def fail(msg, **extra):
    out(dict({'ok': False, 'error': msg}, **extra), 1)


# ------------------------------------------------------------------------- dónde está Blender

def find_blender():
    env = os.environ.get('BLENDER_STEROIDS_BLENDER')
    if env and os.path.exists(env):
        return env
    cands = []
    for base in (os.environ.get('ProgramFiles', r'C:\Program Files'), os.environ.get('ProgramFiles(x86)', '')):
        if base:
            cands += glob.glob(os.path.join(base, 'Blender Foundation', '*', 'blender.exe'))
            cands += glob.glob(os.path.join(base, 'Steam', 'steamapps', 'common', 'Blender', 'blender.exe'))
    cands += glob.glob(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs', 'Blender*', '*', 'blender.exe'))
    # macOS: Blender.app (también renombrada, p. ej. «Blender 4.2.app») en /Applications o ~/Applications
    for apps in ('/Applications', os.path.expanduser('~/Applications'),
                 os.path.expanduser('~/Library/Application Support/Steam/steamapps/common/Blender')):
        cands += glob.glob(os.path.join(apps, 'Blender*.app', 'Contents', 'MacOS', 'Blender'))
    cands += glob.glob(os.path.expanduser('~/.steam/steam/steamapps/common/Blender/blender'))
    # Linux: paquete, snap, flatpak o el .tar.xz descomprimido en la carpeta personal
    cands += glob.glob('/usr/bin/blender') + glob.glob('/usr/local/bin/blender') + glob.glob('/snap/bin/blender')
    cands += glob.glob(os.path.expanduser('~/blender*/blender')) + glob.glob('/opt/blender*/blender')
    if not cands and shutil.which('blender'):
        cands.append(shutil.which('blender'))
    if not cands:
        return None
    # la versión más alta gana
    return max(cands, key=lambda p: [int(x) for x in re.findall(r'\d+', version_of(p) or '0')])


_versions = {}


def version_of(exe):
    """Versión corta (5.2) por la carpeta de datos de Blender; si no aparece, preguntándole a Blender."""
    if exe in _versions:
        return _versions[exe]
    real = os.path.realpath(exe)
    dirs = [os.path.dirname(exe), os.path.dirname(real),
            os.path.join(os.path.dirname(os.path.dirname(real)), 'Resources'),   # macOS: Contents/Resources/5.2
            '/usr/share/blender']                                                 # paquetes de Linux
    vs = []
    for d in dirs:
        if os.path.isdir(d):
            vs += [n for n in os.listdir(d) if re.fullmatch(r'\d+\.\d+', n) and os.path.isdir(os.path.join(d, n))]
    v = max(vs, key=lambda v: [int(x) for x in v.split('.')]) if vs else None
    if v is None:
        try:
            r = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=60)
            m = re.search(r'Blender (\d+\.\d+)', r.stdout)
            v = m.group(1) if m else None
        except (OSError, subprocess.SubprocessError):
            pass
    _versions[exe] = v
    return v


def user_addons_dir(version):
    if sys.platform == 'win32':
        return os.path.join(APPDATA, 'Blender Foundation', 'Blender', version, 'scripts', 'addons')
    if sys.platform == 'darwin':
        return os.path.expanduser('~/Library/Application Support/Blender/%s/scripts/addons' % version)
    return os.path.expanduser('~/.config/blender/%s/scripts/addons' % version)


def blender_running():
    if sys.platform != 'win32':
        # en macOS el proceso se llama «Blender»; en Linux, «blender»
        try:
            return subprocess.run(['pgrep', '-ix', 'blender'], capture_output=True).returncode == 0
        except OSError:
            return False
    r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq blender.exe', '/NH'], capture_output=True, text=True)
    return 'blender.exe' in r.stdout.lower()


# ------------------------------------------------------------------------- hablar con Blender

def live(cmd, args=None, timeout=600):
    """Envía un pedido al Blender abierto. Devuelve None si el puente no responde."""
    global LAST_CONNECT_ERROR
    try:
        s = socket.create_connection(('127.0.0.1', PORT), timeout=3)
    except PermissionError:
        LAST_CONNECT_ERROR = 'sandbox'   # el agente no tiene permiso para abrir conexiones locales
        return None
    except OSError as e:
        LAST_CONNECT_ERROR = 'refused' if isinstance(e, ConnectionRefusedError) else str(e)
        return None
    LAST_CONNECT_ERROR = None
    try:
        with s:
            s.settimeout(timeout)
            pedido = {'cmd': cmd, 'args': args or {}, 'clave': puente.leer_clave(PORT)}
            s.sendall(json.dumps(pedido, ensure_ascii=False).encode('utf-8') + b'\n')
            data = b''
            while not data.endswith(b'\n'):
                chunk = s.recv(1 << 16)
                if not chunk:
                    break
                data += chunk
    except socket.timeout:
        return {'ok': False, 'error': 'Blender no respondió en %d s.' % timeout,
                'hint': 'Puede estar renderizando o esperando una respuesta en un diálogo. Espera o ciérralo.'}
    except OSError as e:
        return {'ok': False, 'error': 'Se cortó la conexión con Blender: %s' % e}
    if not data:
        return {'ok': False, 'error': 'Blender cerró la conexión sin responder',
                'hint': 'El puerto %d lo puede estar usando otro programa. Ejecuta `doctor`.' % PORT}
    try:
        resp = json.loads(data.decode('utf-8'))
    except ValueError:
        return {'ok': False, 'error': 'Respuesta no válida en el puerto %d: no parece blender-steroids.' % PORT,
                'hint': 'Otro programa usa ese puerto. Define BLENDER_STEROIDS_PORT con otro número.'}
    if not isinstance(resp, dict):
        return {'ok': False, 'error': 'Respuesta no válida en el puerto %d: no parece blender-steroids.' % PORT}
    check_bridge(resp.pop('_bridge', None))
    if resp.get('auth') is False:
        resp['hint'] = ('La clave se lee de %s y la crea el Blender que abre el puente. Tiene que ser de la misma '
                        'cuenta de usuario. Si lo es, cierra y vuelve a abrir Blender.' % puente.ruta_clave(PORT))
    return resp


def check_bridge(bridge):
    """Compara el add-on que tiene cargado el Blender abierto con este blender-cli."""
    if bridge is None:
        WARNINGS.append('El Blender abierto tiene un add-on de blender-steroids anterior a 1.1.0. '
                        'Cierra y vuelve a abrir Blender para cargar el actual (%s).' % VERSION)
        return
    if VERSION and bridge.get('version') != VERSION:
        WARNINGS.append('El Blender abierto tiene cargado el add-on %s y este blender-cli es %s. Cierra y '
                        'vuelve a abrir Blender (o reinstala con `setup`).' % (bridge.get('version'), VERSION))
    path = bridge.get('path')
    if path and not _same(path, os.path.join(ADDON_DIR, 'blender_steroids')):
        WARNINGS.append('El add-on cargado en Blender viene de %s, no de esta copia (%s).' % (path, ROOT))


def not_connected():
    """Error común cuando no hay puente: distingue sandbox de Blender cerrado."""
    if LAST_CONNECT_ERROR == 'sandbox':
        fail('El agente no tiene permiso para conectarse al puerto local %d (sandbox).' % PORT,
             hint='Vuelve a ejecutar el comando con acceso completo / fuera del sandbox.')
    fail('No hay un Blender abierto con el puente activo.',
         hint='Ejecuta `launch` para abrir Blender listo, activa el add-on (`setup`) en tu Blender, '
              'o usa --file <archivo.blend> para trabajar sin interfaz. `doctor` revisa todo.',
         blenderRunning=blender_running())


def informe_de_cierre(salida):
    """Lo que Blender anota al cerrarse por un fallo suyo ("Writing: /tmp/x.crash.txt"): sin eso no se sabe dónde fue."""
    m = re.search(r'^Writing: (.+\.crash\.txt)\s*$', salida, re.M)
    try:
        with open(m.group(1), encoding='utf-8', errors='replace') as f:
            return f.read()[-6000:]
    except (AttributeError, OSError):
        return None


def headless(cmd, args=None, file=None, save=None, timeout=None):
    exe = find_blender()
    if not exe:
        fail('No encuentro Blender en esta PC. Instálalo desde blender.org (o define BLENDER_STEROIDS_BLENDER).')
    new = bool(file) and not os.path.exists(file)
    if new and cmd not in ('build', 'exec', 'import'):
        fail('No existe el archivo %s' % os.path.abspath(file))
    tmp = tempfile.mkdtemp(prefix='bs-')
    req_p, out_p = os.path.join(tmp, 'pedido.json'), os.path.join(tmp, 'respuesta.json')
    if new and not save and cmd in ('build', 'exec', 'import'):
        save = file
    req = {'cmd': cmd, 'args': args or {}, 'new': new or not file, 'save': save}
    with open(req_p, 'w', encoding='utf-8') as f:
        json.dump(req, f, ensure_ascii=False)
    argv = [exe, '-b']
    if file and not new:
        argv.append(os.path.abspath(file))
    argv += ['--factory-startup', '--python-exit-code', '1', '--python', os.path.join(ADDON_DIR, 'headless.py'),
             '--', req_p, out_p]
    p = subprocess.run(argv, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if not os.path.exists(out_p):
        salida = p.stdout + p.stderr
        informe = informe_de_cierre(salida)
        fail('Blender terminó sin respuesta (código %d)' % p.returncode, log=salida[-3000:], **({'crash': informe} if informe else {}))
    with open(out_p, encoding='utf-8') as f:
        resp = json.load(f)
    resp['mode'] = 'headless'
    if cmd == 'render' and 'Shadow buffer full' in p.stdout + p.stderr:
        resp.setdefault('warnings', []).append(
            'A EEVEE no le alcanzó la memoria para las sombras: puede haber rayas o luz que atraviesa paredes. Repite con '
            '-ShadowPool 1024 (o 2048), o usa menos luces con sombra.')
    return resp


def run(cmd, args, a, live_only=False):
    """Decide el modo: --file -> sin interfaz; si no, el Blender abierto."""
    if getattr(a, 'file', None):
        return headless(cmd, args, file=a.file, save=getattr(a, 'save', None))
    resp = live(cmd, args)
    if resp is None:
        not_connected()
    resp['mode'] = 'live'
    if resp.get('ok') and getattr(a, 'save', None) and cmd in ('build', 'exec', 'fit', 'import', 'walk', 'rig', 'face', 'shots'):
        sv = live('save', {'path': a.save})
        resp['saved'] = sv.get('saved') if sv and sv.get('ok') else sv
    return resp


def on_copy(cmd, args, a):
    """render/export: en vivo se guarda una copia del archivo abierto y se procesa sin interfaz."""
    if a.file:
        return headless(cmd, args, file=a.file)
    tmp = os.path.join(tempfile.mkdtemp(prefix='bs-'), 'copia.blend')
    sv = live('save', {'path': tmp, 'copy': True})
    if sv is None:
        not_connected()
    if not sv.get('ok'):
        out(sv, 1)
    resp = headless(cmd, args, file=tmp)
    resp['source'] = 'copia del Blender abierto'
    return resp


# ------------------------------------------------------------------------- comandos

def cmd_status(a):
    exe = find_blender()
    ver = version_of(exe) if exe else None
    st = {'ok': True, 'cli': VERSION, 'blender': exe, 'version': ver, 'running': blender_running(), 'port': PORT}
    if ver:
        link = os.path.join(user_addons_dir(ver), 'blender_steroids')
        st['addonInstalled'] = os.path.exists(os.path.join(link, '__init__.py'))
    info = live('info', timeout=10)
    st['bridge'] = bool(info and info.get('ok'))
    if st['bridge']:
        info.pop('ok', None)
        st['scene'] = info
    elif info and info.get('auth') is False:
        st['bridgeError'], st['hint'] = info['error'], info['hint']
    if not exe:
        st['ok'] = False
        st['error'] = 'Blender no está instalado (o no está en la carpeta de siempre).'
    return st


def _link(src, dst):
    if os.path.lexists(dst):
        if os.path.realpath(dst) == os.path.realpath(src):
            return 'ya estaba'
        if os.path.isdir(dst) and not os.path.islink(dst) and not _is_junction(dst):
            fail('Ya existe una carpeta real en %s: muévela o bórrala antes.' % dst)
        os.rmdir(dst) if _is_junction(dst) else os.unlink(dst)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if sys.platform == 'win32':
        r = subprocess.run(['cmd', '/c', 'mklink', '/J', dst, src], capture_output=True, text=True)
        if r.returncode:
            fail('No se pudo enlazar el add-on: ' + (r.stdout + r.stderr).strip())
    else:
        os.symlink(src, dst)
    return 'enlazado'


def _is_junction(p):
    try:
        return bool(os.readlink(p))
    except (OSError, ValueError):
        return False


def cmd_setup(a):
    exe = find_blender()
    if not exe:
        fail('No encuentro Blender. Instálalo desde blender.org y vuelve a ejecutar setup.')
    ver = version_of(exe)
    dst = os.path.join(user_addons_dir(ver), 'blender_steroids')
    how = _link(os.path.join(ADDON_DIR, 'blender_steroids'), dst)
    expr = ("import bpy, addon_utils; addon_utils.enable('blender_steroids', default_set=True, persistent=True); "
            "bpy.ops.wm.save_userpref(); "
            "import sys; print('BS_ENABLED', addon_utils.check('blender_steroids'))")
    p = subprocess.run([exe, '-b', '--python-expr', expr], capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=180)
    enabled = 'BS_ENABLED (True, True)' in p.stdout
    res = {'ok': enabled, 'blender': exe, 'version': ver, 'addon': dst, 'link': how, 'enabled': enabled}
    if not enabled:
        res['log'] = (p.stdout + p.stderr)[-2000:]
    elif blender_running() and not live('ping', timeout=5):
        res['note'] = ('Blender ya estaba abierto: ciérralo y ábrelo de nuevo, o en ese Blender activa '
                       '«blender-steroids» en Edición > Preferencias > Complementos.')
    return res


def cmd_launch(a):
    if live('ping', timeout=5):
        return dict({'ok': True, 'already': True}, **live('info'))
    exe = find_blender()
    if not exe:
        fail('No encuentro Blender en esta PC.')
    argv = [exe]
    if a.file:
        argv.append(os.path.abspath(a.file))
    argv += ['--python', os.path.join(ADDON_DIR, 'startup.py')]
    # que Blender siga abierto aunque termine el proceso del agente
    if sys.platform == 'win32':
        detach = {'creationflags': subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP}
    else:
        detach = {'start_new_session': True}
    subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                     close_fds=True, **detach)
    t0 = time.time()
    while time.time() - t0 < a.wait:
        info = live('info', timeout=5)
        if info and info.get('ok'):
            info['launched'] = exe
            return info
        time.sleep(1)
    fail('Blender se abrió pero el puente no respondió en %d s.' % a.wait,
         hint='Puede haber otro Blender usando el puerto %d, o Blender muestra un aviso esperando respuesta.' % PORT)


def cmd_spec_build(a):
    try:
        with open(a.spec, encoding='utf-8-sig') as f:
            spec = json.load(f)
    except FileNotFoundError:
        fail('No existe el spec %s' % os.path.abspath(a.spec))
    except ValueError as e:
        fail('El spec %s no es JSON válido: %s' % (a.spec, e))
    spec['_baseDir'] = os.path.dirname(os.path.abspath(a.spec))
    if getattr(a, 'patch', None):
        # resultado de fit: location/scale por nombre de pieza, sobre el spec
        try:
            with open(a.patch, encoding='utf-8-sig') as f:
                patch = json.load(f)
        except (OSError, ValueError) as e:
            fail('No se pudo leer el patch %s: %s' % (a.patch, e))
        patch = patch.get('parts', patch)
        for o in spec.get('objects', []):
            if o.get('name') in patch:
                o.update({k: v for k, v in patch[o['name']].items() if k in ('location', 'scale')})
    return run('build', spec, a)


def cmd_exec(a):
    try:
        with open(a.script, encoding='utf-8-sig') as f:
            code = f.read()
    except FileNotFoundError:
        fail('No existe el script %s' % os.path.abspath(a.script))
    return run('exec', {'code': code, 'filename': os.path.abspath(a.script)}, a)


def cmd_render(a):
    args = {'path': os.path.abspath(a.path), 'preview': a.preview, 'view': a.view, 'engine': a.engine,
            'samples': a.samples, 'percentage': a.percentage, 'camera': a.camera, 'frame': a.frame,
            'animation': a.animation, 'ortho': a.ortho}
    if a.view and ',' in a.view:   # dirección propia: "0.9,-0.6,0.2"
        args['view'] = [float(x) for x in a.view.strip('[]').split(',')]
    if a.retro:
        args['retro'] = {'width': a.retrowidth, 'scale': a.retroscale, 'bits': 5, 'dither': True}
    if a.resolution:
        args['resolution'] = [int(x) for x in re.split('[x,]', a.resolution)]
    if a.frames:
        args['frames'] = [int(x) for x in a.frames.split('-')]
    if a.objects:
        args['objects'] = [x.strip() for x in a.objects.split(',')]
    if a.transparent:
        args['transparent'] = True
    if a.shadowpool:
        args['shadowPool'] = a.shadowpool
    if a.path.lower().endswith('.mp4'):
        args['animation'] = a.animation = True
        if a.sound:
            args['sound'] = leer_json(a.sound) if a.sound.lower().endswith('.json') else os.path.abspath(a.sound)
    elif a.sound:
        fail('-Sound es para un .mp4: -Path toma.mp4')
    seguir = {'resume': a.resume, 'estimate': a.estimate, 'maxMinutes': a.maxminutes,
              'redraw': [int(x) for x in a.redraw.split(',')] if a.redraw else None}
    args.update({k: v for k, v in seguir.items() if v})
    if any(seguir.values()) and not a.animation:
        fail('-Resume, -Estimate, -MaxMinutes y -Redraw son para -Animation.')
    return on_copy('render', {k: v for k, v in args.items() if v not in (None, False)}, a)


def _vista(v):
    return [float(x) for x in v.strip('[]').split(',')] if v and ',' in v else v


def cmd_compare(a):
    refs, vistas = a.reference, a.view or []
    if len(refs) > 1:
        # varias referencias (p. ej. tres cuartos + perfil): una comparación por vista y el promedio
        base, ext = os.path.splitext(os.path.abspath(a.path))
        res = {'ok': True, 'views': []}
        for i, r in enumerate(refs):
            sub = argparse.Namespace(**vars(a))
            sub.reference, sub.view = [r], [vistas[i]] if i < len(vistas) else []
            sub.path = '%s_%d%s' % (base, i + 1, ext)
            sub.fit_view = a.fit_view and i >= len(vistas)
            one = cmd_compare(sub)
            if not one.get('ok'):
                return one
            res['views'].append({'reference': os.path.abspath(r), 'image': one['image'],
                                 'silhouetteIoU': one['alignment'].get('silhouetteIoU'),
                                 'view': one.get('fitView', {}).get('view') or sub.view[:1], 'alignment': one['alignment']})
        ious = [v['silhouetteIoU'] for v in res['views'] if v['silhouetteIoU'] is not None]
        res['meanIoU'] = round(sum(ious) / len(ious), 3) if ious else None
        return res
    ref = os.path.abspath(refs[0])
    if not os.path.exists(ref):
        fail('No existe la referencia %s' % ref)
    view = vistas[0] if vistas else None
    args = {'reference': ref, 'path': os.path.abspath(a.path), 'preview': a.preview, 'view': _vista(view),
            'engine': a.engine, 'samples': a.samples, 'camera': a.camera, 'frame': a.frame, 'ortho': a.ortho}
    if a.objects:
        args['objects'] = [x.strip() for x in a.objects.split(',')]
    args = {k: v for k, v in args.items() if v not in (None, False)}
    if a.no_guides:
        args['guides'] = False
    if a.no_align:
        args['align'] = False
    if a.no_overlay:
        args['overlay'] = False
    if a.fit_view:
        args['fitView'] = True
    if a.holes:
        args['holes'] = a.holes
    return on_copy('compare', args, a)


def cmd_fit(a):
    try:
        with open(a.parts, encoding='utf-8-sig') as f:
            parts = json.load(f)
    except (OSError, ValueError) as e:
        fail('No se pudo leer %s: %s' % (a.parts, e))
    vistas = a.view or []
    refs = []
    for i, r in enumerate(a.reference):
        if not os.path.exists(r):
            fail('No existe la referencia %s' % os.path.abspath(r))
        v = _vista(vistas[i]) if i < len(vistas) else ('fit' if a.fit_view else None)
        refs.append({'path': os.path.abspath(r), 'view': v})
    args = {'references': refs, 'parts': parts, 'budget': a.budget, 'detail': a.detail,
            'resolution': max(320, a.detail * 2), 'colors': a.colors,
            'colorWeight': a.colorweight}
    if a.fit_view:
        args['fitView'] = True
    if a.holes:
        args['holes'] = a.holes
    return run('fit', args, a)


def cmd_import(a):
    args = {'path': os.path.abspath(a.path)}
    if not os.path.exists(args['path']):
        fail('No existe el modelo %s' % args['path'])
    if a.name:
        args['name'] = a.name
    if a.collection:
        args['collection'] = a.collection
    if a.height:
        args['height'] = a.height
    if a.location:
        args['location'] = [float(x) for x in a.location.strip('[]').split(',')]
    if a.rotation:
        args['rotation'] = [float(x) for x in a.rotation.strip('[]').split(',')]
    return run('import', args, a)


# ------------------------------------------------------------------------- Poly Haven

PH_API = 'https://api.polyhaven.com'
PH_TIPOS = {'hdri': 'hdris', 'texture': 'textures', 'model': 'models'}


def _cache_dir():
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~/.cache')
    d = os.path.join(base, 'blender-steroids', 'polyhaven')
    os.makedirs(d, exist_ok=True)
    return d


def _http_json(url):
    import urllib.request
    req = urllib.request.Request(url, headers={'User-Agent': 'blender-steroids/%s' % VERSION})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode('utf-8'))
    except OSError as e:
        fail('No se pudo consultar Poly Haven (%s): %s' % (url, e),
             hint='Revisa la conexión a internet o si el agente corre en un sandbox sin red.')


def _descargar(url, destino):
    import urllib.request
    if os.path.exists(destino) and os.path.getsize(destino) > 0:
        return destino   # ya estaba en la caché
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'blender-steroids/%s' % VERSION})
    tmp = destino + '.part'
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, 'wb') as f:
        shutil.copyfileobj(r, f)
    os.replace(tmp, destino)
    return destino


def _elegir(variantes, res, formatos):
    """De {res: {formato: {url,...}}} elige la resolución pedida (o la más cercana menor) y el formato."""
    orden = ['1k', '2k', '4k', '8k', '16k']
    pedidas = [res] + [r for r in reversed(orden[:orden.index(res)])] + orden[orden.index(res) + 1:]
    for r in pedidas:
        if r in variantes:
            for f in formatos:
                if f in variantes[r]:
                    return r, variantes[r][f]
    return None, None


def cmd_asset(a):
    tipo = PH_TIPOS.get(a.type)
    if not tipo:
        fail('Tipo no válido: %s (hdri, texture o model)' % a.type)
    if a.action == 'search':
        datos = _http_json('%s/assets?t=%s' % (PH_API, tipo))
        q = (a.query or '').lower().split()
        res = []
        for aid, info in datos.items():
            texto = ' '.join([aid, info.get('name', '')] + info.get('categories', []) + info.get('tags', [])).lower()
            if all(w in texto for w in q):
                res.append({'id': aid, 'name': info.get('name'), 'categories': info.get('categories', [])[:5],
                            'tags': info.get('tags', [])[:6], 'downloads': info.get('download_count', 0)})
        res.sort(key=lambda r: -r['downloads'])
        return {'ok': True, 'source': 'Poly Haven (CC0)', 'type': a.type, 'total': len(res), 'results': res[:a.limit]}

    if not a.id:
        fail('Falta --id (búscalo con asset search)')
    files = _http_json('%s/files/%s' % (PH_API, a.id))
    carpeta = os.path.join(_cache_dir(), a.type, a.id)
    out = {'ok': True, 'source': 'Poly Haven (CC0)', 'id': a.id, 'type': a.type, 'folder': carpeta}
    if a.type == 'hdri':
        r, f = _elegir(files.get('hdri', {}), a.res, ['hdr', 'exr'])
        if not f:
            fail('El HDRI %s no tiene archivos descargables' % a.id)
        out['res'] = r
        out['path'] = _descargar(f['url'], os.path.join(carpeta, os.path.basename(f['url'])))
        if a.apply:
            spec = {'scene': {'world': {'hdri': out['path'], 'strength': 1.0}}}
            out['applied'] = run('build', spec, a)
    elif a.type == 'texture':
        claves = {'color': ['Diffuse', 'diff_png', 'Color'], 'normal': ['nor_gl'], 'roughness': ['Rough'],
                  'metallic': ['Metal'], 'ao': ['AO']}
        mapas = {}
        for k, nombres in claves.items():
            for n in nombres:
                if n in files:
                    r, f = _elegir(files[n], a.res, ['jpg', 'png'])
                    if f:
                        mapas[k] = _descargar(f['url'], os.path.join(carpeta, os.path.basename(f['url'])))
                        out['res'] = r
                    break
        if not mapas:
            fail('La textura %s no tiene mapas descargables' % a.id)
        out['maps'] = mapas
        out['material'] = {'name': a.material or a.id, 'maps': mapas, 'textureScale': 2.0}
        if a.apply:
            out['applied'] = run('build', {'materials': [out['material']]}, a)
    else:
        r, f = _elegir(files.get('gltf', {}), a.res, ['gltf'])
        if not f:
            fail('El modelo %s no tiene versión glTF' % a.id)
        out['res'] = r
        principal = _descargar(f['url'], os.path.join(carpeta, os.path.basename(f['url'])))
        for rel, inc in (f.get('include') or {}).items():
            _descargar(inc['url'], os.path.join(carpeta, *rel.split('/')))
        out['path'] = principal
        if a.apply:
            out['applied'] = run('import', {'path': principal, 'name': a.id}, a)
    return out


def leer_json(path):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except FileNotFoundError:
        fail('No existe el spec %s' % os.path.abspath(path))
    except ValueError as e:
        fail('El spec %s no es JSON válido: %s' % (path, e))


def leer_spec(a):
    return leer_json(a.spec)


def cmd_con_spec(a):
    return run(a.cmd, leer_spec(a), a)


def cmd_shots(a):
    spec = leer_spec(a)
    hoja = os.path.abspath(a.sheet) if a.sheet else None
    if hoja and a.file and isinstance(spec, dict):
        spec['_sheet'] = hoja
    res = run('shots', spec, a)
    if hoja and not a.file and res.get('ok') and res.get('shots'):
        h = on_copy('sheet', {'path': hoja}, a)      # en vivo se dibuja sobre una copia: no congela la ventana
        res['sheet'] = h.get('sheet') or h
    return res


def cmd_sound(a):
    args = {'spec': leer_spec(a), 'path': os.path.abspath(a.path)}
    if a.frames:
        args['frames'] = [int(x) for x in a.frames.split('-')]
    return on_copy('sound', args, a)                 # recorre la animación: en vivo, sobre una copia


def cmd_contour(a):
    img = os.path.abspath(a.image)
    if not os.path.exists(img):
        fail('No existe la imagen %s' % img)
    args = {'image': img, 'tolerance': a.tolerance, 'method': a.method, 'side': a.side,
            'threshold': a.threshold, 'height': a.height, 'width': a.width, 'lathe': a.lathe,
            'coefficients': a.coefficients, 'preview': os.path.abspath(a.preview) if a.preview else None,
            'color': a.color, 'colorTolerance': a.color_tolerance,
            'range': [float(x) for x in a.range.strip('[]').split(',')] if a.range else None,
            'strokes': a.strokes, 'thin': a.thin, 'exclude': a.exclude}
    args = {k: v for k, v in args.items() if v not in (None, False)}
    # no toca ninguna escena: siempre en un Blender sin interfaz, sin bloquear el abierto
    return headless('contour', args)


def cmd_check(a):
    args = {'tolerance': a.tolerance}
    if a.animation:
        args['animation'] = True
        if a.frames:
            args['frames'] = [int(x) for x in a.frames.split('-')]
    if a.objects:
        args['objects'] = [x.strip() for x in a.objects.split(',')]
    return run('check', args, a)


def cmd_export(a):
    args = {'path': os.path.abspath(a.path)}
    if a.objects:
        args['objects'] = [x.strip() for x in a.objects.split(',')]
    opciones = {k: getattr(a, k) for k in ('triangles', 'texture', 'lods', 'collision') if getattr(a, k) is not None}
    if a.game:
        args['game'] = opciones
    elif opciones:
        fail('-%s va con -Game (la versión para juegos)' % next(iter(opciones)).capitalize())
    return on_copy('export', args, a)


def _network_drives():
    """Unidades de red de Windows que no responden (PowerShell avisa «InitializeDefaultDrives» por ellas)."""
    if sys.platform != 'win32':
        return []
    import ctypes
    import string
    import threading
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    caidas = []
    for i, letra in enumerate(string.ascii_uppercase):
        if not mask & (1 << i):
            continue
        raiz = letra + ':\\'
        if k32.GetDriveTypeW(raiz) != 4:        # 4 = DRIVE_REMOTE
            continue
        res = {}

        def probar():
            libre = ctypes.c_ulonglong(0)
            res['ok'] = bool(k32.GetDiskFreeSpaceExW(raiz, None, None, ctypes.byref(libre)))
        t = threading.Thread(target=probar, daemon=True)
        t.start()
        t.join(3)                                # una unidad caída puede tardar en fallar
        if not res.get('ok'):
            caidas.append(letra + ':')
    return caidas


def _probe_port():
    """'bridge' si responde blender-steroids, 'other' si otro programa usa el puerto, 'free' si nadie,
    'clave' si es blender-steroids pero no acepta la clave, 'sandbox' si el agente no puede abrir
    conexiones locales."""
    resp = live('ping', timeout=5)
    if resp is None:
        return 'sandbox' if LAST_CONNECT_ERROR == 'sandbox' else 'free'
    if resp.get('auth') is False:
        return 'clave'
    return 'bridge' if resp.get('pong') else 'other'


def cmd_doctor(a):
    checks = []

    def check(name, ok, detail, fix=None, level='error'):
        c = {'check': name, 'ok': bool(ok), 'detail': detail}
        if not ok:
            c['level'] = level
            if fix:
                c['fix'] = fix
        checks.append(c)
        return ok

    check('cli', VERSION is not None, 'blender-cli %s en %s' % (VERSION, ROOT),
          'Falta addon/blender_steroids/version.py: reinstala blender-steroids.')
    w = copy_warning()
    check('copia', w is None, w or 'Es la copia instalada (%s)' % HOME_INSTALL if os.path.isdir(HOME_INSTALL)
          else 'No hay instalación en %s' % HOME_INSTALL,
          'Llama al puente instalado: %s' % os.path.join(HOME_INSTALL, 'bin', 'blender-cli.cmd' if
                                                         sys.platform == 'win32' else 'blender-cli'),
          level='warning')
    check('python', sys.version_info >= (3, 8), '%s (%s)' % (sys.version.split()[0], sys.executable),
          'Instala Python 3.8 o superior, o deja que el lanzador use el que trae Blender.')

    exe = find_blender()
    ver = version_of(exe) if exe else None
    nums = [int(x) for x in re.findall(r'\d+', ver or '0')[:2]] + [0]
    if check('blender', exe, '%s (%s)' % (exe, ver) if exe else 'No encontrado',
             'Instala Blender desde blender.org o define BLENDER_STEROIDS_BLENDER con la ruta del ejecutable.'):
        check('blender-version', nums[:2] >= [4, 2], 'Blender %s' % ver,
              'blender-steroids necesita Blender 4.2 o superior.')

    if ver:
        link = os.path.join(user_addons_dir(ver), 'blender_steroids')
        instalado = os.path.exists(os.path.join(link, '__init__.py'))
        if check('addon', instalado, link if instalado else 'No está en %s' % link,
                 'Ejecuta `setup` para instalarlo y activarlo.', level='warning'):
            check('addon-copia', _same(link, os.path.join(ADDON_DIR, 'blender_steroids')),
                  'El add-on apunta a %s' % os.path.realpath(link),
                  'Ejecuta `setup` desde la copia que quieres usar para reenlazarlo.', level='warning')

    abierto = blender_running()
    estado = _probe_port()
    if estado == 'sandbox':
        check('puerto', False, 'Sin permiso para conectarse a 127.0.0.1:%d' % PORT,
              'El agente corre en un sandbox: vuelve a ejecutar con acceso completo.')
    elif estado == 'other':
        check('puerto', False, 'Otro programa responde en el puerto %d' % PORT,
              'Define BLENDER_STEROIDS_PORT con otro número (igual para Blender y blender-cli) y reabre Blender.')
    elif estado == 'clave':
        check('puente', False, 'El Blender del puerto %d no acepta la clave de %s' % (PORT, puente.ruta_clave(PORT)),
              'Cierra y vuelve a abrir Blender: crea una clave nueva. Si lo abrió otra cuenta de usuario, usa la misma.')
    elif estado == 'free':
        check('puente', False, 'Blender %s, puente sin respuesta en el puerto %d'
              % ('abierto' if abierto else 'cerrado', PORT),
              ('Ese Blender no tiene el add-on activo: reinícialo o actívalo en Preferencias > Complementos.'
               if abierto else 'Ejecuta `launch`, o usa --file para trabajar sin interfaz.'), level='warning')
    else:
        info = live('info', timeout=10) or {}
        check('puente', True, 'Blender %s responde en el puerto %d (archivo: %s)'
              % (info.get('blender'), PORT, info.get('file') or 'sin guardar'))
        if WARNINGS:
            check('puente-version', False, ' '.join(WARNINGS),
                  'Cierra y vuelve a abrir Blender para que cargue el add-on actual.', level='warning')
            WARNINGS.clear()

    caidas = _network_drives()
    check('unidades-red', not caidas,
          'Unidades de red sin respuesta: %s' % ', '.join(caidas) if caidas else 'Sin unidades de red caídas',
          'PowerShell muestra «InitializeDefaultDrives» por ellas: es solo un aviso, el comando funciona. '
          'Para quitarlo, reconecta la red/VPN o borra la unidad (net use X: /delete). En Windows usa '
          'blender-cli.cmd, que no pasa por PowerShell.', level='warning')

    try:
        with tempfile.NamedTemporaryFile(prefix='bs-', delete=True):
            pass
        check('temporal', True, tempfile.gettempdir())
    except OSError as e:
        check('temporal', False, str(e), 'La carpeta temporal no admite escritura: render y export la necesitan.')

    errores = [c for c in checks if not c['ok'] and c.get('level') == 'error']
    avisos = [c for c in checks if not c['ok'] and c.get('level') == 'warning']
    return {'ok': not errores, 'cli': VERSION, 'errors': len(errores), 'warnings_count': len(avisos),
            'checks': checks, 'fixes': [c['fix'] for c in errores + avisos if c.get('fix')]}


class JsonArgumentParser(argparse.ArgumentParser):
    """Errores de argumentos como JSON, no como texto de uso."""

    def error(self, message):
        fail('Argumentos no válidos: %s' % message, usage=self.format_usage().strip())


def main(argv):
    # admite el estilo de ea-cli: -Path, -Spec, -File...
    argv = ['--' + x[1:].lower() if re.fullmatch(r'-[A-Za-z][A-Za-z]+', x) else x for x in argv]
    ap = JsonArgumentParser(prog='blender-cli', description='Puente local con Blender')
    sub = ap.add_subparsers(dest='cmd', parser_class=JsonArgumentParser)

    def p(name, **kw):
        sp = sub.add_parser(name, **kw)
        sp.add_argument('--file', help='trabajar sin interfaz sobre este .blend')
        return sp

    p('status')
    p('doctor')
    p('setup')
    sp = p('launch')
    sp.add_argument('--wait', type=int, default=90)
    p('info')
    sp = p('scene')
    sp.add_argument('--object')
    sp = p('build')
    sp.add_argument('--spec', required=True)
    sp.add_argument('--save')
    sp.add_argument('--patch')
    sp = p('exec')
    sp.add_argument('--script', required=True)
    sp.add_argument('--save')
    sp = p('save')
    sp.add_argument('--path')
    sp = p('open')
    sp.add_argument('--path', required=True)
    sp = p('render')
    sp.add_argument('--path', required=True)
    sp.add_argument('--retro', action='store_true')
    sp.add_argument('--retrowidth', '--retro-width', dest='retrowidth', type=int, default=320)
    sp.add_argument('--retroscale', '--retro-scale', dest='retroscale', type=int, default=4)
    sp.add_argument('--preview', action='store_true')
    sp.add_argument('--view')
    sp.add_argument('--engine')
    sp.add_argument('--samples', type=int)
    sp.add_argument('--resolution')
    sp.add_argument('--percentage', type=int)
    sp.add_argument('--camera')
    sp.add_argument('--frame', type=int)
    sp.add_argument('--animation', action='store_true')
    sp.add_argument('--frames')
    sp.add_argument('--resume', action='store_true', help='con --animation: seguir donde quedó, si la escena no cambió')
    sp.add_argument('--estimate', action='store_true', help='con --animation: dibujar tres fotogramas y decir cuánto falta')
    sp.add_argument('--maxminutes', '--max-minutes', dest='maxminutes', type=float, help='con --animation: parar solo a los N minutos')
    sp.add_argument('--redraw', help='con --animation: rehacer solo estos fotogramas (12,40)')
    sp.add_argument('--sound', help='con --path toma.mp4: el spec de `sound` (.json) o un audio ya hecho')
    sp.add_argument('--shadowpool', '--shadow-pool', dest='shadowpool', choices=['512', '1024', '1536', '2048'],
                    help='EEVEE: memoria para sombras, en MB')
    sp.add_argument('--objects')
    sp.add_argument('--transparent', action='store_true')
    sp.add_argument('--ortho', action='store_true', help='cámara ortográfica (sin perspectiva), justo de frente en las vistas con nombre')
    sp = p('export')
    sp.add_argument('--path', required=True)
    sp.add_argument('--objects')
    sp.add_argument('--game', action='store_true', help='versión para juegos: menos triángulos sin que se note y el desgaste en imágenes')
    sp.add_argument('--triangles', type=int, help='con --game: tope de triángulos de todo el modelo')
    sp.add_argument('--texture', type=int, help='con --game: lado de las imágenes (256 a 4096; 0, ninguna)')
    sp.add_argument('--lods', type=int, help='con --game: copias más ligeras para ver de lejos (1 a 3)')
    sp.add_argument('--collision', nargs='?', const='auto', choices=['auto', 'box', 'capsule', 'hull', 'parts'],
                    help='con --game: formas simples para los choques, en un archivo aparte')
    sp = p('compare')
    sp.add_argument('--reference', required=True, action='append')
    sp.add_argument('--path', required=True)
    sp.add_argument('--view', action='append')
    sp.add_argument('--objects')
    sp.add_argument('--camera')
    sp.add_argument('--engine')
    sp.add_argument('--samples', type=int)
    sp.add_argument('--frame', type=int)
    sp.add_argument('--preview', action='store_true')
    sp.add_argument('--no-guides', '--noguides', dest='no_guides', action='store_true')
    sp.add_argument('--no-align', '--noalign', dest='no_align', action='store_true')
    sp.add_argument('--no-overlay', '--nooverlay', dest='no_overlay', action='store_true')
    sp.add_argument('--fit-view', '--fitview', dest='fit_view', action='store_true')
    sp.add_argument('--holes', choices=['fill', 'keep'], help='huecos cerrados: fill (tapar, por defecto) o keep')
    sp.add_argument('--ortho', action='store_true', help='cámara ortográfica: para comparar con vistas dibujadas o planos')
    sp = p('import')
    sp.add_argument('--path', required=True)
    sp.add_argument('--name')
    sp.add_argument('--collection')
    sp.add_argument('--height', type=float)
    sp.add_argument('--location')
    sp.add_argument('--rotation')
    sp.add_argument('--save')
    sp = p('asset')
    sp.add_argument('action', choices=['search', 'get'])
    sp.add_argument('--type', required=True)
    sp.add_argument('--query')
    sp.add_argument('--limit', type=int, default=10)
    sp.add_argument('--id')
    sp.add_argument('--res', default='1k', choices=['1k', '2k', '4k', '8k'])
    sp.add_argument('--apply', action='store_true')
    sp.add_argument('--material')
    sp.add_argument('--save')
    sp = p('fit')
    sp.add_argument('--reference', required=True, action='append')
    sp.add_argument('--parts', required=True)
    sp.add_argument('--fit-view', '--fitview', dest='fit_view', action='store_true')
    sp.add_argument('--view', action='append')
    sp.add_argument('--budget', type=int, default=400)
    sp.add_argument('--detail', type=int, default=160)
    sp.add_argument('--colors', action='store_true')
    sp.add_argument('--colorweight', '--color-weight', dest='colorweight', type=float, default=0.3)
    sp.add_argument('--holes', choices=['fill', 'keep'])
    sp.add_argument('--save')
    for n in ('walk', 'rig', 'face'):
        sp = p(n)
        sp.add_argument('--spec', required=True)
        sp.add_argument('--save')
    sp = p('shots')
    sp.add_argument('--spec', required=True)
    sp.add_argument('--save')
    sp.add_argument('--sheet', help='una imagen con el principio, el medio y el final de cada plano')
    sp = p('sound')
    sp.add_argument('--spec', required=True)
    sp.add_argument('--path', required=True)
    sp.add_argument('--frames')
    sp = p('contour')
    sp.add_argument('--image', required=True)
    sp.add_argument('--lathe', action='store_true', help='perfil de torno en vez de contornos')
    sp.add_argument('--side', choices=['both', 'left', 'right'])
    sp.add_argument('--tolerance', type=float)
    sp.add_argument('--method', choices=['auto', 'fourier', 'polygon'])
    sp.add_argument('--threshold', type=float)
    sp.add_argument('--height', type=float)
    sp.add_argument('--width', type=float)
    sp.add_argument('--coefficients', action='store_true')
    sp.add_argument('--color', help='#rrggbb: el sujeto es lo de ese color (no lo que se separa del fondo)')
    sp.add_argument('--color-tolerance', '--colortolerance', dest='color_tolerance', type=float)
    sp.add_argument('--range', help='lathe: desde,hasta en fracción del alto (0 = abajo)')
    sp.add_argument('--strokes', action='store_true', help='partes finas (asas, picos, alambres) como trazos para stroke')
    sp.add_argument('--thin', type=float, help='strokes: ancho máximo de una parte fina, en %% del alto (10)')
    sp.add_argument('--exclude', help='strokes: colores #rrggbb (separados por coma) que no son parte de la figura (una base)')
    sp.add_argument('--preview')
    sp = p('check')
    sp.add_argument('--objects')
    sp.add_argument('--tolerance', type=float, default=0.004)
    sp.add_argument('--animation', action='store_true')
    sp.add_argument('--frames')
    a = ap.parse_args(argv)
    w = copy_warning()
    if w and a.cmd != 'doctor':
        WARNINGS.append(w)

    if a.cmd in (None, 'status'):
        res = cmd_status(a)
    elif a.cmd == 'doctor':
        res = cmd_doctor(a)
    elif a.cmd == 'setup':
        res = cmd_setup(a)
    elif a.cmd == 'launch':
        res = cmd_launch(a)
    elif a.cmd == 'info':
        res = run('info', {}, a)
    elif a.cmd == 'scene':
        res = run('scene', {'object': a.object} if a.object else {}, a)
    elif a.cmd == 'build':
        res = cmd_spec_build(a)
    elif a.cmd == 'exec':
        res = cmd_exec(a)
    elif a.cmd == 'save':
        res = run('save', {'path': os.path.abspath(a.path)} if a.path else {}, a)
    elif a.cmd == 'open':
        if a.file:
            fail('open es para el Blender abierto; con --file ya trabajas sobre ese archivo.')
        res = run('open', {'path': os.path.abspath(a.path)}, a)
    elif a.cmd == 'render':
        res = cmd_render(a)
    elif a.cmd == 'contour':
        res = cmd_contour(a)
    elif a.cmd == 'compare':
        res = cmd_compare(a)
    elif a.cmd == 'check':
        res = cmd_check(a)
    elif a.cmd == 'fit':
        res = cmd_fit(a)
    elif a.cmd == 'import':
        res = cmd_import(a)
    elif a.cmd in ('walk', 'rig', 'face'):
        res = cmd_con_spec(a)
    elif a.cmd == 'shots':
        res = cmd_shots(a)
    elif a.cmd == 'sound':
        res = cmd_sound(a)
    elif a.cmd == 'asset':
        res = cmd_asset(a)
    else:
        res = cmd_export(a)
    out(res, 0 if res.get('ok') else 1)


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except SystemExit:
        raise
    except KeyboardInterrupt:
        out({'ok': False, 'error': 'Interrumpido.'}, 130)
    except BaseException as e:   # toda salida es JSON, también lo inesperado
        import traceback
        out({'ok': False, 'error': '%s: %s' % (type(e).__name__, e),
             'hint': 'Error inesperado de blender-cli. Ejecuta `doctor`; si persiste, abre un issue con este trace.',
             'trace': traceback.format_exc()[-3000:]}, 1)

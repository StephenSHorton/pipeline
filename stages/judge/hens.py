"""Judge pictures for one asset (milestone A1's sheets), drawn by the patched Jolteon (tools/jolteon).

  python -B hens.py --settings examples/hen/judge.json --today old.glb --new hen.glb --full hen_full.glb --flat hen_flat.glb \
                    --paint painted_dense.glb --out DIR          (PIPELINE_JOLTEON = the patched jolteon binary)

The camera target and distance, the views, lights, close-ups and feather shots are the asset's own (--settings); the
helpers here know no asset. Scenes and pictures go to DIR. Settings as in the M3 trial: no denoise, FXAA, sharpening or
bloom, one sample, standard tone."""
import subprocess, math, re, io, sys, os, json, struct, shutil
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0, str(Path(__file__).resolve().parent))
from glbread import glb
JOLTEON = Path(os.environ.get('PIPELINE_JOLTEON', 'jolteon'))
R = W = TODAY = NEW = FULL = FLAT = DENSE = PAINT = None; MAT = {}
C = LONG = None; VIEWS = LIGHTS = CLOSE = FEATHERS = None; DENSE_LABEL = 'dense'
def load(settings):
    """the asset's camera target, distance and shots (a judge.json)"""
    global C, LONG, VIEWS, LIGHTS, CLOSE, FEATHERS, DENSE_LABEL
    j = json.loads(Path(settings).read_text()); C = tuple(j['target']); LONG = j['distance']   # one camera target and distance for every version
    VIEWS = j.get('views', {}); LIGHTS = {k: tuple(v) for k, v in j.get('lights', {}).items()}
    CLOSE = {k: (v[0], v[1], v[2], tuple(v[3])) for k, v in j.get('closeups', {}).items()}
    FEATHERS = [(n, (v['at'][0], v['at'][1], v['at'][2], tuple(v['at'][3])), tuple(v['light_az'])) for n, v in j.get('feathers', {}).items()]
    DENSE_LABEL = j.get('dense_label', 'dense'); MAT.update(j.get('materials', {}))
def eye(th, phi=1.2, mul=2.05, at=None): at = C if at is None else at; r = LONG*mul; return (at[0]+r*math.sin(phi)*math.sin(th), at[1]+r*math.cos(phi), at[2]+r*math.sin(phi)*math.cos(th))
zup = lambda v: '(%.6f,%.6f,%.6f)' % (v[0], -v[2], v[1])
def cam(th, phi=1.2, mul=2.05, at=None, fov=35): at = C if at is None else at; return f'camera(fov={fov}, pos={zup(eye(th, phi, mul, at))}, target={zup(at)})'
ENV = 'env("solid", color=(0.06,0.06,0.07))'
def sun(az, el, p=3., c=(1, .97, .92)): return f'sun_light("s{round(az*10)}", az={az:.3f}, el={el}, power={p}, color=({c[0]},{c[1]},{c[2]}), angle=1.0)'
RIG3 = '\n'.join([ENV, sun(40, 45, 2.6, (1., .93, .8)), sun(-60, 20, .9, (.7, .8, 1.)), sun(170, 35, 1.8, (.85, .95, 1.))])
GREY = 'base=rgb(0.6,0.6,0.6)'; NRM = 'n=normal; base=rgb(0,0,0); rough=1; e=n*0.5+0.5; emission=e*e'; ALB = 'emission=base; base=rgb(0,0,0); rough=1'
def scene(f, camera, lights, shader=None, res=480, extra=''):
    m = f' | mat("look", from="{MAT.get(f, "baked")}"{extra}, shader="{shader}")' if shader else ''
    return f'hen = import("{f}", as="hen"){m}\nclear_lights()\n{lights}\n{camera}\nrender(engine="realtime", res=({res},{res}), taa=1, fxaa=false, sharpen=0, bloom=0, denoise="off", tone="standard", strict=false)\n'
class Worker:
    def __init__(s): s.p = subprocess.Popen([str(JOLTEON), 'eval-worker', '--backend', 'gpu', '--no-strict'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=W); assert s.read() == 'READY'
    def read(s):
        b = b''
        while (c := s.p.stdout.read(1)) != b'\0':
            if not c: raise RuntimeError('worker died: '+b.decode())
            b += c
        return b.decode()
    def draw(s, code, out):
        f = W/'scene.jolt'; f.write_text(code); s.p.stdin.write(f'{f}\0{out}\0'.encode()); s.p.stdin.flush(); r = s.read()
        if r.startswith('ERR'): raise RuntimeError(r)
        return Image.open(out).convert('RGB')
def write_glb(path, name, P, N, UV, F, png=None):
    """a plain one-mesh GLB, nearest sampler, for pictures only"""
    d = [P.astype('<f4').tobytes(), N.astype('<f4').tobytes(), UV.astype('<f4').tobytes(), F.astype('<u4').tobytes()]+([png+b'\0'*(-len(png) % 4)] if png else []); o = np.cumsum([0]+[len(x) for x in d]).tolist()
    j = dict(asset=dict(version='2.0'), scene=0, scenes=[dict(nodes=[0])], nodes=[dict(mesh=0)], meshes=[dict(primitives=[dict(attributes=dict(POSITION=0, NORMAL=1, TEXCOORD_0=2), indices=3, material=0)])], buffers=[dict(byteLength=o[-1])],
        materials=[dict(name=name, pbrMetallicRoughness=dict(metallicFactor=0., roughnessFactor=1., **(dict(baseColorTexture=dict(index=0)) if png else {})))], bufferViews=[dict(buffer=0, byteOffset=a, byteLength=len(x)) for a, x in zip(o, d)],
        accessors=[dict(bufferView=0, componentType=5126, count=len(P), type='VEC3', min=P.min(0).tolist(), max=P.max(0).tolist()), dict(bufferView=1, componentType=5126, count=len(P), type='VEC3'), dict(bufferView=2, componentType=5126, count=len(P), type='VEC2'), dict(bufferView=3, componentType=5125, count=F.size, type='SCALAR')])
    if png: j |= dict(images=[dict(bufferView=4, mimeType='image/png')], samplers=[dict(magFilter=9728, minFilter=9728)], textures=[dict(sampler=0, source=0)])
    s = json.dumps(j).encode(); s += b' '*(-len(s) % 4); b = b''.join(d); Path(path).write_bytes(struct.pack('<4sII', b'glTF', 2, 28+len(s)+len(b))+struct.pack('<I4s', len(s), b'JSON')+s+struct.pack('<I4s', len(b), b'BIN\0')+b)
def make_dense():
    """the painted dense mesh with smooth normals from its welded shape (its file has none, and Jolteon then shades it wrongly); texture cut to 1024 px"""
    J, p, B = glb(PAINT); p = p[0]; P, F, UV = p['POSITION'], p['F'], p['TEXCOORD_0']; _, w = np.unique(P, axis=0, return_inverse=True); w = w.ravel()
    g = np.cross(P[F[:, 1]]-P[F[:, 0]], P[F[:, 2]]-P[F[:, 0]]); N = np.zeros((w.max()+1, 3)); [np.add.at(N, w[F[:, k]], g) for k in range(3)]; N = N[w]; N /= np.linalg.norm(N, axis=1, keepdims=True)+1e-20
    v = J['bufferViews'][J['images'][0]['bufferView']]; im = Image.open(io.BytesIO(B[v['byteOffset']:v['byteOffset']+v['byteLength']])).convert('RGB').resize((1024, 1024), Image.BOX); f = io.BytesIO(); im.save(f, 'PNG'); write_glb(DENSE, 'dense', P, N, UV, F, f.getvalue())
FONT = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 17)
def sheet(tiles, cols, rows, out, left=150, top=30):
    h = tiles[0][0].height; w = tiles[0][0].width; im = Image.new('RGB', (left+len(cols)*(w+4), top+len(rows)*(h+4)), (24, 24, 26)); d = ImageDraw.Draw(im)
    for j, t in enumerate(cols): d.text((left+j*(w+4)+6, 6), t, (235, 235, 200), FONT)
    for i, t in enumerate(rows):
        d.multiline_text((8, top+i*(h+4)+h//2-20), t, (235, 235, 200), FONT)
        for j, x in enumerate(tiles[i]): im.paste(x, (left+j*(w+4), top+i*(h+4)))
    im.save(out); print(out, im.size)
deg = math.degrees
LOOKS = {'colour': None, 'grey': GREY}
if __name__ == '__main__':
    import argparse; ap = argparse.ArgumentParser(); A_ = ap.add_argument
    A_('--settings', required=True, help="the asset's judge.json"); A_('--today', required=True, help='the version to compare against'); A_('--new', required=True)
    A_('--full', required=True, help='the same cut at relief 1'); A_('--flat', required=True, help='the same cut at relief 0'); A_('--paint', required=True, help='the painted dense mesh'); A_('--out', required=True)
    a = ap.parse_args(); load(a.settings); R = Path(a.out); W = R/'work'; TODAY, NEW, FULL, FLAT, PAINT = map(Path, (a.today, a.new, a.full, a.flat, a.paint)); DENSE = W/'dense.glb'
    MAT[TODAY] = MAT.pop('today', 'baked'); MAT[DENSE] = 'dense'   # the rest are called "baked"
    PAIR = {'today': TODAY, 'new': NEW}
    for d in ('work', 'sweep', 'turn', 'maps_only'): (R/d).mkdir(parents=True, exist_ok=True)
    make_dense(); w = Worker(); tmp = W/'tmp.png'; w.draw(scene(NEW, cam(2.2), RIG3), tmp)
    t = []; rows = []
    for v, th in VIEWS.items():
        for l, (a, e) in LIGHTS.items():
            t.append([w.draw(scene(f, cam(th), ENV+'\n'+sun(deg(th)+a, e), s), tmp) for s in LOOKS.values() for f in PAIR.values()]); rows.append(v.replace(' three', '\nthree')+'\n'+l.replace(', ', ',\n'))
    sheet(t, ['today, colour', 'new, colour', 'today, grey', 'new, grey'], rows, R/'three_light.png')
    for look, s in LOOKS.items():
        for n, f in PAIR.items():
            for i in range(12): w.draw(scene(f, cam(2.2), ENV+'\n'+sun(i*30, 30), s), R/f'sweep/{look}-{n}-{i:02d}.png')
            for i in range(24): w.draw(scene(f, cam(i*2*math.pi/24), RIG3, s), R/f'turn/{look}-{n}-{i:02d}.png')
        for n, f in (('flat', FLAT), ('full', FULL)):      # the same new cut at relief 0 and 1: what the normal map alone does
            for i in range(12): w.draw(scene(f, cam(2.2), ENV+'\n'+sun(i*30, 30), s), R/f'maps_only/{look}-{n}-{i:02d}.png')
    t = []
    for at in CLOSE.values():
        l = '\n'.join([ENV, sun(deg(at[0])-50, 40, 2.8), sun(deg(at[0])+70, 15, .9, (.75, .85, 1.))]); t.append([w.draw(scene(f, cam(*at), l, s, 440), tmp) for s in LOOKS.values() for f in (TODAY, NEW, DENSE)])
    sheet(t, [f'{n}, {s}' for s in LOOKS for n in ('today', 'new', DENSE_LABEL)], [k.replace(', ', ',\n').replace(' (', '\n(') for k in CLOSE], R/'closeups.png')
    # feather clumps: wing and tail, the light moving round, beside the dense mesh in the same light
    for part, at, az in FEATHERS:
        t = [[w.draw(scene(f, cam(*at), ENV+'\n'+sun(a, 30), s, 400), tmp) for a in az] for s, f in ((GREY, TODAY), (GREY, FLAT), (GREY, NEW), (GREY, FULL), (GREY, DENSE), (None, TODAY), (None, NEW))]
        sheet(t, [f'light at {a}' for a in az], ['today, grey', 'new cut, grey\nrelief 0', 'new, grey\nhalf relief', 'new cut, grey\nrelief 1', 'dense, grey', 'today,\ncolour', 'new, colour'], R/f'feathers_{part}.png')
    for i in range(12): w.draw(scene(DENSE, cam(2.2), ENV+'\n'+sun(i*30, 30), GREY), R/f'maps_only/grey-dense-{i:02d}.png')
    O = lambda d, look, n, i: Image.open(R/f'{d}/{look}-{n}-{i:02d}.png')
    sheet([[O('sweep', k, n, i) if n in PAIR else O('maps_only', k, n, i) for i in (2, 4, 5, 6, 8, 10)] for k in LOOKS for n in ('today', 'flat', 'new')], [f'light at {i*30}' for i in (2, 4, 5, 6, 8, 10)], [f'{k}\n{n}' for k in LOOKS for n in ('today', 'new cut,\nrelief 0', 'new cut,\nhalf relief')], R/'sweep_sheet.png')
    sheet([[O('turn', k, n, i) for i in range(0, 24, 4)] for k in LOOKS for n in PAIR], [f'turn {i*15}' for i in range(0, 24, 4)], [f'{k}\n{n}' for k in LOOKS for n in PAIR], R/'turn_sheet.png')

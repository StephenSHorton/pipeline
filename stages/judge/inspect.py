"""Check a finished game GLB from the file alone.  inspect.py model.glb [--max-tris 1107] [--size 256]
Prints one line per check and exits 1 if any fails. Metal is always looked at, with the one rule in
stages/common/metal.py: `ok no metal`, else a `warn` (inspect cannot see which parts are declared metal)."""
import sys, os
_here = os.path.dirname(os.path.abspath(__file__))
if __name__ != '__main__':
    # This file shares its name with Python's own `inspect`, which numpy imports. When a script beside it asks for that one, hand it over.
    import importlib.util
    _s = importlib.util.spec_from_file_location('inspect', os.path.join(os.path.dirname(os.__file__), 'inspect.py'))
    _m = importlib.util.module_from_spec(_s); sys.modules[__name__] = _m; _s.loader.exec_module(_m)
else:
    sys.path = [p for p in sys.path if os.path.abspath(p or '.') != _here]
    sys.path.insert(0, os.path.join(os.path.dirname(_here), 'common'))
    import argparse, io, json, struct
    import numpy as np
    from PIL import Image
    from metal import metal_from, metal_line
    ap = argparse.ArgumentParser(); ap.add_argument('file'); ap.add_argument('--max-tris', type=int, default=1107); ap.add_argument('--size', type=int, default=256); ap.add_argument('--roughness-map', action='store_true', help='also ask for a roughness texture, and look at what is in it')
    ap.add_argument('--source', help='the dense mesh this was cut from: pieces that are separate parts there are not a fault')
    ap.add_argument('--chips', type=float, default=0.0, help="share of the surface small loose chips may have together (a tree's leaves; stages/common/kinds.py)")
    a = ap.parse_args(); bad = 0
    def check(ok, what):
        global bad
        bad += not ok; print(('  ok    ' if ok else '  FAIL  ') + what)
    b = open(a.file, 'rb').read(); magic, ver, total = struct.unpack_from('<4sII', b); n = struct.unpack_from('<I', b, 12)[0]
    J = json.loads(b[20:20+n]); B = b[28+n:]
    print(a.file); check(magic == b'glTF' and ver == 2 and total == len(b), f'GLB 2.0, {len(b)} bytes, length field matches')
    def acc(i):
        x = J['accessors'][i]; v = J['bufferViews'][x['bufferView']]; k = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[x['type']]
        dt = np.dtype({5126: '<f4', 5125: '<u4', 5123: '<u2', 5121: 'u1'}[x['componentType']]); st = v.get('byteStride', dt.itemsize*k); o = v.get('byteOffset', 0)+x.get('byteOffset', 0)
        return np.ndarray((x['count'], k), dt, B, o, (st, dt.itemsize)).copy()
    prims = [p for m in J['meshes'] for p in m['primitives']]
    check(len(J['meshes']) == 1 and len(prims) == 1 and sum('mesh' in x for x in J['nodes']) == 1, f"one mesh, one primitive, one node using it (found {len(J['meshes'])}, {len(prims)})")
    p = prims[0]; A = p['attributes']; I = acc(p['indices']).ravel().astype(int); tris = sum(J['accessors'][q['indices']]['count'] for q in prims)//3
    check(p.get('mode', 4) == 4 and 0 < tris <= a.max_tris, f'{tris} triangles, limit {a.max_tris}')
    used = {i for q in prims for i in [*q['attributes'].values(), q['indices']]}; P = acc(A['POSITION'])
    # a rigged master's skin and clips are not mesh data: their accessors count as used (the edit worker's saves, D36)
    rig = {s['inverseBindMatrices'] for s in J.get('skins', []) if 'inverseBindMatrices' in s} | {x for an in J.get('animations', []) for sm in an['samplers'] for x in (sm['input'], sm['output'])}
    check(set(range(len(J['accessors']))) == used | rig and not (rig & {q['indices'] for q in prims}) and len(P) <= 3*tris, f"no dense mesh inside: every accessor belongs to this primitive{' or its skin and clips' if rig else ''}, {len(P)} vertices")
    if rig:
        # each skin and clip accessor is the shape a skin or a clip has, so no mesh hides in one: the skin's matrices one
        # MAT4 per joint; a clip's times one SCALAR each, rising, and its values one per time (three for cubic spline) of
        # a turn, a move or a scale; and no one channel with more keys than 120 a second for 600 s (the edit worker's
        # longest clip)
        A_ = J['accessors']; joints = sum(len(s_['joints']) for s_ in J.get('skins', []))
        shaped = all(A_[s_['inverseBindMatrices']]['type'] == 'MAT4' and A_[s_['inverseBindMatrices']]['count'] == len(s_['joints']) for s_ in J.get('skins', []) if 'inverseBindMatrices' in s_)
        keys = 0
        for an in J.get('animations', []):
            for sm in an['samplers']:
                i_, o_ = A_[sm['input']], A_[sm['output']]; t_ = acc(sm['input']).ravel()
                per = 3 if sm.get('interpolation') == 'CUBICSPLINE' else 1
                shaped &= i_['type'] == 'SCALAR' and o_['type'] in ('VEC3', 'VEC4', 'SCALAR') and o_['count'] == per * i_['count'] and i_['count'] <= 120 * 600 + 1 and bool(np.all(np.diff(t_) > 0)); keys += i_['count']
        check(shaped, f"the skin and clips hold only skin and clip data ({joints} joints, {keys} keys)")
    used |= rig
    vs = {J['accessors'][i]['bufferView'] for i in used} | {x['bufferView'] for x in J.get('images', []) if 'bufferView' in x}; nb = sum(J['bufferViews'][v]['byteLength'] for v in vs)
    check(len(vs) == len(J['bufferViews']) and len(B)-nb < 4*len(vs)+4, f'no unexplained bytes ({len(B)-nb} of padding)')
    # pieces: weld by position, then join triangles that share a welded vertex / a welded edge
    _, w = np.unique(P, axis=0, return_inverse=True); F = w.ravel()[I].reshape(-1, 3); par = list(range(len(F)))
    def find(i):
        while par[i] != i: par[i] = par[par[i]]; i = par[i]
        return i
    E = {}
    for i, t in enumerate(F):
        for x, y in ((0, 1), (1, 2), (2, 0)): E.setdefault(tuple(sorted((t[x], t[y]))), []).append(i)
    for l in E.values():
        for x in l[1:]: par[find(x)] = find(l[0])
    pieces = len({find(i) for i in range(len(F))}); cnt = np.array([len(l) for l in E.values()])
    apart = ''
    if pieces > 1 and a.source:
        from importlib import util; from pieces import cut_loose
        g = util.spec_from_file_location('glbread', os.path.join(_here, 'glbread.py')); r = util.module_from_spec(g); g.loader.exec_module(r); _, sp, _ = r.glb(a.source); o = np.cumsum([0]+[len(x['POSITION']) for x in sp])
        loose = cut_loose(P.astype(float), I.reshape(-1, 3), np.array([find(i) for i in range(len(F))]), np.concatenate([x['POSITION'] for x in sp]).astype(float), np.concatenate([x['F']+k for x, k in zip(sp, o)]), a.chips)
        apart = f': {loose} cut loose or only a chip' if loose else (': each is a separate part of the source too' if not a.chips else f': each is a separate part of the source, or a small chip among the leaves (together at most {a.chips:.0%} of the surface), too')
    check(pieces == 1 or apart.endswith('too'), f'{pieces} piece(s), joined across shared edges{apart}'); check((cnt == 2).all(), f'closed surface: {(cnt == 1).sum()} open edges, {(cnt > 2).sum()} edges with more than two triangles')
    need = {'POSITION', 'NORMAL', 'TEXCOORD_0', 'TANGENT'}; check(need <= set(A), 'has '+', '.join(sorted(A)))
    if 'TANGENT' in A:
        N, T = acc(A['NORMAL']), acc(A['TANGENT']); d = abs(np.linalg.norm(T[:, :3], axis=1)-1).max(); check(d < 1e-4 and bool(np.isfinite(T).all()), f'tangents are unit length (off by at most {d:.1e})')
        check(bool(np.isin(T[:, 3], (-1., 1.)).all()), f'tangent w is +1 or -1: {sorted(set(T[:, 3].tolist()))}'); d = abs((T[:, :3]*N).sum(1)).max(); check(d < 1e-3, f'tangents lie square to the normals (dot at most {d:.1e})')
        U = acc(A['TEXCOORD_0'])[I].reshape(-1, 3, 2).astype(float); Q = P[I].reshape(-1, 3, 3).astype(float); u, v = U[:, 1]-U[:, 0], U[:, 2]-U[:, 0]; det = u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0]
        up = -((Q[:, 2]-Q[:, 0])*u[:, :1]-(Q[:, 1]-Q[:, 0])*v[:, :1])/np.where(det == 0, 1, det)[:, None]; k = I[::3]; s = (np.cross(N[k], T[k, :3])*T[k, 3:]*up).sum(1)
        check(bool((s > 0).all()), f'green points up the image (glTF convention) on {(s > 0).sum()} of {len(s)} triangles'); check(U.min() >= 0 and U.max() <= 1, f'UVs inside the image ({U.min():.4f} to {U.max():.4f})')
    mats = J.get('materials', []); check(len(mats) == 1 and p.get('material') == 0, f'{len(mats)} material'); m = mats[0]; pbr = m.get('pbrMetallicRoughness', {})
    for name, slot in (('baseColor', pbr.get('baseColorTexture')), ('normal', m.get('normalTexture')), ('occlusion', m.get('occlusionTexture')), *([('metallicRoughness', pbr.get('metallicRoughnessTexture'))] if a.roughness_map else [])):
        if slot is None: check(False, name+' texture is missing'); continue
        t = J['textures'][slot['index']]; im = J['images'][t['source']]; v = J['bufferViews'][im['bufferView']]; o = v.get('byteOffset', 0); px = np.asarray(Image.open(io.BytesIO(B[o:o+v['byteLength']])).convert('RGB')); s = J.get('samplers', [])[t['sampler']] if 'sampler' in t else {}
        check(px.shape[:2] == (a.size, a.size), f'{name} texture {px.shape[1]}x{px.shape[0]}, {len(np.unique(px.reshape(-1, 3), axis=0))} different colours')
        check(s.get('magFilter') == 9728 and s.get('minFilter') == 9728, f"{name} sampler is nearest, no mipmaps ({s.get('magFilter')}, {s.get('minFilter')})")
        if name == 'metallicRoughness':
            g = px[..., 1]/255*pbr.get('roughnessFactor', 1); v_, c_ = np.unique(px[..., 1], return_counts=True); top = c_.argsort()[::-1][:8]
            check(g.max()-g.min() > .02 and g.min() >= .04, f'roughness runs from {g.min():.2f} to {g.max():.2f}: '+', '.join(f'{v_[q]/255*pbr.get("roughnessFactor", 1):.2f} on {c_[q]/g.size:.1%}' for q in sorted(top)))
            check(t['sampler'] == J['textures'][pbr['baseColorTexture']['index']].get('sampler') and slot.get('texCoord', 0) == 0, 'same sampler and UVs as the colour')
            if pbr.get('metallicFactor', 1) != 0 and px[..., 2].max() == 0: print('  note  metallicFactor is not 0, the zero sits in the blue channel: valid, but a game that ignores the texture would show metal')
    mr = pbr.get('metallicRoughnessTexture'); mt = J['textures'][mr['index']] if mr else None; mi = J['images'][mt['source']] if mt else None
    if mi is not None and 'bufferView' in mi: v = J['bufferViews'][mi['bufferView']]; o = v.get('byteOffset', 0); blue = np.asarray(Image.open(io.BytesIO(B[o:o+v['byteLength']])).convert('RGB'))[..., 2]
    else: blue = None
    r = metal_from(blue, pbr.get('metallicFactor', 1)); print(('  ok    ' if r['share'] == 0 else '  warn  ') + metal_line(r))
    print(f"  note  metallicFactor {pbr.get('metallicFactor', 'absent (means 1)')}, roughnessFactor {pbr.get('roughnessFactor', 'absent (means 1)')}; bake settings {json.dumps(J['asset'].get('extras', {}).get('sculta_bake'))}")
    print(f'  {"FAILED "+str(bad)+" check(s)" if bad else "PASS"}'); sys.exit(bad > 0)

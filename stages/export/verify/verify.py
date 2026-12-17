"""Independent checker for the a3 hen exports (M9 master, M10 s&box / Unreal / Roblox).

Shares no code with stages/export/master, sbox, unreal or roblox: its own GLB reader,
OBJ reader, texture rules and landmark finder. Read-only on every input.

usage: python -B verify.py EXPORT_DIR [A1_GLB] [--height METRES]   (the real height the engine files were written at)
"""
import io, json, struct, sys
from pathlib import Path
import numpy as np
from PIL import Image

RESULTS = []


def rec(ok, name, msg):
    ok = None if ok is None else bool(ok)
    RESULTS.append((ok, name, msg))
    print(("ok   " if ok is True else "FAIL " if ok is False else "note ") + f"[{name}] {msg}")


# ---------------------------------------------------------------- GLB reader
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


class GLB:
    def __init__(self, path):
        b = Path(path).read_bytes()
        self.raw = b
        assert b[:4] == b"glTF" and struct.unpack("<I", b[4:8])[0] == 2
        jl, jt = struct.unpack("<II", b[12:20])
        assert jt == 0x4E4F534A
        self.json_bytes = b[20:20 + jl]
        self.j = json.loads(self.json_bytes)
        o = 20 + jl
        if o < len(b):
            bl, bt = struct.unpack("<II", b[o:o + 8])
            assert bt == 0x004E4942
            self.bin = b[o + 8:o + 8 + bl]
        else:
            self.bin = b""

    def view(self, i):
        bv = self.j["bufferViews"][i]
        o = bv.get("byteOffset", 0)
        return self.bin[o:o + bv["byteLength"]], bv.get("byteStride")

    def acc(self, i):
        a = self.j["accessors"][i]
        data, stride = self.view(a["bufferView"])
        dt = np.dtype(CT[a["componentType"]])
        n = NC[a["type"]]
        o = a.get("byteOffset", 0)
        if stride and stride != dt.itemsize * n:
            rows = [np.frombuffer(data, dt, n, o + k * stride) for k in range(a["count"])]
            arr = np.array(rows)
        else:
            arr = np.frombuffer(data, dt, a["count"] * n, o).reshape(a["count"], n)
        return arr.astype(np.float64) if n > 1 else arr.reshape(-1).astype(np.int64)

    def prim(self):
        assert len(self.j["meshes"]) == 1 and len(self.j["meshes"][0]["primitives"]) == 1
        p = self.j["meshes"][0]["primitives"][0]
        at = p["attributes"]
        out = {k: self.acc(v) for k, v in at.items()}
        out["idx"] = self.acc(p["indices"]).reshape(-1, 3)
        return out

    def image(self, tex_index):
        t = self.j["textures"][tex_index]
        im = self.j["images"][t["source"]]
        data, _ = self.view(im["bufferView"])
        return np.asarray(Image.open(io.BytesIO(data)).convert("RGBA")), self.j["samplers"][t["sampler"]] if "sampler" in t else None


def png(path):
    im = Image.open(path)
    return im.mode, np.asarray(im)


# ---------------------------------------------------------------- helpers
def fit_linear(A, B):
    """Least-squares B ~ A @ M.T + t; returns M, t, max residual."""
    X = np.hstack([A, np.ones((len(A), 1))])
    sol, *_ = np.linalg.lstsq(X, B, rcond=None)
    M = sol[:3].T
    t = sol[3]
    res = np.abs(X @ sol - B).max()
    return M, t, res


def blocks_uniform(img, k):
    h, w = img.shape[:2]
    c = img.reshape(h // k, k, w // k, k, -1)
    first = c[:, :1, :, :1]
    return bool((c == first).all()), c[:, 0, :, 0]


def tri_normals(P, idx):
    a, b, c = P[idx[:, 0]], P[idx[:, 1]], P[idx[:, 2]]
    return np.cross(b - a, c - a)


def winding_agree(P, N, idx):
    fn = tri_normals(P, idx)
    vn = N[idx].sum(1)
    return float(((fn * vn).sum(1) > 0).mean())


# ---------------------------------------------------------------- master
def main(export_dir, a1_glb, height=None):
    ed = Path(export_dir)
    m = GLB(ed / "master.glb")
    asset = json.loads((ed / "asset.json").read_text())
    mp = m.prim()
    P, N, T, UV, idx = mp["POSITION"], mp["NORMAL"], mp["TANGENT"], mp["TEXCOORD_0"], mp["idx"]
    grow = height / (P[:, 1].max() - P[:, 1].min()) if height else 1.0  # engine files only; the master keeps its size
    mat = m.j["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    base, s0 = m.image(pbr["baseColorTexture"]["index"])
    nrm, s1 = m.image(mat["normalTexture"]["index"])
    occ, s2 = m.image(mat["occlusionTexture"]["index"])
    mr, s3 = m.image(pbr["metallicRoughnessTexture"]["index"])
    rec(len(idx) == 1106, "master.tris", f"{len(idx)} triangles, {len(P)} vertices")
    rec(all(s and s.get("magFilter") == 9728 and s.get("minFilter") == 9728 for s in (s0, s1, s2, s3)), "master.nearest", "all four samplers NEAREST/NEAREST")
    rec(int(mr[..., 2].max()) == 0 and pbr.get("metallicFactor") == 0, "master.metal", f"metallicFactor {pbr.get('metallicFactor')}, MR blue max {mr[...,2].max()}")

    # compare with a1 source byte by byte
    if a1_glb:
        a = GLB(a1_glb)
        diff = [i for i, (x, y) in enumerate(zip(a.raw, m.raw)) if x != y]
        rec(len(a.raw) == len(m.raw) and a.bin == m.bin and len(diff) == 1, "master.vs_a1",
            f"same length {len(a.raw)==len(m.raw)}, bin identical {a.bin==m.bin}, {len(diff)} byte(s) differ at {diff[:5]}; "
            f"a1 metallicFactor {a.j['materials'][0]['pbrMetallicRoughness'].get('metallicFactor')} -> {pbr.get('metallicFactor')}")
        ja, jm = json.loads(a.json_bytes), json.loads(m.json_bytes)
        ja["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] = 0.0
        rec(ja == jm, "master.json_rest", "JSON equal apart from metallicFactor")

    # ---- landmarks: sample colour per vertex (nearest, glTF UV origin top-left)
    H, W = base.shape[:2]
    px = np.clip((UV[:, 0] * W).astype(int), 0, W - 1)
    py = np.clip((UV[:, 1] * H).astype(int), 0, H - 1)
    col = base[py, px, :3].astype(int)
    r, g, b = col[:, 0], col[:, 1], col[:, 2]
    red = (r > 120) & (g < 90) & (b < 90)
    yellow = (r > 150) & (g > 100) & (b < 90) & (r - b > 90)
    ymin, ymax = P[:, 1].min(), P[:, 1].max()
    head = P[:, 1] > ymin + 0.6 * (ymax - ymin)
    rec(None, "landmark.colours", f"red verts {red.sum()} (mean z {P[red,2].mean():+.3f}, mean y {P[red,1].mean():.3f}); "
        f"yellow verts {yellow.sum()} (high ones {(yellow&head).sum()}, mean z {P[yellow&head,2].mean() if (yellow&head).any() else float('nan'):+.3f})")
    # beak = yellow vertices in the head region; beak tip = the one farthest from body centre horizontally
    c = P.mean(0)
    beak_set = np.where(yellow & head)[0]
    if len(beak_set) == 0:
        beak_set = np.where(red & head)[0]
    hd = np.hypot(P[beak_set, 0] - c[0], P[beak_set, 2] - c[2])
    beak = int(beak_set[np.argmax(hd)])
    fwd = P[beak] - c
    fwd[1] = 0
    fwd /= np.linalg.norm(fwd)
    # tail tip: farthest vertex behind, in the upper half
    upper = np.where(P[:, 1] > ymin + 0.4 * (ymax - ymin))[0]
    back = (P[upper] - c) @ -fwd
    tail = int(upper[np.argmax(back)])
    comb_set = np.where(red)[0]
    comb = int(comb_set[np.argmax(P[comb_set, 1])]) if len(comb_set) else int(np.argmax(P[:, 1]))
    rec(None, "landmark.master", f"beak tip v{beak} {np.round(P[beak],3)}, tail tip v{tail} {np.round(P[tail],3)}, comb top v{comb} {np.round(P[comb],3)}, "
        f"front direction from beak ~ ({fwd[0]:+.2f},{fwd[2]:+.2f}) in (x,z)")
    front = "-z" if fwd[2] < -0.7 else "+z" if fwd[2] > 0.7 else "+x" if fwd[0] > 0.7 else "-x" if fwd[0] < -0.7 else "?"
    rec(front == asset["axes"]["front"], "landmark.front", f"measured front {front}; asset.json says {asset['axes']['front']}")
    # chirality landmark: a left/right-asymmetric triple; sign of det(beak-c, comb-c, tail-c) is a rotation invariant
    def chir(Q):
        return float(np.sign(np.linalg.det(np.array([Q[beak] - Q[tail], Q[comb] - Q[tail], Q[np.argmax(P[:,0])] - Q[tail]]))))
    chir0 = chir(P)
    L = dict(beak=beak, tail=tail, comb=comb, chir0=chir0, fwd=fwd)

    # ---------------------------------------------------------------- per engine
    def mesh_report(name, Q, NQ, TQ, UVQ, idxQ, expect_M, units, frame_note):
        rec(len(idxQ) == len(idx) and len(Q) == len(P), f"{name}.counts", f"{len(idxQ)} tris, {len(Q)} verts (master {len(idx)}, {len(P)})")
        M, t, res = fit_linear(P, Q)
        det = np.linalg.det(M)
        rec(np.allclose(M, expect_M, atol=1e-4) and res < 1e-3 * max(1, units) and np.abs(t).max() < 1e-4 * max(1, units),
            f"{name}.transform", f"fitted Q = M P + t: M={np.round(M,5).tolist()} t={np.round(t,6).tolist()} max resid {res:.2e}; det {det:+.4f} "
            f"({'proper rotation x scale' if det > 0 else 'MIRRORED'}); expected {np.round(expect_M,5).tolist()}")
        Rn = M / np.cbrt(abs(det))
        rec(np.abs(NQ - N @ Rn.T).max() < 1e-4, f"{name}.normals", f"normals = R n, max err {np.abs(NQ - N @ Rn.T).max():.1e}")
        if TQ is not None:
            e = np.abs(TQ[:, :3] - T[:, :3] @ Rn.T).max()
            rec(e < 1e-4 and (TQ[:, 3] == T[:, 3]).all(), f"{name}.tangents", f"tangent xyz = R t max err {e:.1e}; w equal {(TQ[:,3]==T[:,3]).all()}")
        rec(np.abs(UVQ - UV).max() < 1e-5, f"{name}.uv", f"UV max err {np.abs(UVQ-UV).max():.1e} (in glTF convention)")
        w0, w1 = winding_agree(P, N, idx), winding_agree(Q, NQ, idxQ)
        rec(abs(w0 - w1) < 1e-9, f"{name}.winding", f"triangles whose winding agrees with vertex normals: master {w0:.4f}, export {w1:.4f}")
        rec(chir(Q) == chir0, f"{name}.chirality", f"landmark triple handedness {chir(Q):+.0f} vs master {chir0:+.0f}")
        bf = Q[beak] - Q.mean(0)
        bt = Q[tail] - Q.mean(0)
        rec(None, f"{name}.landmarks", f"in file frame ({frame_note}): beak tip {np.round(Q[beak],3).tolist()}, tail tip {np.round(Q[tail],3).tolist()}, "
            f"comb top {np.round(Q[comb],3).tolist()}; size {np.round(Q.max(0)-Q.min(0),3).tolist()}")
        return M

    # ---- s&box
    sb = ed / "sbox"
    objp = next(sb.glob("models/**/*.obj"))
    v, vt, vn, faces = [], [], [], []
    for line in objp.read_text().splitlines():
        s = line.split()
        if not s: continue
        if s[0] == "v": v.append([float(x) for x in s[1:4]])
        elif s[0] == "vt": vt.append([float(x) for x in s[1:3]])
        elif s[0] == "vn": vn.append([float(x) for x in s[1:4]])
        elif s[0] == "f": faces.append([[int(k) for k in c.split("/")] for c in s[1:]])
    v, vt, vn = np.array(v), np.array(vt), np.array(vn)
    faces = np.array(faces)  # (F,3,3)
    rec(faces.shape[1] == 3, "sbox.obj_tris", f"{len(faces)} faces, all triangles {faces.shape[1]==3}")
    # rebuild per-corner arrays in the master's corner order (map by index list)
    corner_v = faces[:, :, 0].reshape(-1) - 1
    corner_t = faces[:, :, 1].reshape(-1) - 1
    corner_n = faces[:, :, 2].reshape(-1) - 1
    # master corners in index order
    mc = idx.reshape(-1)
    Pc, Nc, UVc = P[mc], N[mc], UV[mc]
    Qc, NQc = v[corner_v], vn[corner_n]
    UVQc = np.column_stack([vt[corner_t, 0], 1 - vt[corner_t, 1]])
    s = 39.37007874015748 * grow
    seq = np.arange(len(mc)).reshape(-1, 3)
    # mesh_report works on vertex arrays; use corner arrays with sequential indices
    P_save, N_save, T_save, UV_save, idx_save = P, N, T, UV, idx
    P, N, UV, idx = Pc, Nc, UVc, seq
    beak_c = int(np.where(mc == L["beak"])[0][0]); tail_c = int(np.where(mc == L["tail"])[0][0]); comb_c = int(np.where(mc == L["comb"])[0][0])
    beak, tail, comb = beak_c, tail_c, comb_c
    xmax_c = int(np.argmax(Pc[:, 0]))
    def chir2(Q):
        return float(np.sign(np.linalg.det(np.array([Q[beak] - Q[tail], Q[comb] - Q[tail], Q[xmax_c] - Q[tail]]))))
    c0 = chir2(Pc)
    M = mesh_report("sbox", Qc, NQc, None, UVQc, seq, np.diag([-s, s, -s]), s, "OBJ, Y up, inches, turned 180 about up so the -z front faces +z (turn=to_front)")
    rec(chir2(Qc) == c0, "sbox.chirality2", "corner-order chirality equal")
    P, N, T, UV, idx = P_save, N_save, T_save, UV_save, idx_save
    beak, tail, comb = L["beak"], L["tail"], L["comb"]
    # s&box textures
    tx = sb / "textures"
    def tex(globname):
        return png(next(tx.glob("**/" + globname)))
    for nm, ref, ch in [("hen_color.png", base[..., :3], None), ("hen_normal.png", nrm[..., :3], None),
                        ("hen_rough.png", mr[..., 1], None), ("hen_ao.png", occ[..., 0], None)]:
        mode, im = tex(nm)
        k = im.shape[0] // ref.shape[0]
        uni, small = blocks_uniform(im if im.ndim == 3 else im[..., None], k)
        small = small if ref.ndim == 3 else small[..., 0]
        nd = int((small != ref).any(-1).sum() if ref.ndim == 3 else (small != ref).sum())
        rec(uni and nd == 0 and k * ref.shape[0] == im.shape[0], f"sbox.{nm}", f"mode {mode} {im.shape}, {k}x blocks uniform {uni}, texels differing from master {nd}")
    vmat = next(sb.glob("materials/**/*.vmat")).read_text()
    rec('g_flMetalness "0.000"' in vmat and "TextureMetalness" not in vmat, "sbox.vmat_metal", "metalness constant 0, no metal map")

    # ---- Unreal
    ue = ed / "unreal"
    u = GLB(ue / "SM_hen.glb")
    up = u.prim()
    rec("images" not in u.j and "textures" not in u.j, "unreal.bare", "SM_hen.glb carries no images/textures")
    # the declared turn: -z front -> +x (rotation about +y by -90): (x,y,z) -> (-z, y, x)
    turnM = np.array([[0, 0, -1], [0, 1, 0], [1, 0, 0]], float)
    Mu = mesh_report("unreal", up["POSITION"], up["NORMAL"], up["TANGENT"], up["TEXCOORD_0"], up["idx"], turnM * grow, grow, "glTF frame after turn, metres")
    # into Unreal under the (unconfirmed) Interchange map (x, z, y) * 100
    G2U = np.array([[1, 0, 0], [0, 0, 1], [0, 1, 0]], float) * 100
    Qu = up["POSITION"] @ G2U.T
    bvec = Qu[beak] - Qu.mean(0)
    rec(bvec[0] > abs(bvec[1]), "unreal.faces_+x", f"under glTF->UE (x,z,y)x100 the beak points {np.round(bvec/np.linalg.norm(bvec),2).tolist()} (want +X); size cm {np.round(Qu.max(0)-Qu.min(0),2).tolist()}")
    # hen's left: glTF right-handed, Y up; left = up x front
    lefts = {}
    for nm, Q, frame in [("master", P, "gltf"), ("unreal", Qu, "ue")]:
        fw = Q[beak] - Q[tail]
        if frame == "gltf":
            fw[1] = 0; left = np.cross([0, 1, 0], fw)
        else:  # UE left-handed, Z up, X fwd, Y right: left = -(right) ; right = up x fwd in LH = (0,0,1)x(1,0,0) evaluated with RH formula gives (0,1,0)
            fw[2] = 0; left = -np.cross([0, 0, 1], fw)
        lefts[nm] = left / np.linalg.norm(left)
    # map master's left into UE frame via turn + G2U and compare with UE-computed left
    ml = G2U @ (turnM @ lefts["master"]); ml /= np.linalg.norm(ml)
    rec(float(ml @ lefts["unreal"]) > 0.99, "unreal.left_is_left", f"hen's left side maps to its left in UE's left-handed frame (dot {ml@lefts['unreal']:+.3f})")
    _, ucol = png(ue / "T_hen_BaseColor.png"); _, unrm = png(ue / "T_hen_Normal.png"); _, uorm = png(ue / "T_hen_ORM.png")
    rec((ucol[..., :3] == base[..., :3]).all(), "unreal.colour", f"BaseColor equals master texel for texel ({ucol.shape})")
    okn = (unrm[..., 0] == nrm[..., 0]).all() and (unrm[..., 2] == nrm[..., 2]).all() and (unrm[..., 1].astype(int) == 255 - nrm[..., 1].astype(int)).all()
    rec(okn, "unreal.normal", "R,B equal, G = 255 - G (DirectX)")
    oko = (uorm[..., 0] == occ[..., 0]).all() and (uorm[..., 1] == mr[..., 1]).all() and (uorm[..., 2] == 0).all()
    rec(oko, "unreal.orm", "R = occlusion R, G = roughness G, B = 0 (metallicFactor 0 x B)")

    # ---- Roblox
    rb = ed / "roblox"
    rg = GLB(rb / "hen.glb")
    rp = rg.prim()
    Mr = mesh_report("roblox", rp["POSITION"], rp["NORMAL"], rp["TANGENT"], rp["TEXCOORD_0"], rp["idx"], np.diag([-1, 1, -1]) * grow / 0.28, grow / 0.28, "glTF frame, studs, turned to +z (Studio turns glTF +Z to LookVector, seen 12-13)")
    Qr = rp["POSITION"]
    bvec = Qr[beak] - Qr.mean(0)
    rec(bvec[2] > abs(bvec[0]), "roblox.faces_+z", f"beak direction {np.round(bvec/np.linalg.norm(bvec),2).tolist()} (file +Z; Studio imports it as LookVector, checked in Studio 12-13)")
    for nm, ref in [("hen_color.png", base[..., :3]), ("hen_normal.png", nrm[..., :3]), ("hen_roughness.png", mr[..., 1]), ("hen_metalness.png", mr[..., 2] * 0)]:
        mode, im = png(rb / nm)
        rec(im.shape[:2] == ref.shape[:2] and (im[..., :3] if im.ndim == 3 else im).astype(int).tolist() == ref.astype(int).tolist(), f"roblox.{nm}", f"mode {mode} {im.shape} equals master conversion")
    # embedded textures
    pbr2 = rg.j["materials"][0]["pbrMetallicRoughness"]
    eb, es = rg.image(pbr2["baseColorTexture"]["index"])
    en, _ = rg.image(rg.j["materials"][0]["normalTexture"]["index"])
    em, _ = rg.image(pbr2["metallicRoughnessTexture"]["index"])
    rec((eb[..., :3] == base[..., :3]).all() and (en[..., :3] == nrm[..., :3]).all() and (em[..., 1] == mr[..., 1]).all() and (em[..., 2] == 0).all()
        and es["magFilter"] == 9728 and es["minFilter"] == 9728, "roblox.embedded", "embedded colour/normal/MR equal master, NEAREST")
    rec(pbr2.get("metallicFactor") == 0, "roblox.metal", f"metallicFactor {pbr2.get('metallicFactor')}")

    fails = [r for r in RESULTS if r[0] is False]
    print(f"\n{len([r for r in RESULTS if r[0] is True])} ok, {len(fails)} FAIL, {len([r for r in RESULTS if r[0] is None])} notes")
    return 1 if fails else 0


if __name__ == "__main__":
    args = sys.argv[1:]
    tall = float(args.pop(args.index("--height") + 1)) if "--height" in args else None
    args = [a for a in args if a != "--height"]
    sys.exit(main(args[0], args[1] if len(args) > 1 else None, tall))

"""Did paint keep the Build shape? python shape_check.py forma/model.glb paint/textured.glb
Same triangle count and every vertex within 0.01% of the diagonal both ways: SAME SHAPE."""
import sys, trimesh, numpy as np
from scipy.spatial import cKDTree
a = trimesh.load(sys.argv[1], force='mesh'); b = trimesh.load(sys.argv[2], force='mesh')
print(f"build : {len(a.faces)} triangles, {len(a.vertices)} verts, bounds {a.bounds.round(3).tolist()}")
print(f"paint : {len(b.faces)} triangles, {len(b.vertices)} verts, bounds {b.bounds.round(3).tolist()}")
print("paint has UVs:", getattr(b.visual,'uv',None) is not None, " texture:", getattr(getattr(b.visual,'material',None),'baseColorTexture',None) is not None and b.visual.material.baseColorTexture.size)
pa = a.sample(20000, return_index=False); pb = b.sample(20000)
d1 = cKDTree(b.vertices if len(b.vertices)>0 else pb).query(a.vertices)[0]
d2 = cKDTree(a.vertices).query(b.vertices)[0]
diag = np.linalg.norm(a.bounds[1]-a.bounds[0])
print(f"vertex distance build->paint: max {d1.max():.6f} m, paint->build: max {d2.max():.6f} m (diag {diag:.3f} m)")
print("SAME SHAPE" if max(d1.max(), d2.max()) < 1e-4*diag and len(a.faces)==len(b.faces) else "SHAPE CHANGED")

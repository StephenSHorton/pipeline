"""Raw glTF reader for the judge pictures (from the M2 Hullyeah trial's scripts/common.py: glb() and corners())."""
import json,struct,numpy as np
from pathlib import Path
def glb(path):
    """Raw glTF accessors of every primitive, untouched (no trimesh V flip)."""
    b=Path(path).read_bytes(); jl=struct.unpack_from('<I',b,12)[0]; J=json.loads(b[20:20+jl]); B=b[28+jl:]
    def acc(i):
        a=J['accessors'][i]; v=J['bufferViews'][a['bufferView']]; n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        dt={5126:'<f4',5125:'<u4',5123:'<u2',5121:'u1'}[a['componentType']]; sz=np.dtype(dt).itemsize*n; st=v.get('byteStride',sz); o=v.get('byteOffset',0)+a.get('byteOffset',0)
        return np.stack([np.frombuffer(B,dt,n,o+k*st) for k in range(a['count'])]) if st!=sz else np.frombuffer(B,dt,n*a['count'],o).reshape(-1,n)
    ps=[]
    for m in J['meshes']:
        for p in m['primitives']:
            d={k:acc(i).astype(float) for k,i in p['attributes'].items()}; d['F']=acc(p['indices']).astype(int).reshape(-1,3); d['name']=m.get('name'); ps.append(d)
    return J,ps,B
def corners(p):
    """per-triangle corner arrays"""
    F=p['F']; return {k:p[k][F] for k in('POSITION','NORMAL','TANGENT','TEXCOORD_0') if k in p}

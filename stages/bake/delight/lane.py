"""Shared by the steps: read a painted GLB, give every texel a place and a smooth normal, draw plain paint from any side, write the GLB back with only its image changed."""
import io, json, struct
from pathlib import Path
import numpy as np
from PIL import Image
lin=lambda s:np.where(s<=.04045,s/12.92,((np.maximum(s,0)+.055)/1.055)**2.4)
srgb=lambda l:np.where(l<=.0031308,l*12.92,1.055*np.maximum(l,0)**(1/2.4)-.055)
LUM=np.array([.2126,.7152,.0722]); unit=lambda v:v/(np.linalg.norm(v,axis=-1,keepdims=True)+1e-20)
class Mesh:
    def __init__(s,path):
        s.path=Path(path); s.raw=b=s.path.read_bytes(); jl=struct.unpack_from('<I',b,12)[0]; s.J=J=json.loads(b[20:20+jl]); s.B=B=b[28+jl:]; pr=J['meshes'][0]['primitives'][0]
        def acc(i):
            a=J['accessors'][i]; v=J['bufferViews'][a['bufferView']]; n={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']]; assert 'byteStride' not in v
            return np.frombuffer(B,{5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']],n*a['count'],v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
        s.V=acc(pr['attributes']['POSITION']).astype(float); s.UV=acc(pr['attributes']['TEXCOORD_0']).astype(float); s.F=acc(pr['indices']).astype(int).reshape(-1,3)
        s.im=J['textures'][J['materials'][pr['material']]['pbrMetallicRoughness']['baseColorTexture']['index']]['source']; s.bv=J['images'][s.im]['bufferView']; v=J['bufferViews'][s.bv]
        s.img=np.asarray(Image.open(io.BytesIO(B[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGB')); s.S=s.img.shape[0]; assert s.img.shape[1]==s.S
        _,s.weld=np.unique(s.V,axis=0,return_inverse=True); s.weld=s.weld.ravel(); g=np.cross(s.V[s.F[:,1]]-s.V[s.F[:,0]],s.V[s.F[:,2]]-s.V[s.F[:,0]]); n=np.zeros((s.weld.max()+1,3)); [np.add.at(n,s.weld[s.F[:,k]],g) for k in range(3)]; s.N=unit(n)[s.weld]; s.FN=unit(g)
        s.lo,s.hi=s.V.min(0),s.V.max(0); s.mid=(s.lo+s.hi)/2; s.diag=float(np.linalg.norm(s.hi-s.lo))
    def texels(s):
        """own (S,S) triangle or -1; for used texels: place, smooth normal, colour 0-1 sRGB"""
        S=s.S; own=np.full((S,S),-1); bar=np.zeros((S,S,3)); tri=s.UV[s.F]*S
        fill(tri,own,bar,S); s.own=own; s.use=u=own>=0; T=s.F[own[u]]; b=bar[u]; s.P=np.einsum('ij,ijk->ik',b,s.V[T]); s.TN=unit(np.einsum('ij,ijk->ik',b,s.N[T])); s.C=s.img[u]/255.; s.bar=b; return s
    def write(s,out,img):
        f=io.BytesIO(); Image.fromarray(img).save(f,'PNG'); png=f.getvalue(); J=json.loads(json.dumps(s.J)); parts=[]; pos=0
        for i,w in enumerate(J['bufferViews']):
            d=png if i==s.bv else s.B[w.get('byteOffset',0):w.get('byteOffset',0)+w['byteLength']]; w['byteOffset']=pos; w['byteLength']=len(d); d+=b'\0'*(-len(d)%4); parts.append(d); pos+=len(d)
        J['images'][s.im]['mimeType']='image/png'; J['buffers'][0]['byteLength']=pos; t=json.dumps(J).encode(); t+=b' '*(-len(t)%4); d=b''.join(parts)
        Path(out).write_bytes(struct.pack('<4sII',b'glTF',2,28+len(t)+len(d))+struct.pack('<I4s',len(t),b'JSON')+t+struct.pack('<I4s',len(d),b'BIN\0')+d)
def fill(tri,own,bar,S,z=None,zb=None):
    """triangles (n,3,2) in pixels; with z (n,3)=1/depth the nearest wins and bar is made perspective-correct"""
    lo=np.maximum(np.floor(tri.min(1)).astype(int),0); hi=np.minimum(np.ceil(tri.max(1)).astype(int),S-1)
    for i in np.nonzero((hi>=lo).all(1))[0]:
        t=tri[i]; d=(t[0,0]-t[2,0])*(t[1,1]-t[2,1])-(t[1,0]-t[2,0])*(t[0,1]-t[2,1])
        if abs(d)<1e-12: continue
        x0,y0=lo[i]; x1,y1=hi[i]; X=np.arange(x0,x1+1)+.5; Y=(np.arange(y0,y1+1)+.5)[:,None]
        w0=((t[1,1]-t[2,1])*(X-t[2,0])+(t[2,0]-t[1,0])*(Y-t[2,1]))/d; w1=((t[2,1]-t[0,1])*(X-t[2,0])+(t[0,0]-t[2,0])*(Y-t[2,1]))/d; w2=1-w0-w1
        m=np.minimum(np.minimum(w0,w1),w2)>=-1e-6
        if not m.any(): continue
        s=np.s_[y0:y1+1,x0:x1+1]; w=np.stack([w0,w1,w2],-1)
        if z is not None: w=w*z[i]; q=w.sum(-1); m&=q>zb[s]; w=w/np.where(q==0,1,q)[...,None]; zb[s][m]=q[m]
        own[s][m]=i; bar[s][m]=w[m]
def cameras():
    """(name, azimuth, elevation) in degrees, azimuth 0 looks from +z. Nothing here knows the subject."""
    return [(f'ring{a:03d}',a,10) for a in range(0,360,45)]+[(f'high{a:03d}',a,48) for a in range(0,360,90)]+[(f'low{a:03d}',a,-40) for a in range(45,405,90)]+[('top',0,88),('under',0,-88)]
class Cam:
    def __init__(s,m,az,el,res,fov=30,fillup=.86):
        a,e=np.radians([az,el]); s.f=np.array([np.sin(a)*np.cos(e),np.sin(e),np.cos(a)*np.cos(e)]); s.r=unit(np.cross([0,1.,0],s.f)); s.u=np.cross(s.f,s.r); s.eye=m.mid+s.f*(m.diag/2/np.sin(np.radians(fov/2))); s.res=res
        s.k,s.c=1.,np.zeros(2); q=s.project(m.V)[0]; lo,hi=q.min(0),q.max(0); s.k=res*fillup/(hi-lo).max(); s.c=res/2-(lo+hi)/2*s.k
    def project(s,P):
        d=P-s.eye; z=-(d@s.f); return np.stack([d@s.r/z,-(d@s.u)/z],-1)*s.k+s.c,z
def view(m,cam):
    R=cam.res; q,z=cam.project(m.V); own=np.full((R,R),-1); bar=np.zeros((R,R,3)); zb=np.zeros((R,R)); fill(q[m.F],own,bar,R,1/z[m.F],zb); return own,bar,zb
def shade(m,own,bar,tex,f):
    """colour (sRGB texture read at its nearest texel -> linear) and smooth normal per covered pixel; f(normal, place) -> light"""
    h=own>=0; T=m.F[own[h]]; b=bar[h]; uv=np.einsum('ij,ijk->ik',b,m.UV[T]); ij=np.clip((uv*m.S).astype(int),0,m.S-1); c=lin(tex[ij[:,1],ij[:,0]]/255.); n=unit(np.einsum('ij,ijk->ik',b,m.N[T])); p=np.einsum('ij,ijk->ik',b,m.V[T]); return h,c*f(n,p),n,p
def visible(m,cam,zb):
    """per texel: pixel place, facing, seen. zb is 1/depth of the nearest surface"""
    q,z=cam.project(m.P); nv=np.einsum('ij,ij->i',m.TN,unit(cam.eye-m.P)); i=np.clip(q.astype(int),0,cam.res-1); return q,nv,(nv>0)&(1/np.maximum(zb[i[:,1],i[:,0]],1e-9)>z-.004*m.diag)&((q>=0)&(q<cam.res)).all(1)

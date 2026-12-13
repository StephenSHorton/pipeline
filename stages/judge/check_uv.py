"""Independent UV check (numpy only, shares no code with the Rust unwrapper).
usage: check_uv.py file.glb [--size 256] [--ref other.glb]  (ref: compare positions/triangles)"""
import sys,argparse; from pathlib import Path; sys.path.insert(0,str(Path(__file__).resolve().parent))
from glbread import glb,corners,np
from collections import defaultdict
from fractions import Fraction
ap=argparse.ArgumentParser(); ap.add_argument('f'); ap.add_argument('--size',type=int,default=256); ap.add_argument('--ref'); a=ap.parse_args(); S=a.size
def load(p):
    J,ps,_=glb(p); cs=[corners(q) for q in ps]; return J,{k:np.concatenate([c[k] for c in cs]) for k in('POSITION','NORMAL','TEXCOORD_0') if k in cs[0]}
J,c=load(a.f); P=c['POSITION']; uv=c['TEXCOORD_0']; n=len(P); T=uv*S
def cr(u,v): return u[...,0]*v[...,1]-u[...,1]*v[...,0]
sa=cr(T[:,1]-T[:,0],T[:,2]-T[:,0])/2; a3=np.linalg.norm(np.cross(P[:,1]-P[:,0],P[:,2]-P[:,0]),axis=1)/2
# charts: triangles joined by an edge with identical position AND identical uv bits
par=list(range(n))
def find(i):
    while par[i]!=i: par[i]=par[par[i]]; i=par[i]
    return i
E=defaultdict(list); G=defaultdict(list); K=[[tuple(P[i,k]) for k in range(3)] for i in range(n)]
for i in range(n):
    for k in range(3):
        l=(k+1)%3; G[tuple(sorted([K[i][k],K[i][l]]))].append(i)
        E[tuple(sorted([K[i][k]+tuple(uv[i,k]),K[i][l]+tuple(uv[i,l])]))].append(i)
for v in E.values():
    for j in v[1:]: par[find(j)]=find(v[0])
_,ch=np.unique([find(i) for i in range(n)],return_inverse=True); nc=ch.max()+1
seam=sum(1 for e in G.values() if len(e)==2)-sum(1 for e in E.values() if len(e)==2)
seamlen=sum(np.linalg.norm(np.subtract(*k)) for k,e in G.items() if len(e)==2)-sum(np.linalg.norm(np.array(k[0][:3])-np.array(k[1][:3])) for k,e in E.items() if len(e)==2)
# texel centres, both closed (edge counts for both sides) and open (strict interior)
cl=np.zeros((S,S),int); op=np.zeros((S,S),int); own=np.full((S,S),-1); per=np.zeros(n,int); t2=np.zeros((S,S),bool); touch=defaultdict(set)
for i,t in enumerate(T):
    if abs(sa[i])<1e-9: continue
    lo=np.maximum(np.floor(t.min(0)).astype(int),0); hi=np.minimum(np.floor(t.max(0)).astype(int),S-1)
    xs,ys=np.meshgrid(np.arange(lo[0],hi[0]+1),np.arange(lo[1],hi[1]+1)); q=np.stack([xs.ravel()+.5,ys.ravel()+.5],1); s=np.sign(sa[i])
    w=np.stack([cr(t[(k+1)%3]-t[k],q-t[k])*s/np.linalg.norm(t[(k+1)%3]-t[k]) for k in range(3)],1).min(1)
    x,y=xs.ravel(),ys.ravel(); k=w>=0; cl[y[k],x[k]]+=1; own[y[k],x[k]]=ch[i]; k=w>1e-6; op[y[k],x[k]]+=1; per[i]=k.sum()
# touched texels by polygon-box overlap (SAT)
    q=q-.5
    ok=np.ones(len(q),bool)
    for k in range(3):
        d=t[(k+1)%3]-t[k]; nn=np.array([-d[1],d[0]])*s; ok&=(np.maximum(0,nn)@np.ones(2)+(q-t[k])@nn)>1e-9
    for X,Y in zip(x[ok],y[ok]): touch[(X,Y)].add(ch[i])
# exact min distance between charts: segment-segment over chart boundary edges, plus containment caught by double claims
def segd(A,B,C,D):
    def pd(p,a,b):
        ab=b-a; h=np.clip(((p-a)*ab).sum(-1)/np.maximum((ab*ab).sum(-1),1e-30),0,1); return np.linalg.norm(p-a-ab*h[...,None],axis=-1)
    d=np.minimum(np.minimum(pd(A,C,D),pd(B,C,D)),np.minimum(pd(C,A,B),pd(D,A,B)))
    x=(cr(B-A,C-A)*cr(B-A,D-A)<0)&(cr(D-C,A-C)*cr(D-C,B-C)<0); return np.where(x,0,d)
cnt=defaultdict(int)
bd=[(T[i,k],T[i,(k+1)%3],ch[i]) for i in range(n) for k in range(3) if len(E[tuple(sorted([K[i][k]+tuple(uv[i,k]),K[i][(k+1)%3]+tuple(uv[i,(k+1)%3])]))])==1]
A=np.array([b[0] for b in bd]);B=np.array([b[1] for b in bd]);C=np.array([b[2] for b in bd]); m=np.inf
for i in range(len(A)):
    k=C>C[i]
    if k.any(): m=min(m,segd(A[i],B[i],A[k],B[k]).min())
# fewest free texels between claimed texels of two charts
ys,xs=np.nonzero(own>=0); gap=99
for r in range(1,8):
    hit=False
    for dy in range(0,r+1):
        for dx in range(-r,r+1):
            if max(abs(dy),abs(dx))!=r: continue
            y,x=ys+dy,xs+dx; k=(y<S)&(x>=0)&(x<S); o=own[y[k],x[k]]; hit|=((o>=0)&(o!=own[ys[k],xs[k]])).any()
    if hit: gap=r-1; break
# real overlap inside a chart or between charts: area of pairwise triangle intersections
def clip(p,q):
    if cr(q[1]-q[0],q[2]-q[0])<0: q=q[::-1]
    p=list(p)
    for k in range(3):
        a0,b0=q[k],q[(k+1)%3]; o=[]
        for j in range(len(p)):
            u,v=p[j],p[(j+1)%len(p)]; du,dv=cr(b0-a0,u-a0),cr(b0-a0,v-a0)
            if du>=0:o.append(u)
            if (du>0)!=(dv>0) and du!=dv:o.append(u+(v-u)*du/(du-dv))
        p=o
        if len(p)<3:return 0.
    p=np.array(p);return abs(cr(p,np.roll(p,-1,0)).sum())/2
lo,hi=T.min(1),T.max(1); ov=0.;npair=0
for i in range(n):
    for j in i+1+np.nonzero((lo[i+1:]<hi[i]).all(1)&(hi[i+1:]>lo[i]).all(1))[0]:
        z=clip(T[i],T[j])
        if z>1e-3: ov+=z;npair+=1
e1,e2=P[:,1]-P[:,0],P[:,2]-P[:,0]; l=np.linalg.norm(e1,axis=1); xh=e1/l[:,None]; x2=(e2*xh).sum(1); y2=np.linalg.norm(e2-x2[:,None]*xh,axis=1)
Ma=np.stack([np.stack([l,x2],1),np.stack([0*l,y2],1)],1); U=np.stack([T[:,1]-T[:,0],T[:,2]-T[:,0]],2); sv=np.linalg.svd(U@np.linalg.inv(Ma),compute_uv=False)
den=np.sqrt(abs(sa)/a3); ws=lambda q,v,w:np.interp(q,np.cumsum(w[np.argsort(v)])/w.sum(),np.sort(v))
med=ws(.5,den,a3); bad=den/med
fn=np.cross(e1,e2); fn/=np.linalg.norm(fn,axis=1)[:,None]
print(f'{a.f} @ {S}: tris {n}  charts {nc} (1-tri {(np.bincount(ch)==1).sum()})  seam edges {seam} len {seamlen:.2f} m')
print(f'  used: area {abs(sa).sum()/S/S*100:.1f}%  claimed texels {(cl>0).mean()*100:.1f}%   in 0..1: {bool(uv.min()>=0 and uv.max()<=1)}')
print(f'  DOUBLE-CLAIMED centres: {(cl>1).sum()} (closed) {(op>1).sum()} (interior); overlapping triangle pairs {npair}, area {ov:.3f} texels')
print(f'  chart gap: {m:.3f} texels geometric, {gap} free texels between claimed; texels touched by 2 charts {sum(len(v)>1 for v in touch.values())}')
print(f'  tris with no texel centre: {(per==0).sum()} {np.nonzero(per==0)[0][:12].tolist()}  with one: {(per==1).sum()}  mirrored {min((sa>0).sum(),(sa<0).sum())} (uv winding glTF +{(sa>0).sum()} -{(sa<0).sum()})')
print(f'  density texels/m min {den.min():.1f} p5 {ws(.05,den,a3):.1f} median {med:.1f} p95 {ws(.95,den,a3):.1f} max {den.max():.1f}; stretch s1/s2 area-mean {(sv[:,0]/sv[:,1]*a3).sum()/a3.sum():.3f} p95 {ws(.95,sv[:,0]/sv[:,1],a3):.2f} max {(sv[:,0]/sv[:,1]).max():.2f}')
print(f'  flat normals (max dev from geometric) {np.degrees(np.arccos(np.clip((c["NORMAL"]*fn[:,None]).sum(-1),-1,1))).max():.3f} deg; material {J.get("materials")} samplers {J.get("samplers")}')
if a.ref:
    _,r=load(a.ref); q=r['POSITION']; same=q.shape==P.shape
    print('  vs ref: tri count same',same, 'positions+order identical' if same and (q==P).all() else f'max shift {abs(q-P).max() if same else None}')

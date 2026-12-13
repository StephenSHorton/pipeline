"""Takes the cut-out's key colour out of a painted dense mesh, before baking.

  python unspill.py --in painted.glb --photo input.png --out clean.glb [--report r.json --debug dir]

Why: a loose cut-out leaves a rim of the key colour round the subject, and the paint model spreads it over the parts the photo never showed.
How: the photo (inside the outline) says how far the subject's own colours ever lean towards the key. A texel past that is a mix
  seen = (1-a)*own + a*key.   For small a the mix is undone, which keeps the detail. For large a nothing is left to recover, so the colour
comes from the nearest clean surface in 3D. Strongly red/purple patches that are mostly spill count as spill in full; patches that are mostly clean are
the subject's own (a comb) and are only corrected towards their own red. Texels under the limit are copied bit for bit."""
import argparse, io, json, struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import binary_erosion, label, distance_transform_edt
from scipy.spatial import cKDTree
ap=argparse.ArgumentParser(); ap.add_argument('--in',dest='src',required=True); ap.add_argument('--photo',required=True); ap.add_argument('--out',required=True)
ap.add_argument('--key',help='R,G,B; default: the photo\'s border'); ap.add_argument('--report'); ap.add_argument('--debug'); ap.add_argument('--max-change',type=float,default=.25,help='stop if more of the surface than this would change'); ap.add_argument('--force',action='store_true',help='carry on past the two safety stops')
ap.add_argument('--rebuild',default='0.3,0.6',help='share of key where rebuilding from neighbours starts, and where it is complete')
ap.add_argument('--patch',type=float,default=.012,help='metres; gap bridged when grouping strongly coloured texels into patches')
ap.add_argument('--fringe',type=float,default=.03,help='metres round a spill patch in which tinted dark texels are spill too'); ap.add_argument('--tint',type=float,default=14,help='how coloured such a texel must be, 0-255')
ap.add_argument('--near',type=int,default=48,help='clean texels averaged when rebuilding')
o=ap.parse_args(); lo,hi=map(float,o.rebuild.split(','))
# the photo: key colour and how far clean colours lean towards it
ph=np.asarray(Image.open(o.photo).convert('RGB')).astype(float); e=np.concatenate([ph[:8].reshape(-1,3),ph[-8:].reshape(-1,3),ph[:,:8].reshape(-1,3),ph[:,-8:].reshape(-1,3)])
K=np.array([float(v) for v in o.key.split(',')]) if o.key else np.median(e,0)
kmin=int(K.argmin()); hot=[c for c in range(3) if K[c]>K[kmin]+.5*(K.max()-K[kmin])]        # channels the key is strong in
stop=lambda m: (_ for _ in ()).throw(SystemExit('unspill: '+m))
if not hot or K.max()-K.min()<60: stop(f'the photo\'s border is {K.tolist()}, not a strong colour, so spill cannot be told from paint. Turn this step off, or give --key.')
lean=lambda c: c[...,hot].min(-1)-c[...,kmin]; vivid=lambda c: c.max(-1)-c[...,kmin]>70
inside=ph[binary_erosion(np.abs(ph-K).sum(-1)>160,iterations=8)]; iv=vivid(inside)
limit=float(np.percentile(lean(inside[~iv]),99.5)); limit=max(limit,0.)
vlimit=float(np.percentile(lean(inside[iv]),99.5)) if iv.sum()>200 else limit
own=float(np.median(lean(inside[iv]))) if iv.sum()>200 else 0.
# the mesh: colour, 3D place and facing of every texel in use
b=Path(o.src).read_bytes(); jl=struct.unpack_from('<I',b,12)[0]; J=json.loads(b[20:20+jl]); B=b[28+jl:]; pr=J['meshes'][0]['primitives'][0]
def acc(i):
    a=J['accessors'][i]; v=J['bufferViews'][a['bufferView']]; n={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']]; assert 'byteStride' not in v
    return np.frombuffer(B,{5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']],n*a['count'],v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
V=acc(pr['attributes']['POSITION']).astype(float); UV=acc(pr['attributes']['TEXCOORD_0']).astype(float); F=acc(pr['indices']).astype(int).reshape(-1,3)
mat=J['materials'][pr['material']]; iv_=J['textures'][mat['pbrMetallicRoughness']['baseColorTexture']['index']]['source']; bv=J['images'][iv_]['bufferView']; v=J['bufferViews'][bv]
img=np.asarray(Image.open(io.BytesIO(B[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGB')); S=img.shape[0]; assert img.shape[1]==S
own_tri=np.full((S,S),-1); bar=np.zeros((S,S,3))
for i,t in enumerate(UV[F]*S):
    x0,y0=np.maximum(np.floor(t.min(0)).astype(int),0); x1,y1=np.minimum(np.ceil(t.max(0)).astype(int),S-1)
    d=(t[0,0]-t[2,0])*(t[1,1]-t[2,1])-(t[1,0]-t[2,0])*(t[0,1]-t[2,1])
    if abs(d)<1e-12: continue
    X,Y=np.meshgrid(np.arange(x0,x1+1)+.5,np.arange(y0,y1+1)+.5)
    w0=((t[1,1]-t[2,1])*(X-t[2,0])+(t[2,0]-t[1,0])*(Y-t[2,1]))/d; w1=((t[2,1]-t[0,1])*(X-t[2,0])+(t[0,0]-t[2,0])*(Y-t[2,1]))/d
    m=np.minimum(np.minimum(w0,w1),1-w0-w1)>=-1e-6; yy=Y[m].astype(int); xx=X[m].astype(int); own_tri[yy,xx]=i; bar[yy,xx]=np.stack([w0[m],w1[m],1-w0[m]-w1[m]],1)
use=own_tri>=0; T=F[own_tri[use]]; P=np.einsum('ij,ijk->ik',bar[use],V[T]); N=np.cross(V[T[:,1]]-V[T[:,0]],V[T[:,2]]-V[T[:,0]]); N/=np.linalg.norm(N,axis=1,keepdims=True)+1e-20
C=img[use].astype(float); L=lean(C); vv=vivid(C)
# patches of vivid texels, grouped in 3D; each is the subject's own or spill
q=np.floor((P-P.min(0))/o.patch).astype(int); grid=np.zeros(q.max(0)+1,bool); grid[tuple(q[vv].T)]=True; lab,n=label(grid,np.ones((3,3,3))); pid=np.where(vv,lab[tuple(q.T)],0)
good=np.zeros(n+1,bool); patches=[]
for k in range(1,n+1):
    s=pid==k; c=int(s.sum()); share=float((L[s]<=vlimit).mean()); patches.append(dict(texels=c,clean=round(share,3),lean=round(float(np.median(L[s])),1),at=P[s].mean(0).round(3).tolist())); good[k]=share>=.5
big=max((p['texels'] for k,p in enumerate(patches) if good[k+1]),default=0)
for k in range(1,n+1): good[k]&=patches[k-1]['texels']>=.05*big; patches[k-1]['own']=bool(good[k])
mine=vv&good[pid]; strong=vv&~good[pid]
# share of key in each texel
if not o.force and iv.sum()<=200 and ((L<=.15*lean(K))&vv).mean()>.01: stop('the paint has strong colours near the key\'s hue that the photo never shows, so it cannot judge them. Check by eye, then --force or turn this step off.')
# a spill patch fades out into dark, tinted texels that are no longer vivid: round a patch, tinted ones go with it
fringe=np.zeros(len(P),bool); core=strong&(L>limit)
if core.any():
    t=~vv&(L>limit-12)&(C.max(-1)-C.min(-1)>o.tint)&(C[:,kmin]<.75*C.max(-1)); t=np.nonzero(t)[0]; fringe[t[cKDTree(P[core]).query(P[t],distance_upper_bound=o.fringe)[0]<o.fringe]]=True; strong|=fringe
base=np.where(mine,own,0.); lim=np.where(mine,vlimit,limit); Kl=float(lean(K)); bad=(L>lim)|(strong&(L>limit-12)); a=np.where(bad,np.clip((L-base)/(Kl-base),0,.97),0.); a[strong&bad]=1.
if not o.force and bad.mean()>o.max_change: stop(f'{bad.mean():.0%} of the surface leans to the key colour. The subject itself is probably that colour. Use another key colour, or --force.')
# clean colour nearby: same kind of surface, same facing, a little away from any spill
tree=cKDTree(P[bad]); far=np.ones(len(P),bool); cand=np.nonzero(~bad)[0]; far[cand]=tree.query(P[cand],distance_upper_bound=.004)[0]>=.004
near=np.zeros_like(C); dist=np.zeros(len(P))
for kind in (True,False):
    s=np.nonzero(~bad&far&(mine==kind)&(vv==kind))[0]; t=np.nonzero(bad&(mine==kind))[0]
    if not len(t) or not len(s): continue
    rng=np.random.default_rng(0); s=rng.permutation(s)[:400000]; dd,ii=cKDTree(np.c_[P[s],N[s]*.02]).query(np.c_[P[t],N[t]*.02],k=o.near,workers=-1)
    w=1/(dd+.004)**2; near[t]=(C[s][ii]*w[...,None]).sum(1)/w.sum(1,keepdims=True); dist[t]=dd[:,0]
# a dark texel keeps its own darkness and takes only the hue: key colour brightens, so dark was dark before the spill
lum=lambda c:c@np.array([.299,.587,.114]); kl=float(lum(K)); dark=1-np.clip((lum(C)-.6*kl)/(.5*kl),0,1); dark=dark*dark*(3-2*dark); near*=(1-dark+dark*np.minimum(lum(C)/np.maximum(lum(near),1),1))[:,None]
undo=(C-a[:,None]*K)/(1-np.minimum(a,.97))[:,None]; undo=np.clip(undo,0,255)
# undoing can only go as far as a clean colour goes
x=np.maximum(lean(undo)-np.where(mine,vlimit,limit),0); undo[:,hot]-=x[:,None]
r=np.clip((a-lo)/(hi-lo),0,1); r=r*r*(3-2*r); new=np.where(bad[:,None],(1-r[:,None])*undo+r[:,None]*near,C)
out=img.copy(); out[use]=np.rint(new).clip(0,255).astype(np.uint8)
idx=distance_transform_edt(~use,return_distances=False,return_indices=True); chg=np.zeros((S,S),bool); chg[use]=bad; pad=~use&chg[idx[0],idx[1]]; out[pad]=out[idx[0],idx[1]][pad]   # the border round a chart follows its nearest texel
f=io.BytesIO(); Image.fromarray(out).save(f,'PNG'); png=f.getvalue()
parts=[]; pos=0
for i,w_ in enumerate(J['bufferViews']):
    d=png if i==bv else B[w_.get('byteOffset',0):w_.get('byteOffset',0)+w_['byteLength']]; w_['byteOffset']=pos; w_['byteLength']=len(d); d+=b'\0'*(-len(d)%4); parts.append(d); pos+=len(d)
J['images'][iv_]['mimeType']='image/png'; J['buffers'][0]['byteLength']=pos; s=json.dumps(J).encode(); s+=b' '*(-len(s)%4); d=b''.join(parts)
Path(o.out).write_bytes(struct.pack('<4sII',b'glTF',2,28+len(s)+len(d))+struct.pack('<I4s',len(s),b'JSON')+s+struct.pack('<I4s',len(d),b'BIN\0')+d)
Ln=lean(new); rep=dict(key=K.tolist(),limit=limit,vivid_limit=vlimit,vivid_own=own,texels=len(C),changed=int(bad.sum()),changed_share=round(float(bad.mean()),4),fringe=int(fringe.sum()),rebuilt=int((r>.5).sum()),furthest_source_m=round(float(dist.max()),4),
  leaning_before=int((L>lim).sum()),leaning_after=int((Ln>lim+1).sum()),patches=sorted(patches,key=lambda p:-p['texels'])[:25])
print(json.dumps(rep,indent=1))
if o.report: Path(o.report).write_text(json.dumps(rep,indent=1))
if o.debug: Image.fromarray(out).save(Path(o.debug)/'after.png'); m=np.zeros((S,S,3),np.uint8); m[use]=np.where(bad[:,None],np.where((r>.5)[:,None],[255,0,0],[255,200,0]),np.where(mine[:,None],[0,120,0],[40,40,40])); Image.fromarray(m).save(Path(o.debug)/'mask.png')

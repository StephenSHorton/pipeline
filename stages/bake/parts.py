"""Splits a painted dense mesh into material parts and gives each its own roughness, before baking.

  python parts.py --in painted.glb --photo input.png --classes hen.json --out with_mr.glb [--labels labels.png --report r.json]
                  [--strength 1] [--labels-from other_paint.glb | --use-labels labels.npz] [--save-labels labels.npz]

The classes file (one per asset) names the parts; nothing about the asset is in this code. Each part may have:
  colours   example colours, 0-255. They are compared by hue and saturation; lightness hardly counts, so shade does not change a part.
  shape     {"thin": share of the diagonal, "reaches": "bottom"}: the connected thin surface that gets down to the ground (legs).
  photo     [x,y] pixels of the photo on this part. The photo is laid over the mesh by its outline, the seeds are mirrored to the side it never showed.
  beside    this part only grows out from its photo seeds, over surface that is thin and not the 'beside' part, and cut off from everything else by it.
  spot      radius as a share of the diagonal: a small round mark (an eye), moved from its seed to the best nearby place and drawn as a disc.
  roughness, vary.
How: texels are gathered into small surface cells (median colour, so speckle drops out); each cell votes by colour, very dark cells hardly
vote; votes are spread over the surface in 3D (a random walker with priors) and islands too small to be a part go to what surrounds them."""
import argparse, io, json, struct, shutil
from pathlib import Path
import numpy as np, cv2
from PIL import Image
from scipy.ndimage import distance_transform_edt
from scipy.sparse import coo_matrix, diags
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.sparse.linalg import cg
from scipy.spatial import cKDTree
ap=argparse.ArgumentParser(); ap.add_argument('--in',dest='src',required=True); ap.add_argument('--photo',required=True); ap.add_argument('--classes',required=True); ap.add_argument('--out',required=True)
ap.add_argument('--labels',help='PNG of the parts in the paint\'s own layout'); ap.add_argument('--report'); ap.add_argument('--strength',type=float,default=1.,help='0 = file copied bit for bit, 1 = the classes file\'s roughness')
ap.add_argument('--labels-from',help='read the parts from this paint instead (same mesh, for example the paint before its shading was removed)'); ap.add_argument('--save-labels'); ap.add_argument('--use-labels')
ap.add_argument('--cell',type=float,default=.0024,help='size of a surface cell, share of the diagonal'); ap.add_argument('--smooth',type=float,default=.006,help='how far votes spread, share of the diagonal')
ap.add_argument('--sigma',type=float,default=.4,help='how far a hue may be from an example'); ap.add_argument('--light',type=float,default=.3,help='how much lightness counts beside hue'); ap.add_argument('--dark',type=float,default=.03,help='linear brightness under which a cell hardly votes')
ap.add_argument('--island',type=float,default=.004,help='share of the surface; a smaller piece is no part (a part may say its own)')
ap.add_argument('--metallic',type=float,default=0.,help='metallicFactor written beside the new roughness map; the map\'s blue (metal) channel is 0, so any value gives no metal. 0 (the default) makes that plain to an engine that ignores the map. A setting, not a rule: metal parts need their own metal channel (not built yet)')
o=ap.parse_args()
if o.strength==0: shutil.copyfile(o.src,o.out); print('strength 0: copied'); raise SystemExit
CL=json.loads(Path(o.classes).read_text()); PT=CL['parts']; names=[p['name'] for p in PT]; nP=len(PT); rep={}
# ---- mesh, as in unspill.py
def read(path):
    b=Path(path).read_bytes(); jl=struct.unpack_from('<I',b,12)[0]; J=json.loads(b[20:20+jl]); B=b[28+jl:]; pr=J['meshes'][0]['primitives'][0]
    def acc(i):
        a=J['accessors'][i]; v=J['bufferViews'][a['bufferView']]; n={'SCALAR':1,'VEC2':2,'VEC3':3}[a['type']]; assert 'byteStride' not in v
        return np.frombuffer(B,{5126:'<f4',5125:'<u4',5123:'<u2'}[a['componentType']],n*a['count'],v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
    mat=J['materials'][pr['material']]; t=mat['pbrMetallicRoughness']['baseColorTexture']['index']; v=J['bufferViews'][J['images'][J['textures'][t]['source']]['bufferView']]
    img=np.asarray(Image.open(io.BytesIO(B[v.get('byteOffset',0):v.get('byteOffset',0)+v['byteLength']])).convert('RGB'))
    return J,B,mat,t,img,acc(pr['attributes']['POSITION']).astype(float),acc(pr['attributes']['TEXCOORD_0']).astype(float),acc(pr['indices']).astype(int).reshape(-1,3)
J,B,mat,tex,img,V,UV,F=read(o.src)
if o.labels_from:
    r=read(o.labels_from); assert r[4].shape==img.shape and np.array_equal(r[7],F) and np.allclose(r[5],V) and np.allclose(r[6],UV),'--labels-from is another mesh or layout'; look=r[4]
else: look=img
S=img.shape[0]; assert img.shape[1]==S; unit=lambda v: v/(np.linalg.norm(v,axis=-1,keepdims=True)+1e-20); diag=float(np.linalg.norm(V.max(0)-V.min(0)))
own=np.full((S,S),-1); bar=np.zeros((S,S,3))
for i,t in enumerate(UV[F]*S):
    x0,y0=np.maximum(np.floor(t.min(0)).astype(int),0); x1,y1=np.minimum(np.ceil(t.max(0)).astype(int),S-1)
    q=(t[0,0]-t[2,0])*(t[1,1]-t[2,1])-(t[1,0]-t[2,0])*(t[0,1]-t[2,1])
    if abs(q)<1e-12: continue
    X,Y=np.meshgrid(np.arange(x0,x1+1)+.5,np.arange(y0,y1+1)+.5)
    w0=((t[1,1]-t[2,1])*(X-t[2,0])+(t[2,0]-t[1,0])*(Y-t[2,1]))/q; w1=((t[2,1]-t[0,1])*(X-t[2,0])+(t[0,0]-t[2,0])*(Y-t[2,1]))/q
    m=np.minimum(np.minimum(w0,w1),1-w0-w1)>=-1e-6; yy=Y[m].astype(int); xx=X[m].astype(int); own[yy,xx]=i; bar[yy,xx]=np.stack([w0[m],w1[m],1-w0[m]-w1[m]],1)
use=own>=0; T=F[own[use]]; bu=bar[use]
_,k=np.unique(V.round(6),axis=0,return_inverse=True); k=k.ravel(); nv=k.max()+1; W=np.zeros((nv,3)); W[k]=V; f=k[F]; g=np.cross(W[f[:,1]]-W[f[:,0]],W[f[:,2]]-W[f[:,0]]); WN=np.zeros((nv,3))
for i in range(3): np.add.at(WN,f[:,i],g)
WN=unit(WN); P=np.einsum('ij,ijk->ik',bu,V[T]); N=unit(np.einsum('ij,ijk->ik',bu,WN[k[T]]))
ta=np.linalg.norm(g,axis=1)/2; area=(ta/np.maximum(np.bincount(own[use],minlength=len(F)),1))[own[use]]     # surface each texel stands for
lin=lambda c: np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4); lum=lambda c: c@np.array([.2126,.7152,.0722])
def feat(c):   # linear colour -> hue/saturation as two log ratios, and a little lightness
    e=.02; return np.c_[np.log((c[:,0]+e)/(c[:,1]+e)),np.log((c[:,2]+e)/(c[:,1]+e)),o.light*np.log(lum(c)+e)]
def labels():
    # ---- cells: texels of one small cube that face the same way
    s=o.cell*diag; q=np.floor((P-P.min(0))/s).astype(np.int64); face=np.abs(N).argmax(1); face=face*2+(N[np.arange(len(N)),face]>0); d=q.max(0)+1; key=((q[:,0]*d[1]+q[:,1])*d[2]+q[:,2])*6+face
    _,c=np.unique(key,return_inverse=True); c=c.ravel(); n=c.max()+1; cnt=np.bincount(c); ar=np.bincount(c,area); mean=lambda x: np.stack([np.bincount(c,x[:,i]) for i in range(3)],1)/cnt[:,None]
    p=mean(P); nn=unit(mean(N)); C=np.zeros((n,3)); L=lin(look[use]/255.); st=np.r_[0,np.cumsum(cnt)[:-1]]
    for i in range(3): C[:,i]=L[np.lexsort((L[:,i],c)),i][st+cnt//2]
    # ---- graph over the surface
    kd=cKDTree(p); dd,jj=kd.query(p,k=13,distance_upper_bound=2.5*s,workers=-1); a=np.repeat(np.arange(n),12); b=jj[:,1:].ravel(); e=dd[:,1:].ravel(); m=b<n; a,b,e=a[m],b[m],e[m]; m=(nn[a]*nn[b]).sum(1)>.1; a,b,e=a[m],b[m],e[m]
    G=coo_matrix((np.maximum(e,1e-9),(a,b)),(n,n)).tocsr(); G=G.maximum(G.T); Gc=G.tocoo(); a,b=Gc.row,Gc.col
    X=feat(C); near=cKDTree(p).query(p,k=16,workers=-1)[1]
    # ---- each cell's vote, by its nearest example colour
    col=[i for i,t in enumerate(PT) if t.get('colours') and not('spot' in t or 'beside' in t or 'shape' in t)]; U=np.full((n,len(col)),np.inf)
    for j,i in enumerate(col): U[:,j]=cKDTree(feat(lin(np.array(PT[i]['colours'],float)/255))).query(X)[0]
    Q=np.exp(-((U**2-U.min(1,keepdims=True)**2)/(2*o.sigma**2))); Q/=Q.sum(1,keepdims=True); sure=np.clip(lum(C)/o.dark,.02,1)**1.
    w=np.exp(-((X[a,:2]-X[b,:2])**2).sum(1)/(2*(1.5*o.sigma)**2))*np.maximum((nn[a]*nn[b]).sum(1),.1); A=coo_matrix((w,(a,b)),(n,n)).tocsr(); deg=np.asarray(A.sum(1)).ravel(); lam=6*(o.cell/o.smooth)**2*sure+1e-5
    M=diags(deg+lam)-A; R=np.stack([cg(M,lam*Q[:,j],rtol=1e-5,maxiter=2000,M=diags(1/(deg+lam)))[0] for j in range(len(col))],1); lab=np.array(col)[R.argmax(1)]
    def comps(mask): i=np.nonzero(mask)[0]; nc,l=connected_components(G[i][:,i],False); return i,nc,l
    tot=ar.sum()
    def islands(lab,fixed=()):
        for _ in range(6):
            moved=0; todo=[]
            for i in range(nP):
                if i in fixed or not (lab==i).any(): continue
                ix,nc,l=comps(lab==i); sz=np.bincount(l,ar[ix]); todo+=[(sz[q],ix[l==q]) for q in np.nonzero(sz<PT[i].get('island',o.island)*tot)[0]]
            for z,ix in sorted(todo,key=lambda t:t[0]):
                nb=G[ix].indices; x=lab[nb][lab[nb]!=lab[ix[0]]]; x=x[~np.isin(x,list(fixed))] if len(fixed) else x
                if not len(x): o_=np.nonzero(~np.isin(np.arange(n),ix))[0]; x=lab[o_[((p[o_]-p[ix].mean(0))**2).sum(1).argpartition(8)[:8]]]   # a loose flake: what lies nearest
                if len(x): lab[ix]=np.bincount(x).argmax(); moved+=1
            if not moved: break
        return lab
    raw=lab.copy(); lab=islands(lab)
    # ---- thickness: the largest ball that fits inside, touching the surface here
    vt=cKDTree(W); r=np.full(nv,.15*diag)
    for _ in range(40):
        z,j=vt.query(W-WN*r[:,None],workers=-1); q=W-W[j]; den=2*(WN*q).sum(1); m=(z<r*.999)&(j!=np.arange(nv))&(den>1e-9)
        if not m.any(): break
        r[m]=np.minimum(r[m],(q[m]**2).sum(1)/den[m])
    th=r[vt.query(p,workers=-1)[1]]; th=np.median(th[kd.query(p,k=64,workers=-1)[1]],1)/diag
    for i,t in enumerate(PT):
        if 'shape' not in t: continue
        ix,nc,l=comps(th<t['shape']['thin']); ok=np.ones(nc,bool); sz=np.bincount(l,ar[ix])
        if t['shape'].get('reaches')=='bottom': lo=np.full(nc,np.inf); np.minimum.at(lo,l,p[ix,1]); ok=lo<V[:,1].min()+.01*diag
        tops=[]
        for q_ in np.nonzero(ok&(sz>.1*sz[ok].max()))[0]:
            jx=ix[l==q_]; lo_=jx[p[jx,1]<V[:,1].min()+.01*diag]; far=dijkstra(G[jx][:,jx],indices=np.nonzero(np.isin(jx,lo_))[0],min_only=True)
            # a stalk ends where its girth jumps: thin feathers hanging round its top are not part of it
            st_=2*s; bn=(far/st_).astype(int); gi=np.convolve(np.bincount(bn,ar[jx])/st_,np.ones(3)/3,'same'); e_=len(gi)
            mt=np.array([np.median(th[jx[bn==z_]]) if (bn==z_).any() else 0 for z_ in range(len(gi))]); sh_=t['shape'].get('shaft',0); m_=np.nonzero(mt>=sh_)[0]; m_=int(m_[0]) if len(m_) else len(gi)
            for z_ in range(m_,len(gi)):
                if gi[z_]>t['shape'].get('flare',1.6)*gi[m_:z_+1].min(): e_=z_; break
            keep=(bn<e_)&((bn<=m_)|(th[jx]>.7*sh_)); on=np.zeros(n,bool); on[jx[keep]]=True
            off=dijkstra(G,indices=np.nonzero(~on&(G@on.astype(float)>0))[0],min_only=True,limit=.02*diag); tip=off>.006*diag; ky,nc2,l2=comps(on&tip); body=np.zeros(n,bool); body[ky[l2==np.bincount(l2).argmax()]]=True   # narrow tongues go: shrink, keep the main piece, grow back
            on&=dijkstra(G,indices=np.nonzero(body)[0],min_only=True,limit=.02*diag)<=.0075*diag; ky,nc2,l2=comps(~on); on[ky[l2!=np.bincount(l2,ar[ky]).argmax()]]|=np.isin(ky[l2!=np.bincount(l2,ar[ky]).argmax()],jx); keep=on[jx]
            lab[jx[keep]]=i; tops.append(dict(girth=round(float(gi.min()),3),length=round(e_*st_,3),cut_from=round(len(gi)*st_,3)))
        rep.setdefault('stalks',{})[t['name']]=tops; lab=islands(lab,{i})
    # ---- photo seeds
    seeds={}
    if any('photo' in t for t in PT):
        ph=np.asarray(Image.open(o.photo).convert('RGB')).astype(float); K=np.median(np.r_[ph[:8].reshape(-1,3),ph[-8:].reshape(-1,3)],0); M2=cv2.morphologyEx((np.abs(ph-K).sum(-1)>160).astype(np.uint8),cv2.MORPH_OPEN,np.ones((3,3)))
        ys,xs=np.nonzero(M2); bb=np.array([xs.min(),ys.min(),xs.max()+1,ys.max()+1.]); mid=(V.max(0)+V.min(0))/2; vw=CL['view']
        def cam(az,el):
            x,y=np.radians(az),np.radians(el); f_=np.array([np.sin(x)*np.cos(y),np.sin(y),np.cos(x)*np.cos(y)]); rt=unit(np.cross([0,1,0],f_)); up=np.cross(f_,rt); z=lambda v: vw['distance']-(v-mid)@f_; uv=lambda v: np.c_[(v-mid)@rt,-((v-mid)@up)]/z(v)[:,None]
            u=uv(W); lo,hi=u.min(0),u.max(0); sc=((bb[2:]-bb[:2])/(hi-lo)).mean(); return f_,z,lambda v:(uv(v)-(lo+hi)/2)*sc+(bb[:2]+bb[2:])/2
        def score(az,el):
            x=cam(az,el)[2](W); m=np.zeros(M2.shape,np.uint8)
            for t in np.round(x[f]*8).astype(np.int32): cv2.fillConvexPoly(m,t,1,shift=3)
            return (m&M2).sum()/(m|M2).sum()
        best=(score(vw['az'],vw['el']),vw['az'],vw['el'])
        for step in (6,3,1.5): best=max([best]+[(score(best[1]+x*step,best[2]+y*step),best[1]+x*step,best[2]+y*step) for x in (-1,0,1) for y in (-1,0,1) if x or y])
        rep['photo_fit']=dict(overlap=round(float(best[0]),3),az=best[1],el=best[2]); f_,z,pr=cam(*best[1:]); pix=pr(p); dep=z(p); front=nn@f_>.15
        # the mirror plane, if the shape has one: up stays up
        mirror=None
        if CL.get('mirror',True):
            sub=W[np.random.default_rng(0).permutation(nv)[:4000]]; ce=(W.max(0)+W.min(0))/2; cand=[]
            for ang in np.radians(np.arange(0,180,3)): m_=np.array([np.cos(ang),0,np.sin(ang)]); cand.append((np.mean(vt.query(sub-2*((sub-ce)@m_)[:,None]*m_,workers=-1)[0]),ang))
            e_,ang=min(cand); m_=np.array([np.cos(ang),0,np.sin(ang)]); rep['mirror']=dict(error=round(float(e_/diag),4)); mirror=(lambda v:v-2*((v-ce)@m_)[...,None]*m_) if e_<.02*diag else None
        for i,t in enumerate(PT):
            got=[]
            for pt in t.get('photo',[]):
                m=np.nonzero((np.hypot(*(pix-pt).T)<4)&front)[0]
                if not len(m): m=np.nonzero(front)[0]; m=m[np.hypot(*(pix[m]-pt).T).argsort()[:8]]
                y=p[m[dep[m].argmin()]]; got.append(y); got+=[mirror(y)] if mirror else []
            seeds[i]=np.array(got)
    # ---- parts that grow from their seeds, closed in by another part
    for i,t in enumerate(PT):
        if 'beside' not in t: continue
        wall=names.index(t['beside']); ex=cKDTree(feat(lin(np.array(t['colours'],float)/255))).query(X)[0]; wa=cKDTree(feat(lin(np.array(PT[wall]['colours'],float)/255))).query(X)[0]
        # own votes against the wall's, spread the same way, but only inside reach of the seeds
        src=np.unique(kd.query(seeds[i])[1]); gd=dijkstra(G,indices=src,min_only=True,limit=t.get('reach',.08)*diag); zone=(gd<np.inf)&(th<t.get('thin',1)); pw=1/(1+np.exp(np.clip((ex**2-wa**2)/(2*o.sigma**2),-30,30)))
        lm=lam.copy(); lm[src]+=50; pw[src]=1; v_=cg(diags(deg+lm)-A,lm*pw,rtol=1e-5,maxiter=2000)[0]; ix,nc,l=comps(zone&(v_>.5)); hit=np.unique(l[np.isin(ix,src)]); lab[ix[np.isin(l,hit)]]=i
        # close it: what lies between two edges of it (a dark underside) is it too
        c_=t.get('close',0)*diag
        if c_: D1=dijkstra(G,indices=np.nonzero(lab==i)[0],min_only=True,limit=2*c_); D2=dijkstra(G,indices=np.nonzero(~((D1<c_)&zone)&(D1<3*c_))[0],min_only=True,limit=2*c_); lab[(D1<c_)&zone&(D2>=c_)]=i
        # gaps inside it and crumbs round it go to what surrounds them
        ix,nc,l=comps(zone&(lab!=i)); sz=np.bincount(l,ar[ix]); t_=(lab==i); 
        for q_ in range(nc):
            jx=ix[l==q_]; nb=np.setdiff1d(G[jx].indices,jx)
            if len(nb) and sz[q_]<ar[t_].sum() and t_[nb].mean()>.8: lab[jx]=i
    # ---- small round marks
    for i,t in enumerate(PT):
        if 'spot' not in t: continue
        rad=t['spot']*diag; ex=cKDTree(feat(lin(np.array(t['colours'],float)/255))); tl=cKDTree(P); LF=feat(L); lv=lum(L); rep.setdefault('spots',{})[t['name']]=[]
        wall=feat(lin(np.array([c for q_ in PT if q_ is not t for c in q_.get('colours',[])],float)/255)) if any(q_.get('colours') for q_ in PT) else None
        for y in seeds[i]:
            cn=np.nonzero(np.linalg.norm(p-y,axis=1)<t.get('search',3)*rad)[0]; sc=[]
            like=lambda ii: (ex.query(LF[ii])[0]<cKDTree(wall).query(LF[ii])[0])|(lv[ii]<.02)
            for j in cn:
                ii=np.array(tl.query_ball_point(p[j],1.7*rad)); ii=ii[(N[ii]@nn[j])>.2]; rr=np.linalg.norm(P[ii]-p[j],axis=1); k_=like(ii).astype(float); in_=rr<rad
                sc.append(-1 if in_.sum()<8 or (~in_).sum()<8 else np.average(k_[in_],weights=area[ii][in_])-np.average(k_[~in_],weights=area[ii][~in_])-.15*np.linalg.norm(p[j]-y)/(t.get('search',3)*rad))
            j=cn[int(np.argmax(sc))]; rep['spots'][t['name']].append(dict(score=round(float(max(sc)),2),moved=round(float(np.linalg.norm(p[j]-y)/rad),2),at=p[j].round(3).tolist())); spots.append((i,p[j],nn[j],rad))
    # ---- back to texels
    tl=cKDTree(np.c_[p,nn*s]).query(np.c_[P,N*s],workers=-1)[1]; out=lab[tl]
    for i,y,n_,rad in spots: out[(np.linalg.norm(P-y,axis=1)<rad)&(N@n_>0)]=i
    rep['cells']=int(n); rep['moved_by_smoothing']=round(float(ar[raw!=lab].sum()/tot),4); rep['vote_alone_disagrees']=round(float(ar[np.array(col)[Q.argmax(1)]!=lab].sum()/tot),4); return out
spots=[]
if o.use_labels: lt=np.load(o.use_labels)['labels']; assert lt.shape==(S,S),'labels are for another layout'; lt=lt[use].astype(int)
else: lt=labels()
# ---- roughness image
base=mat['pbrMetallicRoughness'].get('roughnessFactor',1.); R=np.array([p['roughness'] for p in PT],float)[lt]
vy=np.array([p.get('vary',0) for p in PT],float)[lt]
if vy.any():   # darker marks than their surroundings a little smoother, or rougher with a minus sign
    Y=np.zeros((S,S),np.float32); Y[use]=lum(lin(img[use]/255.))**(1/2.2); w_=cv2.blur(use.astype(np.float32),(33,33)); R+=vy*np.clip((Y-cv2.blur(Y,(33,33))/np.maximum(w_,1e-6))[use]/.25,-1,1)
R=np.clip(base+o.strength*(R-base),.04,1); full=np.full((S,S),-1); full[use]=lt; idx=distance_transform_edt(~use,return_distances=False,return_indices=True); mr=np.zeros((S,S,3),np.uint8); mr[...,0]=255; g_=np.zeros((S,S)); g_[use]=R; mr[...,1]=np.rint(g_[idx[0],idx[1]]*255); full=full[idx[0],idx[1]]
if o.save_labels: np.savez_compressed(o.save_labels,labels=full.astype(np.int8),names=names)
if o.labels: pal=np.array([p.get('show',[(i*83+60)%256,(i*151+90)%256,(i*47+120)%256]) for i,p in enumerate(PT)],np.uint8); Image.fromarray(pal[full]).save(o.labels)
h_=io.BytesIO(); Image.fromarray(mr).save(h_,'PNG',optimize=True); d=h_.getvalue(); Bn=bytearray(B); Bn+=b'\0'*(-len(Bn)%4); J['bufferViews'].append(dict(buffer=0,byteOffset=len(Bn),byteLength=len(d))); Bn+=d+b'\0'*(-len(d)%4)
J['images'].append(dict(bufferView=len(J['bufferViews'])-1,mimeType='image/png')); t=dict(J['textures'][tex]); t['source']=len(J['images'])-1; J['textures'].append(t)
m=mat['pbrMetallicRoughness']; m['metallicRoughnessTexture']=dict(index=len(J['textures'])-1); m['roughnessFactor']=1.; m['metallicFactor']=o.metallic;   # roughness lives in the map (green), so its factor is 1
J['buffers'][0]['byteLength']=len(Bn); s=json.dumps(J).encode(); s+=b' '*(-len(s)%4)
Path(o.out).write_bytes(struct.pack('<4sII',b'glTF',2,28+len(s)+len(Bn))+struct.pack('<I4s',len(s),b'JSON')+s+struct.pack('<I4s',len(Bn),b'BIN\0')+Bn)
vx=cKDTree(P[::7]); rep['parts']={nm:dict(roughness=PT[i]['roughness'],surface_share=round(float(area[lt==i].sum()/area.sum()),4),texels=int((lt==i).sum()),median_colour=np.median(img[use][lt==i],0).tolist() if (lt==i).any() else None) for i,nm in enumerate(names)}
missing=[nm for nm in names if not rep['parts'][nm]['texels']]; rep['missing']=missing
print(json.dumps(rep,indent=1)); 
if o.report: Path(o.report).write_text(json.dumps(rep,indent=1))
if missing: print('parts: WARNING nothing found for',', '.join(missing))

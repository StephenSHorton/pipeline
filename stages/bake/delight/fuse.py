"""Step 3: what the model says about the light, carried back onto the sharp paint.

  fuse.py --in painted.glb --views v768 --runs lighting_plain[,...] --out delit.glb [--strength 1 --hue 1 --level .68]
The model's own albedo is soft and loses small marks, so only its SLOW ratio to the paint is used: gain = albedo / paint, both averaged over the same
patch of surface. Every mark inside a patch moves with the patch, so contrast inside it is kept and no texel is judged by its own brightness.
1. each view's albedo is gathered per vertex, weighted by facing and distance from outlines; one brightness gain per view makes views agree.
2. the patches stop where the model sees another material or where the light itself steps (a hard painted shadow).
3. where the lift is deep the paint's colour cast is not trusted: the slow colour flows in along the surface from the nearest lit parts, and does not
   cross a step in the model's albedo (feather to leg, feather to comb). The model's own hue is not used: it turns shade orange.
   Where the model's albedo differs in hue from that lit surface it is another material and keeps its colour; so does a texel far off its patch's hue.
--seen / --start: a second look. The model is shown pass one's result; what light it still finds is added to pass one's, all on the original paint.
4. level: the brightest large part of the paint is set to this linear brightness (only ever down), which leaves headroom for the game's light.
strength 0 copies the file."""
import argparse,shutil,time; from lane import *; from scipy import sparse; from scipy.sparse.linalg import splu; from scipy.spatial import cKDTree; from scipy.ndimage import gaussian_filter,map_coordinates,distance_transform_edt
ap=argparse.ArgumentParser(); A_=ap.add_argument; A_('--in',dest='src',required=True); A_('--views',required=True); A_('--runs',required=True); A_('--out',required=True); A_('--seen',help='the paint the views were drawn from, if not --in'); A_('--start',help='gain.npz of the pass that made --seen'); A_('--gain',help='write the total gain so far here'); A_('--report'); A_('--debug')
A_('--strength',type=float,default=1.,help='0 = off (same bytes), 1 = all of it'); A_('--hue',type=float,default=1.,help='how far deep shade takes its slow colour from lit surface, 0-1'); A_('--level',type=float,default=.68,help='linear brightness of the brightest large part; 0 = leave')
A_('--patch',type=float,default=.02,help='patch radius as a share of the diagonal'); A_('--material',type=float,default=.35,help='albedo step (log) that ends a patch'); A_('--step',type=float,default=.5,help='light step (log) that ends a patch')
A_('--max-gain',type=float,default=10.); A_('--deep',default='1.5,2.5',help='lift where colour starts to be replaced, and where fully')
A_('--burnt',type=float,default=.5,help='how far burnt-out paint (a channel at its ceiling, so its hue is wrong) takes its slow colour from lit paint that is not, 0-1'); A_('--same',default='0.3,0.7',help='hue step off the warm-cool line (log) in the model\'s albedo still taken for one material, and where it surely is another'); A_('--ceiling',type=float,default=.9,help='linear; no channel ends above it')
o=ap.parse_args()
if o.strength==0: shutil.copyfile(o.src,o.out); print('strength 0: copied'); raise SystemExit
t0=time.time(); m=Mesh(o.src).texels(); W=m.weld; nv=W.max()+1; VP=np.zeros((nv,3)); VP[W]=m.V; VN=np.zeros((nv,3)); VN[W]=m.N; vs=W[m.F[m.own[m.use]]]; b=m.bar.clip(0,1); Cl=lin(m.C); Sl=lin(Mesh(o.seen).img[m.use]/255.) if o.seen else Cl; nt=len(m.P)
splat=sparse.csr_matrix((b.ravel(),(vs.ravel(),np.repeat(np.arange(nt),3))),shape=(nv,nt)); up=splat.T.tocsr()   # texels -> vertices, and back
f=W[m.F]; e=np.concatenate([f[:,[0,1]],f[:,[1,2]],f[:,[2,0]]]); e=np.unique(np.sort(e,1),axis=0); e=e[e[:,0]!=e[:,1]]; adj=lambda w:sparse.csr_matrix((np.r_[w,w],(np.r_[e[:,0],e[:,1]],np.r_[e[:,1],e[:,0]])),shape=(nv,nv))
area=np.zeros(nv); g=np.linalg.norm(np.cross(m.V[m.F[:,1]]-m.V[m.F[:,0]],m.V[m.F[:,2]]-m.V[m.F[:,0]]),axis=1)/6; [np.add.at(area,f[:,k],g) for k in range(3)]
el=np.linalg.norm(VP[e[:,0]]-VP[e[:,1]],axis=1); ll=lambda c:np.log(np.maximum(c@LUM,1e-4))
# 1. the model's albedo per vertex and view
al=[]; ws=[]; names=[]
for run in o.runs.split(','):
    J=json.loads((Path(run)/'run.json').read_text()); space=J['props']['albedo']['prediction_space']
    for p in sorted(Path(run).glob('*.npy')):
        A=np.load(p)[0].astype(float).clip(0,1); A=lin(A) if space=='srgb' else A; z=np.load(Path(o.views)/f'{p.stem}.npz'); q=z['q']; i=np.clip(q.astype(int),0,A.shape[0]-1); n=z['nv'].astype(float)
        w=np.where(z['seen'],np.clip((n-.12)/.55,0,1)*np.clip((z['far'][i[:,1],i[:,0]]-1.5)/8,0,1),0); s=w>0; a=np.zeros((nt,3)); a[s]=np.stack([map_coordinates(A[...,c],[q[s,1]-.5,q[s,0]-.5],order=1,mode='nearest') for c in range(3)],1)
        al.append(splat@(a*w[:,None])); ws.append(splat@w); names.append(f'{run}/{p.stem}')
al=np.stack(al); ws=np.stack(ws); K=len(al); cnt=np.asarray(splat.sum(1)).ravel(); share=ws/np.maximum(cnt,1e-9); ok=share>.1; L=np.where(ok,ll(al/np.maximum(ws,1e-9)[...,None]),0)
# one brightness gain per view (log), least squares over what two views both see; robust: refit without the worst
def solve(th):
    M=np.zeros((K,K)); r=np.zeros(K)
    for x in range(K):
        for y in range(x+1,K):
            s=ok[x]&ok[y]&(np.abs(L[y]-L[x]+th[y]-th[x])<1.2); 
            if s.sum()<30: continue
            w=np.minimum(share[x],share[y])[s]*area[s]; d=np.sum(w*(L[y]-L[x])[s]); w=w.sum(); M[x,x]+=w; M[y,y]+=w; M[x,y]-=w; M[y,x]-=w; r[x]+=d; r[y]-=d
    return np.linalg.solve(M+np.eye(K)*M.trace()/K*.01,r)
th=np.zeros(K)
for _ in range(4): th=solve(th)
d0=[]; d1=[]
for x in range(K):
    for y in range(x+1,K):
        s=ok[x]&ok[y]; d0.append(np.abs(L[y]-L[x])[s]); d1.append(np.abs(L[y]-L[x]+th[y]-th[x])[s])
agree=(float(np.median(np.concatenate(d0))),float(np.median(np.concatenate(d1))))
wt=ws*share; A=(al*(np.exp(th)[:,None]*share)[...,None]).sum(0)/np.maximum(wt.sum(0),1e-9)[:,None]; known=share.max(0)>.1
pv=lambda x:(splat@x)/np.maximum(cnt,1e-9)[:,None]; I,I0,bu=pv(Sl),pv(Cl),pv((m.C.max(1)>.98)[:,None]*1.); has=cnt>.2
def harmonic(x,k):
    if k.all(): return x
    a=adj(1/np.maximum(el,1e-6)); lap=(sparse.diags(np.asarray(a.sum(1)).ravel()+1e-9)-a).tocsr(); u=np.nonzero(~k)[0]; x=x.copy(); x[u]=splu(lap[u][:,u].tocsc()+sparse.identity(len(u))*1e-6).solve(-(lap[u][:,np.nonzero(k)[0]]@x[k])); return x
I,I0=(np.exp(harmonic(np.log(np.maximum(x,1e-5)),has)) for x in (I,I0)); bu=harmonic(bu,has); A=np.exp(harmonic(np.log(np.maximum(A,1e-5)),known))
# 2. patches
def walk(w,radius,x):   # diffusion to this radius (m)
    s2=float(np.median(el))**2; a=adj(w); dg=np.asarray(a.sum(1)).ravel(); top=float(np.percentile(dg,99)); P=sparse.diags(1/np.maximum(dg,top))@a; P=P+sparse.diags(1-np.asarray(P.sum(1)).ravel())
    for _ in range(max(1,int(round(radius**2/s2)))): x=P@x
    return x
R=o.patch*m.diag; base=np.ones(len(e)); a_=area[:,None]; sm=lambda w,r,x:(lambda y:y[:,:-1]/y[:,-1:])(walk(w,r,np.c_[x*a_,a_]))
As,Is=sm(base,R*.4,A),sm(base,R*.4,I); G0=(ll(As)-ll(Is)); la=np.log(np.maximum(As,1e-4)); dm=np.linalg.norm(la[e[:,0]]-la[e[:,1]],axis=1); dg=np.abs(G0[e[:,0]]-G0[e[:,1]]); hop=R*.4/np.maximum(el,1e-6)   # differences per patch-ish length, not per edge
w=np.exp(-.5*(dm*hop/o.material)**2-.5*(dg*hop/o.step)**2)+1e-4; As,Is=sm(w,R,A),sm(w,R,I); G=ll(As)-ll(Is)
order=np.argsort(G); cw=np.cumsum(area[order]); lit=float(G[order][np.searchsorted(cw,.1*cw[-1])]); lift=G-lit+(np.load(o.start)['lift'] if o.start else 0)   # the least-lifted tenth counts as fully lit
# 3. slow colour from lit surface of the same material
Io=sm(w,R,I0); chroma=lambda c:np.log(np.maximum(c,1e-4))-ll(c)[:,None]; ss=lambda x,lo,hi:(lambda t:t*t*(3-2*t))(np.clip((x-lo)/(hi-lo),0,1)); ci=chroma(Io); lo,hi=np.log([float(x) for x in o.deep.split(',')])
deep=ss(lift,lo,hi); ok_=lift<lo*.5; ca=chroma(sm(base,R*.2,A))
wm=np.exp(-.5*(dm*hop/o.material)**2)+1e-5; a2=adj(wm); lap=sparse.diags(np.asarray(a2.sum(1)).ravel())-a2; bu=sm(base,R*.4,bu)[:,0]; flow=lambda k:(lambda sd:splu((lap+sparse.diags(sd)).tocsc()).solve(sd[:,None]*np.c_[ci,ca]))(np.where(k,10.,1e-7)); want=flow(ok_)
cl,ch=[float(x) for x in o.same.split(',')]; AX=np.array([[-.65,1,-.35],[.15,0,-.15]]); apart=lambda a,b:np.abs((a-b)@AX.T).sum(1)   # light and bounce move colour between warm and cool; a step off that line (feather to comb) is material
same=1-ss(apart(ca,want[:,3:]),cl,ch); step=(want[:,:3]-ci)*(same*deep*o.hue)[:,None]
if o.burnt and (bu>.5).any(): w2=flow(ok_&(bu<.2)); step+=(w2[:,:3]-ci)*((1-ss(apart(ca,w2[:,3:]),cl,ch))*(1-deep)*ss(bu,.1,.6)*o.burnt)[:,None]
H=sm(w,R*.5,step)
g=np.minimum(lift,np.log(o.max_gain))     # lit surface stays, the rest comes up to it
T=o.strength*g[:,None]+min(o.strength,1)*H; us=(up@np.c_[g,min(o.strength,1)*H,ci,deep])/np.asarray(up.sum(1)); off=np.linalg.norm(np.log(np.maximum(Cl,2e-3))-np.log(np.maximum(Cl@LUM,2e-3))[:,None]-us[:,4:7],axis=1); Hx=us[:,1:4]*(1-ss(off,.8,1.6))[:,None]; new=Cl*np.exp(o.strength*us[:,:1]+Hx)
# a nearly black texel has no colour of its own left after 8 bits: lifted, it would come out as coloured noise. It keeps its brightness and takes the patch's colour
Y0=Cl@LUM; q=(us[:,7]*ss(-np.log(Y0+1e-5),-np.log(.04),-np.log(.006))*min(o.strength,1)*o.hue)[:,None]; tint=np.exp(us[:,4:7]+us[:,1:4]); tint/=(tint@LUM)[:,None]; new=(1-q)*new+q*(new@LUM)[:,None]*tint
# no channel may come out on top that is on top neither in the paint nor in the patch's colour: red darkened towards white must not pass through green
top=(Cl>=Cl.max(1,keepdims=True)-1e-9)|(tint>=tint.max(1,keepdims=True)-1e-9); new=np.where(Hx.any(1)[:,None],np.minimum(new,(new*top).max(1,keepdims=True)),new)
if o.gain: np.savez(o.gain,lift=lift)
# 4. level: median of the brightest large part
v=Io*np.exp(T); y=v@LUM; order=np.argsort(-y); cw=np.cumsum(area[order]); ref=float(y[order][np.searchsorted(cw,.25*cw[-1])]); k=min(1.,o.level/ref)**min(o.strength,1) if o.level else 1.
new*=k; top=new.max(1); c_=o.ceiling; knee=.75*c_; s=top>knee; new[s]*=((knee+(c_-knee)*np.tanh((top[s]-knee)/(c_-knee)))/top[s])[:,None]
out=m.img.copy(); out[m.use]=np.rint(srgb(new)*255).clip(0,255).astype(np.uint8); ix=distance_transform_edt(~m.use,return_distances=False,return_indices=True); out[~m.use]=out[ix[0],ix[1]][~m.use]; m.write(o.out,out)
rep=dict(runs=o.runs,settings={x:v for x,v in vars(o).items() if x not in('src','out','report','debug')},view_disagreement_log=dict(before=round(agree[0],3),after_gain=round(agree[1],3)),view_gain={n:round(float(np.exp(x)),3) for n,x in zip(names,th)},seen_by_no_view=round(float(1-area[known].sum()/area.sum()),4),lift=dict(median=round(float(np.exp(np.median(lift))),2),p90=round(float(np.exp(np.percentile(lift,90))),2),over3=round(float(area[lift>np.log(3)].sum()/area.sum()),3)),level_gain=round(k,3),seconds=round(time.time()-t0,1)); print(json.dumps(rep))
if o.report: Path(o.report).write_text(json.dumps(rep,indent=1))
if o.debug:    # paint-shaped pictures for the other scripts to draw
    D=Path(o.debug); D.mkdir(parents=True,exist_ok=True); Image.fromarray(out).save(D/'albedo.png')
    for n,x in (('model_albedo',srgb(As)),('model_light',srgb(np.exp(-lift)[:,None].repeat(3,1)))):
        q=m.img.copy(); q[m.use]=np.rint((up@x).clip(0,1)*255).astype(np.uint8); q[~m.use]=q[ix[0],ix[1]][~m.use]; m.write(D/f'{n}.glb',q)

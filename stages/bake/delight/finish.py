"""Last step of delit.sh: what the model says about the light, applied with care.   finish.py --in paint.glb --lit full_removal.glb --out out.glb [settings]

--lit is the paint with ALL the light the model found taken out (fuse.py). This step decides how much of that to use where:
1. --strength   how much of the light comes out on the main material (0 copies the input file byte for byte).
2. --other      the share of it used on other materials (surface whose hue is far from the commonest one: a red comb, skin). Lifting those fully washes them out.
3. --tame       a deeply lifted texel has little colour of its own left; its hue goes this far back to the middle hue of its patch, which calms ochre and blue specks.
                (Taking the hue from the nearest well lit surface instead was tried: it tinted the thighs pink from the legs.)
4. --level      brightness of the result, times this; --knee / --ceiling keep every channel under the top so the game's light has room.
Nothing here knows the subject. It does assume one main material that covers most of the surface."""
import argparse,json,shutil,time; from lane import *; from scipy.spatial import cKDTree; from scipy.ndimage import distance_transform_edt
ap=argparse.ArgumentParser(); A_=ap.add_argument; A_('--in',dest='src',required=True); A_('--lit',required=True); A_('--out',required=True); A_('--report')
A_('--strength',type=float,default=1.); A_('--other',type=float,default=.35); A_('--tame',type=float,default=.85); A_('--level',type=float,default=1.1);
A_('--patch',type=float,default=.015,help='patch radius, share of the diagonal'); A_('--apart',default='.25,.6',help='hue distance (log) from the main hue where another material starts, and where it surely is one'); A_('--deep',default='1.5,3',help='lift where the hue starts to be replaced, and where fully')
A_('--knee',type=float,default=.72); A_('--ceiling',type=float,default=.97); o=ap.parse_args()
if o.strength==0: shutil.copyfile(o.src,o.out); print('strength 0: copied'); raise SystemExit
t0=time.time(); pair=lambda s:[float(v) for v in s.split(',')]; ss=lambda x,lo,hi:(lambda t:t*t*(3-2*t))(np.clip((x-lo)/(hi-lo),0,1)); e=.003
m=Mesh(o.src).texels(); U,P=m.use,m.P; b=np.log(lin(m.C)+e); a=np.log(lin(Mesh(o.lit).img[U]/255.)+e); c=a-(a@LUM)[:,None]; x=a-b; lift=x@LUM
r=o.patch*m.diag; rng=np.random.default_rng(0); g=rng.choice(len(P),min(150000,len(P)),replace=False); A=rng.choice(len(P),min(30000,len(P)),replace=False); ii=cKDTree(P[g]).query(P[A],64,distance_upper_bound=r)[1]; ii=np.where(ii<len(g),ii,ii[:,:1])
med=np.median(c[g][ii],1); main=np.median(med,0); far=np.linalg.norm(med-main,axis=1); wa=ss(far,*pair(o.apart))
dd,jj=cKDTree(P[A]).query(P,8,workers=-1); q=np.exp(-.5*(dd/(.4*r))**2)+1e-9; q/=q.sum(1,keepdims=True); w=(wa[jj]*q).sum(1)
tgt=np.einsum('ijk,ij->ik',med[jj],q); new=b+x*(o.strength*(1-w)+o.strength*o.other*w)[:,None]; lo,hi=np.log(pair(o.deep)); deep=ss(lift,lo,hi)*(1-w)*o.tame*min(o.strength,1); new+=deep[:,None]*(tgt-(new-(new@LUM)[:,None]))
y=(np.exp(new)-e).clip(0)*(1+(o.level-1)*min(o.strength,1)); top=y.max(1); s=top>o.knee; z=o.ceiling-o.knee; y[s]*=((o.knee+z*np.tanh((top[s]-o.knee)/z))/top[s])[:,None]
out=m.img.copy(); out[U]=np.rint(srgb(y)*255).clip(0,255).astype(np.uint8); ix=distance_transform_edt(~U,return_distances=False,return_indices=True); out[~U]=out[ix[0],ix[1]][~U]; m.write(o.out,out)
rep=dict(settings={k:v for k,v in vars(o).items() if k not in('src','lit','out','report')},other_material_share=round(float(w.mean()),4),hue_replaced_share=round(float(deep.mean()),4),lift_p50_p90=[round(float(np.exp(v)),2) for v in np.percentile(lift,[50,90])],seconds=round(time.time()-t0,1)); print(json.dumps(rep))
if o.report: Path(o.report).write_text(json.dumps(rep,indent=1))

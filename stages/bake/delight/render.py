"""Step 1: plain paint (and a lit version) from every camera on a neutral ground.  render.py in.glb outdir [--res 768 --bg 0.5]"""
import argparse,time; from lane import *; from scipy.ndimage import maximum_filter,minimum_filter,distance_transform_edt
ap=argparse.ArgumentParser(); ap.add_argument('src'); ap.add_argument('out'); ap.add_argument('--res',type=int,default=768); ap.add_argument('--bg',type=float,default=.5,help='background, sRGB 0-1'); o=ap.parse_args()
O=Path(o.out); O.mkdir(parents=True,exist_ok=True); t=time.time(); m=Mesh(o.src).texels(); np.savez(O/'texels.npz',P=m.P.astype('f4'),N=m.TN.astype('f4'),C=m.C.astype('f4'))
Q=2; R=o.res; chk=[]
for name,az,el in cameras():
    c=Cam(m,az,el,R*Q); own,bar,zb=view(m,c)
    key=unit(c.f+.5*c.u+.5*c.r)    # lit version: soft lamp by the camera, up and right, plus even fill
    for kind,f in (('plain',lambda n,p:1.),('lit',lambda n,p:(.45+.75*np.maximum(n@key,0))[:,None])):
        h,col,n,_=shade(m,own,bar,m.img,f); I=np.full((R*Q,R*Q,3),lin(np.array(o.bg))); I[h]=np.minimum(col,1); I=I.reshape(R,Q,R,Q,3).mean((1,3)); Image.fromarray(np.rint(srgb(I)*255).astype(np.uint8)).save(O/f'{name}.{kind}.png')
        if kind=='plain': A=np.zeros((R*Q,R*Q,3)); A[h]=col
    q,nv,seen=visible(m,c,zb); s=np.nonzero(seen&(nv>.5))[0][::50]; e=np.abs(srgb(A[q[s,1].astype(int),q[s,0].astype(int)])-m.C[s]).mean(1); chk.append(np.median(e))
    d=np.where(zb>0,1/np.maximum(zb,1e-9),1e9); jump=(maximum_filter(np.where(zb>0,d,-1e9),3)-minimum_filter(d,3)>.02*m.diag)|(minimum_filter(zb,3)<=0); far=distance_transform_edt(~jump)[::Q,::Q]/Q   # pixels to the nearest outline or fold
    np.savez_compressed(O/f'{name}.npz',q=(q/Q).astype('f4'),nv=nv.astype('f2'),seen=seen,far=far.astype('f4'),mask=(own>=0).reshape(R,Q,R,Q).mean((1,3)).astype('f4')); print(f'{name} seen {seen.mean():.3f} median texel/render difference {chk[-1]*255:.2f}/255',flush=True)
print('texels',len(m.P),'seconds',round(time.time()-t,1))

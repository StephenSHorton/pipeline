"""Step 2: one Marigold checkpoint over the pictures.  infer.py appearance|lighting views outdir --kind plain [--only a,b --ens 4 --steps 4]
Float32 on the GPU, fixed seed, weights read from --models (or $MARIGOLD_MODELS) only, never downloaded here. Waits for free memory first."""
import argparse,json,os,re,resource,subprocess,time; os.environ['HF_HUB_OFFLINE']='1'
from pathlib import Path; import numpy as np, torch; from PIL import Image; from diffusers import MarigoldIntrinsicsPipeline
ap=argparse.ArgumentParser(); ap.add_argument('net'); ap.add_argument('views'); ap.add_argument('out'); ap.add_argument('--kind',default='plain'); ap.add_argument('--only'); ap.add_argument('--ens',type=int,default=4); ap.add_argument('--steps',type=int,default=4); ap.add_argument('--res',type=int,default=768); ap.add_argument('--dev',default='mps'); ap.add_argument('--files'); ap.add_argument('--models',default=os.environ.get('MARIGOLD_MODELS'),help='folder holding lighting/ and appearance/'); o=ap.parse_args()
if not o.models: raise SystemExit('infer.py: give --models or set MARIGOLD_MODELS')
def free():
    t=subprocess.run(['vm_stat'],capture_output=True,text=True).stdout; g=lambda k:int(re.search(k+r':\s+(\d+)',t)[1]); return (g('Pages free')+g('Pages speculative')+g('Pages purgeable'))*int(re.search(r'page size of (\d+)',t)[1])/2**30
f=free()
while f<24: print(f'{f:.0f} GB free, waiting',flush=True); time.sleep(20); f=free()
print(f'{f:.0f} GB free'); t=time.time(); p=MarigoldIntrinsicsPipeline.from_pretrained(Path(o.models)/o.net,torch_dtype=torch.float32,local_files_only=True).to(o.dev); p.set_progress_bar_config(disable=True); load=time.time()-t
O=Path(o.out); O.mkdir(parents=True,exist_ok=True); fs=[Path(x) for x in o.files.split(',')] if o.files else sorted(Path(o.views).glob(f'*.{o.kind}.png')); fs=[x for x in fs if not o.only or x.name.split('.')[0] in o.only.split(',')]
secs=[]; peak=0; names=None
for x in fs:
    t=time.time(); r=p(Image.open(x).convert('RGB'),num_inference_steps=o.steps,ensemble_size=o.ens,processing_resolution=o.res,batch_size=1,generator=torch.Generator('cpu').manual_seed(0)); a=r.prediction
    if o.dev=='mps': torch.mps.synchronize(); peak=max(peak,torch.mps.driver_allocated_memory())
    secs.append(time.time()-t); names=p.target_properties['target_names']; bad=int((~np.isfinite(a)).sum()); np.save(O/f'{x.name.split(".")[0]}.npy',a.astype('f2'))
    print(x.name,a.shape,[f'{q.min():.2f}..{q.mean():.2f}..{q.max():.2f}' for q in a],f'{secs[-1]:.1f}s','BAD %d'%bad if bad else '',flush=True)
d=dict(net=o.net,kind=o.kind,names=names,props=p.target_properties,views=len(fs),ensemble=o.ens,steps=o.steps,res=o.res,load_s=round(load,1),seconds_per_view=round(float(np.median(secs)),2),first_view_s=round(secs[0],2),total_s=round(sum(secs),1),peak_mps_gb=round(peak/2**30,2),peak_rss_gb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/2**30,2),torch=torch.__version__); (O/'run.json').write_text(json.dumps(d,indent=1)); print(json.dumps({k:v for k,v in d.items() if k!='props'}))

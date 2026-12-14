"""Fetch the two Marigold IID v1.1 checkpoints, pinned, into a folder.   python get_weights.py DEST
Licence: CreativeML OpenRAIL++-M (model cards at huggingface.co/prs-eth/marigold-iid-lighting-v1-1 and
marigold-iid-appearance-v1-1). Opt-in: only run this if you accept those terms; Pipeline never fetches them by itself. Using the app? Then skip this
script: Settings, Models, "Marigold IID" shows the licence, keeps a record that you agreed, and fetches or finds the files.
This script keeps no such record, and the app will still ask.
Weights are never committed. DEST then goes in MARIGOLD_MODELS."""
import sys; from huggingface_hub import snapshot_download as s; import time
dest=sys.argv[1] if len(sys.argv)>1 else sys.exit(__doc__)
for n,r in (('appearance','e7280a0a0fc5a0df0b36050882b3d8b77da22fd9'),('lighting','08c3930bb641abf786ba44ce92547507ebefbc16')):
    t=time.time(); p=s(f'prs-eth/marigold-iid-{n}-v1-1',revision=r,local_dir=f'{dest}/{n}',ignore_patterns=['*.bin','*.fp16.*'],token=False); print(n,p,round(time.time()-t,1),'s',flush=True)

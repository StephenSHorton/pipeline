"""look_ok.py views answers : a look counts only if every view was drawn and answered, and no answer is blank or broken."""
import sys, glob, numpy as np
sys.path.insert(0, __file__.rsplit('/', 1)[0]); from lane import cameras, Path
want = len(cameras()); names = [c[0] for c in cameras()]; v = sum(Path(sys.argv[1], n+'.npz').exists() for n in names); f = sorted(glob.glob(sys.argv[2]+'/*.npy')); bad = []
for x in f:
    a = np.load(x)[0].astype(float)
    if not np.isfinite(a).all() or a.std() < .02 or not .02 < a.mean() < .98: bad.append(x.rsplit('/', 1)[1])
if v != want or len(f) != want or bad: sys.exit(f'light step failed: {v} views drawn and {len(f)} answered of {want}; blank or broken: {bad}')

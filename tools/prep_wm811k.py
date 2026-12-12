"""Convert the WM-811K file LSWMD.pkl (2.1 GB) into a small, analysis-ready file for the
FabSight data lake external zone.        Author: Susan Lin, CSCI-GA.2433-001

usage:  python3 prep_wm811k.py  <path to LSWMD.pkl>  <output folder>
output: wm811k_32.npz      labeled wafer maps resized to 32x32 (0 = no die, 1 = pass, 2 = fail)
        wm811k_summary.json counts of the full data set
The original file was saved with an old pandas version, so it is read with a small
unpickler that does not need pandas (works with any pandas / Python version).
"""
import sys, os, json, pickle, time
import numpy as np

SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
SIZE, NONE_KEEP, SEED = 32, 25000, 2433

class Stub:
    """Stands in for any pandas class: keeps constructor args and pickled state."""
    def __new__(cls, *a, **k):
        o = object.__new__(cls); o.args = a; o.state = None; return o
    def __init__(self, *a, **k): pass
    def __setstate__(self, s): self.state = s

class Loader(pickle.Unpickler):
    def find_class(self, module, name):
        if module.startswith('pandas'):
            return type(name, (Stub,), {})
        if module.startswith('numpy.core'):
            module = module.replace('numpy.core', 'numpy._core' if hasattr(np, '_core') else 'numpy.core')
        return super().find_class(module, name)

def index_values(ix, depth=0):
    """Find the array of labels inside an Index (or any nested pandas stub)."""
    if isinstance(ix, np.ndarray) and ix.ndim == 1: return ix
    if depth > 4: return None
    parts = []
    if isinstance(ix, dict): parts = [ix.get('data')] + list(ix.values())
    elif isinstance(ix, (tuple, list)): parts = list(ix)
    elif isinstance(ix, Stub): parts = list(ix.args) + [ix.state]
    for x in parts:
        if x is None or isinstance(x, type): continue
        v = index_values(x, depth + 1)
        if v is not None: return v
    return None

def frame_columns(df):
    st = df.state
    mgr = st['_data'] if isinstance(st, dict) and '_data' in st else st.get('_mgr')
    if mgr.state is None:                       # pandas >= 1.x layout: BlockManager(blocks, axes)
        blocks_, axes = mgr.args[0], mgr.args[1]
        names = [str(n) for n in index_values(axes[0])]
        cols = {}
        for b in blocks_:
            v, loc = b.args[0], b.args[1]
            if isinstance(v, Stub): v = index_values(v)      # extension array (e.g. strings)
            loc = getattr(loc, 'args', (loc,))[0] if not isinstance(loc, (slice, np.ndarray)) else loc
            idx = range(len(names))[loc] if isinstance(loc, slice) else np.atleast_1d(loc)
            for row, i in zip(np.atleast_2d(v), idx): cols[names[int(i)]] = row
        return cols
    axes, values, items, extra = mgr.state
    names = [str(n.decode() if isinstance(n, bytes) else n) for n in index_values(axes[0])]
    cols = {}
    blocks = extra['0.14.1']['blocks'] if isinstance(extra, dict) and '0.14.1' in extra else None
    if blocks is None:
        for v, it in zip(values, items):
            for row, n in zip(np.atleast_2d(v), index_values(it)): cols[str(n)] = row
        return cols
    for b in blocks:
        v = np.atleast_2d(b['values']); loc = b['mgr_locs']
        idx = range(len(names))[loc] if isinstance(loc, slice) else np.atleast_1d(loc)
        for row, i in zip(v, idx): cols[names[int(i)]] = row
    return cols

t = time.time()
print('reading', SRC, '(a few minutes) ...', flush=True)
try:
    import pandas as pd
    d = pd.read_pickle(SRC)
    cols = {c: d[c].to_numpy() for c in d.columns}
    print('read with pandas', pd.__version__)
except Exception as e:
    print('pandas could not read the old file (' + type(e).__name__ + '), using the compatibility reader')
    with open(SRC, 'rb') as f:
        obj = Loader(f, encoding='latin1').load()
    cols = frame_columns(obj)
print('columns:', list(cols), ' rows:', len(cols['waferMap']), ' %.0fs' % (time.time() - t), flush=True)

def first(x):
    a = np.asarray(x)
    if a.size == 0: return ''
    v = a.ravel()[0]
    return v.decode() if isinstance(v, bytes) else str(v)

maps = cols['waferMap']; n_all = len(maps)
label = np.array([first(x) for x in cols['failureType']])
split = np.array([first(x) for x in cols['trianTestLabel']])
lot = np.array([first(x) for x in cols['lotName']])
widx = np.array([int(float(first(x) or 0)) for x in cols['waferIndex']])
die = np.array([float(first(x) or 0) for x in cols['dieSize']])

labeled = np.where(label != '')[0]
rng = np.random.default_rng(SEED)
none_ix = labeled[label[labeled] == 'none']
keep = np.sort(np.concatenate([labeled[label[labeled] != 'none'],
                               rng.choice(none_ix, min(NONE_KEEP, len(none_ix)), replace=False)]))

def resize(m):
    m = np.asarray(m)
    r = (np.arange(SIZE) * m.shape[0] / SIZE).astype(int)
    c = (np.arange(SIZE) * m.shape[1] / SIZE).astype(int)
    return m[np.ix_(r, c)].astype(np.uint8)

X = np.stack([resize(maps[i]) for i in keep])
shape = np.array([np.asarray(maps[i]).shape for i in keep])
np.savez_compressed(os.path.join(OUT, 'wm811k_32.npz'), X=X, y=label[keep], split=split[keep],
                    lot=lot[keep], wafer=widx[keep], die=die[keep], shape=shape, src_row=keep)
lab_counts = {k: int(v) for k, v in zip(*np.unique(label[labeled], return_counts=True))}
summary = {'source': 'WM-811K (Wu, Jang & Chen 2015), file LSWMD.pkl', 'maps_total': int(n_all),
           'maps_labeled': int(len(labeled)), 'maps_unlabeled': int(n_all - len(labeled)),
           'lots_total': int(len(np.unique(lot))), 'labels_all': lab_counts,
           'kept': int(len(keep)), 'kept_none_sample': int(min(NONE_KEEP, len(none_ix))),
           'resized_to': SIZE, 'seed': SEED}
json.dump(summary, open(os.path.join(OUT, 'wm811k_summary.json'), 'w'), indent=1)
print(json.dumps(summary, indent=1))
print('saved', os.path.join(OUT, 'wm811k_32.npz'), '%.1f MB' % (os.path.getsize(os.path.join(OUT, 'wm811k_32.npz')) / 1e6),
      ' total %.0fs' % (time.time() - t))

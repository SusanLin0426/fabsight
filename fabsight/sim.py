"""Wafer-map generator for FabSight's own prober output (WM-811K encoding: 0 = no die, 1 = pass, 2 = fail).
Used by the initial build (scripts/build_lake.py) and by tools/simulate_new_data.py.   Author: Susan Lin"""
import numpy as np

G = 32
yy, xx = np.mgrid[0:G, 0:G]; cx = cy = (G - 1) / 2; R = G / 2 - 0.5
rr = np.hypot(xx - cx, yy - cy); ang = np.arctan2(yy - cy, xx - cx); ON = rr <= R
PATTERNS = ['Center', 'Donut', 'Edge-Loc', 'Edge-Ring', 'Loc', 'Near-full', 'Random', 'Scratch', 'none']
NON_NONE = PATTERNS[:-1]
W_FAIL = np.array([0.14, 0.1, 0.15, 0.15, 0.14, 0.04, 0.14, 0.14]); W_FAIL = W_FAIL / W_FAIL.sum()
PAL = np.array([[235, 235, 235], [46, 134, 193], [231, 76, 60]], dtype=np.uint8)   # no die / pass / fail


def make_map(pattern, rng):
    fail = rng.random((G, G)) < rng.uniform(0.02, 0.06)
    if pattern == 'Center': fail |= (rr < R * rng.uniform(0.25, 0.4)) & (rng.random((G, G)) < 0.8)
    elif pattern == 'Donut': fail |= (rr > R * 0.35) & (rr < R * 0.6) & (rng.random((G, G)) < 0.75)
    elif pattern == 'Edge-Ring': fail |= (rr > R * 0.85) & (rng.random((G, G)) < 0.8)
    elif pattern == 'Edge-Loc':
        a = rng.uniform(-np.pi, np.pi)
        fail |= (rr > R * 0.7) & (np.abs(np.angle(np.exp(1j * (ang - a)))) < 0.6) & (rng.random((G, G)) < 0.85)
    elif pattern == 'Loc':
        px, py = rng.uniform(G * 0.3, G * 0.7, 2)
        fail |= (np.hypot(xx - px, yy - py) < rng.uniform(3, 5)) & (rng.random((G, G)) < 0.85)
    elif pattern == 'Near-full': fail |= rng.random((G, G)) < 0.85
    elif pattern == 'Random': fail |= rng.random((G, G)) < 0.25
    elif pattern == 'Scratch':
        a = rng.uniform(0, np.pi); off = rng.uniform(-6, 6)
        d = np.abs((xx - cx) * np.sin(a) - (yy - cy) * np.cos(a) - off)
        fail |= (d < 0.8) & (rr < R * rng.uniform(0.6, 0.95))
    return np.where(ON, np.where(fail, 2, 1), 0).astype(np.uint8)


def pick_pattern(rng, failed, fault_pattern=None):
    """Pattern of one wafer: a tool fault leaves its own pattern; failing lots show more patterns."""
    if fault_pattern and rng.random() < 0.8: return fault_pattern
    return 'none' if rng.random() < (0.35 if failed else 0.88) else str(rng.choice(NON_NONE, p=W_FAIL))


def png_bytes(m, size=128):
    import io
    from PIL import Image
    b = io.BytesIO(); Image.fromarray(PAL[m]).resize((size, size), Image.NEAREST).save(b, 'PNG'); return b.getvalue()

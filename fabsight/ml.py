"""Machine-learning models of FabSight (data-driven module, Part IV).   Author: Susan Lin, CSCI-GA.2433-001

Model A  wafer-map pattern classifier   Random forest   trained on WM-811K real maps (+ maps confirmed by FabSight engineers)
Model B  repair-note topics             TF-IDF + K-means on FabSight repair notes (names removed)
Model C  unusual-lot detector           Isolation forest trained on SECOM (cold start), then on FabSight's own lots

Every function returns plain Python / numpy objects; the pipeline decides what is written to the ODS.
"""
import json, gzip, io, zlib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.metrics import accuracy_score, f1_score, silhouette_score
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

from .config import lake_path, RISK_FLAG_SHARE

PATTERNS = ['Center', 'Donut', 'Edge-Loc', 'Edge-Ring', 'Loc', 'Near-full', 'Random', 'Scratch', 'none']


def holdout(ids, share=0.2):
    """fixed, repeatable split of in-house rows into train / test (same row always lands on the same side)"""
    return np.array([zlib.crc32(str(int(i)).encode()) % 100 < share * 100 for i in ids])


# =====================================================================================================
# Model A - wafer-map patterns
# =====================================================================================================
def map_features(m):
    """features of one wafer map (any size, WM-811K codes): fail grid 32x32 + radial / edge summaries"""
    m = np.asarray(m)
    if m.shape != (32, 32):
        r = (np.arange(32) * m.shape[0] / 32).astype(int); c = (np.arange(32) * m.shape[1] / 32).astype(int)
        m = m[np.ix_(r, c)]
    on = m > 0; f = (m == 2).astype(np.float32)
    ys, xs = np.nonzero(on)
    if len(ys) == 0: return np.zeros(1024 + 64 + 1 + 5 + 3, np.float32)
    cy, cx = (ys.min() + ys.max()) / 2, (xs.min() + xs.max()) / 2
    ry, rx = max((ys.max() - ys.min()) / 2, 1), max((xs.max() - xs.min()) / 2, 1)
    yy, xx = np.mgrid[0:32, 0:32]
    rn = np.hypot((yy - cy) / ry, (xx - cx) / rx); ang = np.arctan2(yy - cy, xx - cx)
    def ratio(mask):
        mask = mask & on
        return f[mask].mean() if mask.any() else 0.0
    rings = [ratio((rn >= a) & (rn < b)) for a, b in [(0, .25), (.25, .5), (.5, .75), (.75, .9), (.9, 1.2)]]
    sect = [ratio((rn > .7) & (ang >= a) & (ang < a + np.pi / 4)) for a in np.linspace(-np.pi, np.pi, 9)[:-1]]
    coarse = f.reshape(8, 4, 8, 4).mean((1, 3)).ravel()
    return np.r_[f.ravel(), coarse, ratio(on), rings, max(sect), np.std(sect), min(sect)].astype(np.float32)


def load_wm811k():
    """external WM-811K maps from the lake (raw/external/wm811k)"""
    d = np.load(lake_path('gs://fabsight-lake-susan/raw/external/wm811k/wm811k_32.npz'))
    return d['X'], d['y'].astype(str), d['split'].astype(str)


OWN_WEIGHT = 10   # a map confirmed by a FabSight engineer counts 10x: it comes from our own prober (domain adaptation)


def train_map_model(ext_X, ext_y, own_X=None, own_y=None, seed=7):
    n_own = 0 if own_X is None else len(own_X)
    X = ext_X if n_own == 0 else np.vstack([ext_X, own_X])
    y = ext_y if n_own == 0 else np.r_[ext_y, own_y]
    w = np.r_[np.ones(len(ext_y)), np.full(n_own, OWN_WEIGHT)]
    clf = RandomForestClassifier(n_estimators=150, n_jobs=-1, random_state=seed, class_weight='balanced_subsample', min_samples_leaf=1)
    return clf.fit(X, y, sample_weight=w)


def eval_map_model(clf, X, y):
    if len(y) == 0: return {}
    p = clf.predict(X)
    labels = [c for c in PATTERNS if c in set(y)]
    per = f1_score(y, p, labels=labels, average=None, zero_division=0)
    return dict(n=int(len(y)), accuracy=round(float(accuracy_score(y, p)), 3),
                macro_f1=round(float(f1_score(y, p, labels=labels, average='macro', zero_division=0)), 3),
                per_class_f1={k: round(float(v), 3) for k, v in zip(labels, per)},
                support={k: int((np.asarray(y) == k).sum()) for k in labels})


def predict_maps(clf, X):
    proba = clf.predict_proba(X)
    return clf.classes_[proba.argmax(1)], proba.max(1)


# =====================================================================================================
# Model B - repair-note topics
# =====================================================================================================
def train_topic_model(texts, k_range=range(4, 13), seed=7):
    vec = TfidfVectorizer(stop_words='english', ngram_range=(1, 2))
    Xt = vec.fit_transform(texts)
    ks = [k for k in k_range if k < len(set(texts))]
    sil = {k: round(float(silhouette_score(Xt, KMeans(n_clusters=k, n_init=10, random_state=seed).fit_predict(Xt))), 3) for k in ks}
    k = max(sil, key=sil.get)
    km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(Xt)
    terms = np.array(vec.get_feature_names_out())
    names = []
    for c in range(k):
        top = [t for t in terms[np.argsort(-km.cluster_centers_[c])] if ' ' not in t][:2]
        names.append(' / '.join(top))
    return dict(vec=vec, km=km, names=names), dict(k=k, silhouette=sil[k], silhouette_by_k=sil, notes=len(texts))


def predict_topics(model, texts):
    return [model['names'][c] for c in model['km'].predict(model['vec'].transform(texts))]


# =====================================================================================================
# Model C - unusual lots (sensor values of the 590 tool sensors)
# =====================================================================================================
FEATS = [f'F{k:03d}' for k in range(1, 591)]


def load_secom_features():
    return pd.read_csv(lake_path('gs://fabsight-lake-susan/consumption/features/secom_lot_features.csv.gz'))


def train_lot_model(Xtrain, seed=7):
    """Isolation forest; threshold = score of the 10% most unusual training lots"""
    keep = (np.isnan(Xtrain).mean(0) <= 0.4) & (np.nanstd(Xtrain, 0) > 1e-8)
    imp = SimpleImputer(strategy='median').fit(Xtrain[:, keep])
    sc = StandardScaler().fit(imp.transform(Xtrain[:, keep]))
    Z = np.clip(sc.transform(imp.transform(Xtrain[:, keep])), -10, 10)
    iso = IsolationForest(n_estimators=300, random_state=seed, n_jobs=-1).fit(Z)
    s = -iso.score_samples(Z)
    return dict(keep=keep, imp=imp, sc=sc, iso=iso, thr=float(np.quantile(s, 1 - RISK_FLAG_SHARE)),
                smin=float(s.min()), smax=float(np.quantile(s, 0.999)))


def score_lots(model, X):
    """returns risk score 0-1, flag, and the 3 most unusual sensors of each lot"""
    Z = np.clip(model['sc'].transform(model['imp'].transform(X[:, model['keep']])), -10, 10)
    s = -model['iso'].score_samples(Z)
    risk = np.clip((s - model['smin']) / (model['smax'] - model['smin']), 0, 1)
    names = np.array(FEATS)[model['keep']]
    top = [';'.join(names[np.argsort(-np.abs(z))[:3]]) for z in Z]
    return risk, s >= model['thr'], top


def eval_lot_model(model, X, fail):
    """business check on lots with a known in-line result: do flagged lots fail more often?"""
    _, flag, _ = score_lots(model, X)
    fail = np.asarray(fail).astype(bool)
    fr_f = float(fail[flag].mean()) if flag.any() else 0.0
    fr_n = float(fail[~flag].mean()) if (~flag).any() else 0.0
    return dict(lots=int(len(fail)), flagged=int(flag.sum()), flag_rate=round(float(flag.mean()), 3),
                fail_rate_flagged=round(100 * fr_f, 1), fail_rate_normal=round(100 * fr_n, 1),
                fails=int(fail.sum()), fails_caught=int((fail & flag).sum()),
                recall=round(float((fail & flag).sum() / max(fail.sum(), 1)), 3),
                lift=round(fr_f / fr_n, 2) if fr_n > 0 else None)

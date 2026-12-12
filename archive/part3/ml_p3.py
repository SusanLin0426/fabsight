"""Project Part III - machine learning on the data-lake data, with results written back to the ODS.
Model A: wafer-map pattern classifier (images)       - supervised (Random Forest, KNN, MLP compared)
Model B: repair-note topic clustering (free text)    - unsupervised (TF-IDF + K-means)
Model C: abnormal-lot detection (590 sensor values)   - unsupervised (Isolation Forest)
Author: Susan Lin, CSCI-GA.2433-001"""
import os, io, json, gzip, hashlib, subprocess, pickle
import numpy as np, pandas as pd
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.neighbors import KNeighborsClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix, silhouette_score
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.cluster import KMeans
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LAKE = os.path.join(ROOT, 'lake'); FIG = os.path.join(ROOT, 'out', 'fig'); MOD = os.path.join(ROOT, 'out', 'models')
os.makedirs(FIG, exist_ok=True); os.makedirs(MOD, exist_ok=True)
CONN = os.environ.get('FABSIGHT_PG', '-d fabsight').split()   # psql connection options
def sql(q):
    p = subprocess.run(['psql', '-v', 'ON_ERROR_STOP=1', '-q'] + CONN, input=q, text=True, capture_output=True)
    if p.returncode: raise SystemExit(p.stderr)
def df(q):
    p = subprocess.run(['psql'] + CONN + ['-q', '-c', f'COPY ({q}) TO STDOUT WITH CSV HEADER'], text=True, capture_output=True)
    if p.returncode: raise SystemExit(p.stderr)
    return pd.read_csv(io.StringIO(p.stdout))
def lake_path(uri): return os.path.join(LAKE, uri.replace('gs://fabsight-lake/', ''))
def register(rel, data, domain, parent=None):
    """write a file to the consumption zone and add it to the catalog; returns ObjectID"""
    p = os.path.join(LAKE, rel); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(data)
    oid = int(df('SELECT coalesce(max(ObjectID), 0) + 1 AS n FROM ods.DataLakeObject').n[0])
    sql(f"""DELETE FROM ods.DataLakeObject WHERE ObjectURI = 'gs://fabsight-lake/{rel}';
INSERT INTO ods.DataLakeObject (ObjectID, ObjectURI, Zone, DataDomain, FileFormat, SourceSystem, SizeBytes, Checksum, IngestedAt, SchemaVersion,
 ContainsPII, RetentionClass, DerivedFromObjectID) VALUES ({oid}, 'gs://fabsight-lake/{rel}', 'CONSUMPTION', '{domain}', 'CSV', 'FABSIGHT_ML',
 {len(data)}, '{hashlib.sha1(data).hexdigest()}', now(), 'v1', false, 'WARM', {parent if parent else 'NULL'});""")
    return oid
INK2, MUTED, GRID = '#52514e', '#898781', '#e1e0d9'; S1, S2 = '#2a78d6', '#eb6834'
plt.rcParams.update({'font.size': 9, 'axes.edgecolor': '#c3c2b7', 'axes.titlesize': 10.5, 'axes.titleweight': 'bold', 'axes.titlelocation': 'left'})
def clean(ax, grid='x'):
    for s in ('top', 'right'): ax.spines[s].set_visible(False)
    ax.grid(axis=grid, color=GRID, lw=0.8); ax.set_axisbelow(True)
R = {}
sql("DELETE FROM ods.LotRiskScore; DELETE FROM ods.MLModel;")
# re-runnable: maps that had no pattern in the source data start unlabeled again
orig = pd.read_csv(os.path.join(ROOT, 'out', 'ods_csv', 'WaferMap.csv'))
ids = ','.join(map(str, orig.WaferMapID[orig.PatternCode.isna()]))
sql(f"UPDATE ods.WaferMap SET PatternCode = NULL, LabelSource = NULL, LabelConfidence = NULL WHERE WaferMapID IN ({ids});")

# =====================================================================================
# Model A - wafer-map pattern classifier
# =====================================================================================
wm = df("""SELECT m.WaferMapID, m.PatternCode, m.LabelSource, o.ObjectURI FROM ods.WaferMap m
           JOIN ods.DataLakeObject o ON o.ObjectID = m.RawObjectID ORDER BY m.WaferMapID""")
maps = np.stack([np.load(lake_path(u)) for u in wm.objecturi])
G = maps.shape[1]; yy, xx = np.mgrid[0:G, 0:G]; c = (G - 1) / 2; rr = np.hypot(xx - c, yy - c); ang = np.arctan2(yy - c, xx - c)
on = maps[0] > 0
def features(m):
    f = (m == 2).astype(float)
    ring = [f[on & (rr >= a) & (rr < b)].mean() for a, b in [(0, 4), (4, 8), (8, 12), (12, 14), (14, 16)]]
    sect = [f[on & (rr > 11) & (ang >= a) & (ang < a + np.pi / 4)].mean() for a in np.linspace(-np.pi, np.pi, 9)[:-1]]
    return np.r_[f[on], f[on].mean(), ring, max(sect), np.std(sect)]
Xa = np.stack([features(m) for m in maps])
lab = wm.patterncode.notna().values
Xl, yl = Xa[lab], wm.patterncode[lab].values
Xtr, Xte, ytr, yte = train_test_split(Xl, yl, test_size=0.25, stratify=yl, random_state=7)
models = {'Random forest': RandomForestClassifier(n_estimators=400, random_state=7, n_jobs=-1),
          'K-nearest neighbors': KNeighborsClassifier(n_neighbors=7),
          'Neural network (MLP)': MLPClassifier(hidden_layer_sizes=(128,), max_iter=600, random_state=7)}
resA = {}
for nm, m in models.items():
    m.fit(Xtr, ytr); p = m.predict(Xte)
    resA[nm] = dict(accuracy=round(accuracy_score(yte, p), 3), macro_f1=round(f1_score(yte, p, average='macro'), 3))
best = max(resA, key=lambda k: resA[k]['macro_f1']); clf = models[best]
pbest = clf.predict(Xte)
classes = sorted(set(yl))
per_class = dict(zip(classes, np.round(f1_score(yte, pbest, labels=classes, average=None), 3)))
cm = confusion_matrix(yte, pbest, labels=classes)
fig, ax = plt.subplots(figsize=(5.6, 4.6))
ax.imshow(cm, cmap='Blues')
ax.set_xticks(range(len(classes))); ax.set_xticklabels(classes, rotation=45, ha='right'); ax.set_yticks(range(len(classes))); ax.set_yticklabels(classes)
for i in range(len(classes)):
    for j in range(len(classes)):
        if cm[i, j]: ax.text(j, i, cm[i, j], ha='center', va='center', fontsize=8, color='white' if cm[i, j] > cm.max() / 2 else '#0b0b0b')
ax.set_xlabel('Predicted pattern'); ax.set_ylabel('True pattern'); ax.set_title(f'Model A – {best}, test set ({len(yte)} maps)')
fig.tight_layout(); fig.savefig(f'{FIG}/p3_confusion.png', dpi=200); plt.close(fig)
clf.fit(Xl, yl)                                                   # final model on all labeled maps
feat = pd.DataFrame(Xa[:, -8:], columns=['fail_ratio'] + [f'ring{i}' for i in range(5)] + ['edge_sector_max', 'edge_sector_std'])
feat.insert(0, 'WaferMapID', wm.wafermapid); feat['PatternCode'] = wm.patterncode
oidA = register('consumption/features/wafer_map_features_v1.csv.gz', gzip.compress(feat.to_csv(index=False).encode(), mtime=0), 'FEATURES')
sql(f"""INSERT INTO ods.MLModel VALUES (1, 'wafer_map_pattern', 'v1', 'MAP_PATTERN', '{best}', now(), {oidA},
 '{json.dumps(resA[best])}', (SELECT min(EmployeeID) FROM ods.Employee WHERE JobRole = 'QUALITY_ENG'));""")
# label the maps that had no pattern yet (write-back to the ODS)
unl = ~lab
proba = clf.predict_proba(Xa[unl]); pred = clf.classes_[proba.argmax(1)]; conf = proba.max(1)
upd = '\n'.join(f"UPDATE ods.WaferMap SET PatternCode = '{p}', LabelSource = 'MODEL', LabelConfidence = {c:.3f} WHERE WaferMapID = {i};"
                for i, p, c in zip(wm.wafermapid[unl], pred, conf))
sql(upd)
pickle.dump(clf, open(f'{MOD}/model_a_wafer_map_classifier.pkl', 'wb'))
R['A'] = dict(n_maps=int(len(wm)), n_labeled=int(lab.sum()), n_unlabeled=int(unl.sum()), n_test=int(len(yte)), compare=resA, best=best,
              per_class_f1={k: float(v) for k, v in per_class.items()}, newly_labeled=pd.Series(pred).value_counts().to_dict(),
              mean_conf=round(float(conf.mean()), 3))

# =====================================================================================
# Model B - repair-note topics (TF-IDF + K-means) on the masked notes (no personal data)
# =====================================================================================
logs = [json.loads(l) for l in open(f'{LAKE}/curated/maint_log_masked/maint_logs_2008.jsonl')]
texts = [d['symptom'] for d in logs]                       # what went wrong (the actions are routine steps)
vec = TfidfVectorizer(stop_words='english', ngram_range=(1, 2), min_df=1)
Xt = vec.fit_transform(texts)
sil = {k: round(silhouette_score(Xt, KMeans(n_clusters=k, n_init=10, random_state=7).fit_predict(Xt)), 3) for k in range(4, 11)}
k = max(sil, key=sil.get)
km = KMeans(n_clusters=k, n_init=10, random_state=7).fit(Xt)
terms = np.array(vec.get_feature_names_out())
me = df("SELECT MaintEventID, e.EquipmentCode, t.StepType, EventType, round(extract(epoch FROM EndTime - StartTime)/3600.0, 2) AS hours "
        "FROM ods.MaintenanceEvent JOIN ods.Equipment e USING (EquipmentID) JOIN ods.EquipmentType t USING (EquipTypeCode) ORDER BY MaintEventID")
me['cluster'] = km.labels_
topics = []
for ci in range(k):
    top = [t for t in terms[np.argsort(-km.cluster_centers_[ci])][:4]]
    sub = me[me.cluster == ci]
    topics.append(dict(cluster=ci, top_terms=top, events=int(len(sub)), hours=round(float(sub.hours.sum()), 1),
                       main_tools=', '.join(sub.steptype.value_counts().head(2).index),
                       unscheduled=int((sub.eventtype != 'PM').sum())))
topics.sort(key=lambda d: -d['hours'])
pickle.dump((vec, km), open(f'{MOD}/model_b_repair_note_topics.pkl', 'wb'))
fig, ax = plt.subplots(figsize=(6.4, 2.8))
lbl = [' / '.join(t['top_terms'][:2]) for t in topics][::-1]
ax.barh(lbl, [t['hours'] for t in topics][::-1], color=S1, height=0.6)
for i, t in enumerate(topics[::-1]): ax.text(t['hours'] + 3, i, f"{t['events']} events", va='center', fontsize=8, color=INK2)
ax.set_xlabel('Tool down hours'); ax.set_title('Model B – repair-note topics by down time'); clean(ax)
fig.tight_layout(); fig.savefig(f'{FIG}/p3_topics.png', dpi=200); plt.close(fig)
R['B'] = dict(n_notes=len(texts), silhouette=sil, k=k, topics=topics)

# =====================================================================================
# Model C - abnormal lots from the 590 sensor values (Isolation Forest), checked against real pass/fail
# =====================================================================================
fe = pd.read_csv(f'{LAKE}/consumption/features/lot_features_secom_v1.csv.gz').sort_values(['TestTime', 'LotID'])
Xs = fe[[c for c in fe.columns if c.startswith('F')]].values.astype(float); ys = fe.FAIL.values
cut = int(len(fe) * 0.7)
keep = (np.isnan(Xs[:cut]).mean(0) <= 0.4) & (np.nanstd(Xs[:cut], 0) > 1e-8)
imp = SimpleImputer(strategy='median').fit(Xs[:cut][:, keep]); sc = StandardScaler().fit(imp.transform(Xs[:cut][:, keep]))
Z = np.clip(sc.transform(imp.transform(Xs[:, keep])), -10, 10)
iso = IsolationForest(n_estimators=400, contamination=0.10, random_state=7).fit(Z[:cut])
score = -iso.score_samples(Z)                                      # higher = more unusual
thr = np.quantile(score[:cut], 0.90)
flag = score >= thr
te = slice(cut, None)
fr_flag = ys[te][flag[te]].mean() if flag[te].any() else 0; fr_norm = ys[te][~flag[te]].mean()
# per-lot top unusual sensors (largest |z|)
fid = np.array([c for c in fe.columns if c.startswith('F')])[keep]
sql(f"""INSERT INTO ods.MLModel VALUES (2, 'abnormal_lot', 'v1', 'LOT_FAIL_RISK', 'Isolation Forest (400 trees, 10% contamination)', now(),
 (SELECT ObjectID FROM ods.DataLakeObject WHERE ObjectURI LIKE '%lot_features_secom_v1%'), '{{"flag_rate_test": {flag[te].mean():.3f}}}',
 (SELECT min(EmployeeID) FROM ods.Employee WHERE JobRole = 'QUALITY_ENG'));""")
smin, smax = score.min(), score.max()
rows = []
for j in range(cut, len(fe)):
    top = ';'.join(fid[np.argsort(-np.abs(Z[j]))[:3]])
    rows.append(f"({int(fe.LotID.iloc[j])}, 2, '{fe.TestTime.iloc[j]}', {(score[j] - smin) / (smax - smin):.4f}, '{top}', '{'EXTRA_METRO' if flag[j] else 'NONE'}')")
sql('INSERT INTO ods.LotRiskScore (LotID, ModelID, ScoredAt, RiskScore, TopSensors, ActionTaken) VALUES ' + ',\n'.join(rows) + ';')
pickle.dump((keep, imp, sc, iso), open(f'{MOD}/model_c_abnormal_lot.pkl', 'wb'))
R['C'] = dict(train_lots=cut, test_lots=int(len(fe) - cut), sensors_used=int(keep.sum()), flagged_test=int(flag[te].sum()),
              fail_rate_flagged=round(float(fr_flag) * 100, 1), fail_rate_normal=round(float(fr_norm) * 100, 1),
              fails_test=int(ys[te].sum()), fails_caught=int(ys[te][flag[te]].sum()))
fig, ax = plt.subplots(figsize=(4.6, 2.6))
ax.bar(['Flagged as unusual', 'Normal'], [R['C']['fail_rate_flagged'], R['C']['fail_rate_normal']], color=[S2, S1], width=0.55)
for i, v in enumerate([R['C']['fail_rate_flagged'], R['C']['fail_rate_normal']]): ax.text(i, v + 0.2, f'{v}%', ha='center', fontsize=9, color=INK2)
ax.set_ylabel('% of lots that failed'); ax.set_title('Model C – real fail rate, test period'); clean(ax, 'y')
fig.tight_layout(); fig.savefig(f'{FIG}/p3_anomaly.png', dpi=200); plt.close(fig)

sql('REFRESH MATERIALIZED VIEW CONCURRENTLY ods.mv_lot_summary; REFRESH MATERIALIZED VIEW CONCURRENTLY ods.mv_weekly_quality; REFRESH MATERIALIZED VIEW CONCURRENTLY ods.mv_tool_step_fail;')
json.dump(R, open(os.path.join(ROOT, 'out', 'ml_p3_results.json'), 'w'), indent=1, default=str)
print(json.dumps(R, indent=1, default=str))

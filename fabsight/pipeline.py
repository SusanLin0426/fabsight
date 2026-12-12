"""FabSight data pipeline - the data-driven program module of Part IV.   Author: Susan Lin, CSCI-GA.2433-001

One pipeline run does, without a person:
  1 INGEST   new files in lake/landing/ (prober wafer maps, CMMS repair notes)
  2 QUALITY  checks every file; bad files go to lake/quarantine/ with the reason
  3 CURATE   raw copy + catalog row (DataLakeObject) + curated copy (map image / note without names) + ODS rows
  4 SCORE    the ACTIVE model of each purpose labels new maps, scores new lots, tags new notes (write-back to the ODS)
  5 REFRESH  materialized views used by the application
  6 RETRAIN  checks the re-training rules; trains a candidate; promotes it only if it is better and passes the checks
Everything is logged in PipelineRun / PipelineEvent and every file in DataLakeObject (lineage).

usage:  python -m fabsight.pipeline bootstrap        first models (v1) trained on external data
        python -m fabsight.pipeline run              one run (cron / Cloud Scheduler every hour)
        python -m fabsight.pipeline watch 60         run every 60 s (demo)
        python -m fabsight.pipeline status           models and last runs
"""
import os, sys, io, re, json, glob, gzip, shutil, pickle, hashlib, time, datetime as dt
import numpy as np
import pandas as pd
from sqlalchemy import select, func, text, update

from . import ml
from .config import (LAKE, LANDING, QUARANTINE, lake_path, lake_uri, RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_NOTES,
                     RETRAIN_MIN_NEW_LOTS, PROMOTE_MIN_GAIN)
from .orm import (session, engine, DataLakeObject, WaferMap, Wafer, Lot, LotTestResult, MaintenanceEvent, Equipment, Employee,
                  MLModel, LotRiskScore, PipelineRun, PipelineEvent, AuditLog)
from .sim import png_bytes

NAMES = {'MAP_PATTERN': 'wafer_map_pattern', 'NOTE_TOPIC': 'repair_note_topic', 'LOT_FAIL_RISK': 'abnormal_lot'}


# =====================================================================================================
# helpers: run log, lake files, catalog
# =====================================================================================================
class RunLog:
    def __init__(self, s, run):
        self.s, self.run = s, run

    def __call__(self, step, msg, level='INFO'):
        print(f'  [{level:5}] {step:8} {msg}', flush=True)
        self.s.add(PipelineEvent(PipelineRunID=self.run.PipelineRunID, Level=level, Step=step, Message=msg[:400]))
        self.s.flush()


def sha1(b): return hashlib.sha1(b).hexdigest()


def register(s, rel, data, zone, domain, fmt, source, pii=False, retention='WARM', parent=None):
    """write a file into the lake and add its catalog row; returns the DataLakeObject"""
    p = lake_path(lake_uri(rel)); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data)
    o = DataLakeObject(ObjectURI=lake_uri(rel), Zone=zone, DataDomain=domain, FileFormat=fmt, SourceSystem=source, SizeBytes=len(data),
                       Checksum=sha1(data), IngestedAt=dt.datetime.now(), ContainsPII=pii, RetentionClass=retention,
                       DerivedFromObjectID=parent.ObjectID if parent is not None else None)
    s.add(o); s.flush()
    return o


def quarantine(path, reason):
    os.makedirs(QUARANTINE, exist_ok=True)
    for p in [path, os.path.splitext(path)[0] + '.json'] if path.endswith('.npy') else [path]:
        if os.path.exists(p): shutil.move(p, os.path.join(QUARANTINE, os.path.basename(p)))
    with open(os.path.join(QUARANTINE, os.path.basename(path) + '.reason.txt'), 'w') as f: f.write(reason + '\n')


def active(s, purpose):
    return s.scalars(select(MLModel).where(MLModel.Purpose == purpose, MLModel.Status == 'ACTIVE')).first()


def load_model(m):
    with open(lake_path(m.artifact.ObjectURI), 'rb') as f: return pickle.load(f)


def metrics(m): return json.loads(m.MetricsJSON or '{}')


def mask_note(doc, tech_id):
    nm = doc.get('technician') or ''; tag = f'TECH-{tech_id:03d}'
    notes = doc.get('notes', '')
    if nm:
        notes = notes.replace(nm, tag).replace(nm.split()[0], tag)
    return dict(doc, technician=tag, notes=re.sub(r'ext\. \d+', 'ext. ****', notes))


# =====================================================================================================
# data access (structured + unstructured)
# =====================================================================================================
def lot_features(s, lot_ids=None):
    """one row per tested lot: in-line result + the 590 tool-sensor values (pivot of SensorReading)"""
    where = '' if lot_ids is None else 'WHERE r.LotID = ANY(:ids)'
    q = text(f"""SELECT r.LotID AS lotid, s.SecomFeature AS k, sr.Value AS v FROM ods.SensorReading sr
                 JOIN ods.ProcessRun r ON r.RunID = sr.RunID JOIN ods.Sensor s ON s.SensorID = sr.SensorID {where}""")
    rows = pd.DataFrame(s.execute(q, {'ids': list(lot_ids or [])}).all(), columns=['lotid', 'k', 'v'])
    t = pd.DataFrame(s.execute(text("""SELECT t.LotID, t.TestTime, (t.PassFail = 'FAIL')::int, p.ProductCode
                 FROM ods.LotTestResult t JOIN ods.Lot l ON l.LotID = t.LotID JOIN ods.Route r ON r.RouteID = l.RouteID
                 JOIN ods.Product p ON p.ProductID = r.ProductID WHERE t.TestType = 'INLINE'""")).all(),
                     columns=['lotid', 'testtime', 'fail', 'product'])
    if rows.empty: return t.iloc[0:0], np.zeros((0, 590))
    wide = rows.pivot_table(index='lotid', columns='k', values='v', aggfunc='last').reindex(columns=range(1, 591))
    t = t.merge(wide.reset_index()[['lotid']], on='lotid').sort_values(['testtime', 'lotid']).reset_index(drop=True)
    return t, wide.loc[t.lotid].to_numpy(dtype=float)


def map_arrays(maps):
    return np.stack([ml.map_features(np.load(lake_path(m.raw.ObjectURI))) for m in maps]) if maps else np.zeros((0, 1097), np.float32)


def wm811k_features(s, log):
    """features of the external WM-811K maps, cached in the consumption zone (computed once)"""
    rel = 'consumption/features/wm811k_map_features_v1.npz'
    o = s.scalars(select(DataLakeObject).where(DataLakeObject.ObjectURI == lake_uri(rel))).first()
    if o is not None and os.path.exists(lake_path(o.ObjectURI)):
        d = np.load(lake_path(o.ObjectURI)); return d['X'], d['y'], d['split'], o
    X, y, split = ml.load_wm811k()
    log('FEATURES', f'computing features of {len(y):,} WM-811K maps (one time)')
    F = np.stack([ml.map_features(m) for m in X])
    buf = io.BytesIO(); np.savez_compressed(buf, X=F, y=y, split=split)
    src = s.scalars(select(DataLakeObject).where(DataLakeObject.ObjectURI.like('%raw/external/wm811k/wm811k_32.npz'))).first()
    o = register(s, rel, buf.getvalue(), 'CONSUMPTION', 'FEATURES', 'NPZ', 'FABSIGHT_ML', parent=src)
    return F, y, split, o


def note_texts(s):
    """event id -> symptom text, read from the curated (name-free) repair notes in the lake"""
    out = {}
    for o in s.scalars(select(DataLakeObject).where(DataLakeObject.Zone == 'CURATED', DataLakeObject.DataDomain == 'MAINT_LOG')):
        with open(lake_path(o.ObjectURI)) as f:
            for line in f:
                if line.strip():
                    d = json.loads(line); out[int(d['event_id'])] = d['symptom']
    return out


# =====================================================================================================
# 1-3  ingest, quality checks, curate
# =====================================================================================================
def ingest(s, log, run):
    os.makedirs(os.path.join(LANDING, 'prober'), exist_ok=True); os.makedirs(os.path.join(LANDING, 'cmms'), exist_ok=True)
    maps = sorted(glob.glob(os.path.join(LANDING, 'prober', '*.npy')))
    notes = sorted(glob.glob(os.path.join(LANDING, 'cmms', '*.json')))
    run.FilesFound = len(maps) + len(notes)
    log('INGEST', f'{len(maps)} wafer-map files and {len(notes)} repair notes in landing/')
    known = set()
    if run.FilesFound:
        known = set(s.scalars(select(DataLakeObject.Checksum).where(DataLakeObject.DataDomain.in_(['WAFER_MAP', 'MAINT_LOG']))))
    new_lots = set()
    for p in maps:
        b = open(p, 'rb').read(); side = os.path.splitext(p)[0] + '.json'
        problems = []
        try:
            m = np.load(io.BytesIO(b))
            meta = json.load(open(side)) if os.path.exists(side) else None
            if meta is None: problems.append('missing metadata file (.json)')
            if m.ndim != 2 or min(m.shape) < 8: problems.append(f'bad shape {m.shape}')
            elif not set(np.unique(m)).issubset({0, 1, 2}): problems.append(f'unknown die codes {sorted(int(x) for x in set(np.unique(m)) - {0, 1, 2})}')
            elif (m > 0).sum() == 0: problems.append('no tested dies')
        except Exception as e:
            problems.append(f'unreadable file ({type(e).__name__})'); meta = None
        if sha1(b) in known: problems.append('duplicate of a file already in the lake')
        wafer = None
        if meta and not problems:
            wafer = s.scalars(select(Wafer).where(Wafer.ScribeID == meta.get('scribe_id'))).first()
            if wafer is None: problems.append(f"unknown wafer {meta.get('scribe_id')}")
        if problems:
            quarantine(p, '; '.join(problems)); run.FilesRejected += 1
            log('QUALITY', f'{os.path.basename(p)} rejected: {"; ".join(problems)}', 'WARN'); continue
        t = dt.datetime.fromisoformat(meta['test_time']); day = t.date().isoformat()
        raw = register(s, f'raw/wafer_map/sort_date={day}/{meta["scribe_id"]}.npy', b, 'RAW', 'WAFER_MAP', 'NPY', 'PROBER')
        img = register(s, f'curated/wafer_map_png/sort_date={day}/{meta["scribe_id"]}.png', png_bytes(m), 'CURATED', 'WAFER_MAP', 'PNG',
                       'PROBER', parent=raw)
        s.add(WaferMap(WaferID=wafer.WaferID, TestTime=t, DieRows=m.shape[0], DieCols=m.shape[1], GoodDie=int((m == 1).sum()),
                       TotalDie=int((m > 0).sum()), RawObjectID=raw.ObjectID, ImageObjectID=img.ObjectID))
        os.remove(p); os.remove(side); known.add(raw.Checksum); run.FilesLoaded += 1; new_lots.add(wafer.LotID)
    s.flush()
    # wafer-sort result per lot (yield from its maps) for lots that got new maps
    for lid in new_lots:
        if s.scalars(select(LotTestResult).where(LotTestResult.LotID == lid, LotTestResult.TestType == 'WAFER_SORT')).first(): continue
        g, n, t = s.execute(select(func.sum(WaferMap.GoodDie), func.sum(WaferMap.TotalDie), func.max(WaferMap.TestTime))
                            .join(Wafer).where(Wafer.LotID == lid)).one()
        yp = round(100 * g / n, 2)
        s.add(LotTestResult(LotID=lid, TestTime=t, TestType='WAFER_SORT', PassFail='PASS' if yp >= 80 else 'FAIL', YieldPct=yp))
    # repair notes
    masked = []; first_raw = None
    tools = {e.EquipmentCode: e.EquipmentID for e in s.scalars(select(Equipment))}
    staff = {e.EmployeeID for e in s.scalars(select(Employee))}
    for p in notes:
        b = open(p, 'rb').read(); problems = []
        try:
            d = json.loads(b)
            for k in ('tool', 'technician_id', 'type', 'opened', 'symptom', 'notes'):
                if not d.get(k): problems.append(f'missing field {k}')
            if d.get('tool') and d['tool'] not in tools: problems.append(f"unknown tool {d['tool']}")
            if d.get('technician_id') and int(d['technician_id']) not in staff: problems.append('unknown technician')
            if d.get('type') and d['type'] not in ('PM', 'UNSCHEDULED', 'CALIBRATION'): problems.append(f"bad event type {d['type']}")
        except Exception as e:
            problems.append(f'not valid JSON ({type(e).__name__})')
        if sha1(b) in known: problems.append('duplicate of a file already in the lake')
        if problems:
            quarantine(p, '; '.join(problems)); run.FilesRejected += 1
            log('QUALITY', f'{os.path.basename(p)} rejected: {"; ".join(problems)}', 'WARN'); continue
        opened = dt.datetime.fromisoformat(d['opened'])
        me = MaintenanceEvent(EquipmentID=tools[d['tool']], ChamberCode=d.get('chamber'), EventType=d['type'], StartTime=opened,
                              EndTime=dt.datetime.fromisoformat(d['closed']) if d.get('closed') else None,
                              TechnicianID=int(d['technician_id']), Summary=f"{d['type']}: {d['symptom']}"[:200])
        s.add(me); s.flush()
        raw = register(s, f'raw/maint_log/{opened:%Y/%m}/ME{me.MaintEventID:05d}.json', b, 'RAW', 'MAINT_LOG', 'JSON', 'CMMS', pii=True)
        me.LogObjectID = raw.ObjectID; first_raw = first_raw or raw
        masked.append(json.dumps(mask_note(dict(d, event_id=me.MaintEventID), int(d['technician_id']))))
        os.remove(p); known.add(raw.Checksum); run.FilesLoaded += 1
    if masked:
        register(s, f'curated/maint_log_masked/maint_logs_run{run.PipelineRunID:04d}.jsonl', ('\n'.join(masked) + '\n').encode(),
                 'CURATED', 'MAINT_LOG', 'JSON', 'CMMS', pii=False, parent=first_raw)
    log('CURATE', f'{run.FilesLoaded} files loaded (raw + curated copies cataloged), {run.FilesRejected} rejected')
    s.commit()


# =====================================================================================================
# 4  score with the ACTIVE models (write-back to the ODS)
# =====================================================================================================
def score_maps(s, log, model, relabel=False):
    q = select(WaferMap).where(WaferMap.PatternCode.is_(None))
    if relabel:   # after a new version is promoted: relabel what the old model labeled and nobody has reviewed
        q = select(WaferMap).where((WaferMap.PatternCode.is_(None)) | ((WaferMap.LabelSource == 'MODEL') & WaferMap.ReviewedBy.is_(None)))
    maps = s.scalars(q.order_by(WaferMap.WaferMapID)).all()
    if not maps: return 0
    clf = load_model(model)
    pred, conf = ml.predict_maps(clf, map_arrays(maps))
    for m, p, c in zip(maps, pred, conf):
        m.PatternCode, m.LabelSource, m.LabelConfidence, m.LabelModelID = str(p), 'MODEL', round(float(c), 3), model.ModelID
    s.commit()
    log('SCORE', f'model A {model.ModelVersion}: labeled {len(maps)} wafer maps (mean confidence {conf.mean():.2f}, '
                 f'{(conf < 0.6).sum()} below 0.6 go to engineer review first)')
    return len(maps)


def score_lots(s, log, model, rescore=False):
    done = select(LotRiskScore.LotID).where(LotRiskScore.ModelID == model.ModelID)
    reviewed = select(LotRiskScore.LotID).where(LotRiskScore.ReviewDecision.is_not(None))
    q = select(LotTestResult.LotID).where(LotTestResult.TestType == 'INLINE', LotTestResult.LotID.not_in(done))
    if rescore: q = q.where(LotTestResult.LotID.not_in(reviewed))
    ids = list(s.scalars(q))
    if not ids: return 0
    t, X = lot_features(s, ids)
    if len(t) == 0: return 0
    mdl = load_model(model)
    risk, flag, top = ml.score_lots(mdl, X)
    now = dt.datetime.now()
    s.add_all([LotRiskScore(LotID=int(l), ModelID=model.ModelID, ScoredAt=now, RiskScore=round(float(r), 4), TopSensors=tp,
                            ActionTaken='EXTRA_METRO' if f else 'NONE') for l, r, f, tp in zip(t.lotid, risk, flag, top)])
    s.commit()
    log('SCORE', f'model C {model.ModelVersion}: scored {len(t)} lots, {int(flag.sum())} flagged for engineer review (EXTRA_METRO)')
    return len(t)


def tag_notes(s, log, model, retag=False):
    q = select(MaintenanceEvent)
    if not retag: q = q.where(MaintenanceEvent.SymptomTopic.is_(None))
    evs = s.scalars(q).all()
    texts = note_texts(s)
    evs = [e for e in evs if e.MaintEventID in texts]
    if not evs: return 0
    mdl = load_model(model)
    for e, tp in zip(evs, ml.predict_topics(mdl, [texts[e.MaintEventID] for e in evs])):
        e.SymptomTopic, e.TopicModelID = tp, model.ModelID
    s.commit()
    log('SCORE', f'model B {model.ModelVersion}: tagged {len(evs)} repair notes with a topic')
    return len(evs)


def refresh(s, log):
    for v in ['mv_lot_summary', 'mv_weekly_quality', 'mv_tool_step_fail', 'mv_lot_review']:
        s.execute(text(f'REFRESH MATERIALIZED VIEW CONCURRENTLY ods.{v}'))
    s.commit()
    log('REFRESH', 'materialized views refreshed (lot summary, weekly quality, tool fail rate, lot review)')


# =====================================================================================================
# 6  training, evaluation, promotion (champion / challenger)
# =====================================================================================================
def save_model(s, purpose, obj, train_data, algorithm, reason, mets, parent):
    n = (s.scalar(select(func.count()).where(MLModel.Purpose == purpose)) or 0) + 1
    ver = f'v{n}'; name = NAMES[purpose]
    art = register(s, f'consumption/models/{name}_{ver}.pkl', pickle.dumps(obj), 'CONSUMPTION', 'MODEL', 'PKL', 'FABSIGHT_ML', parent=train_data)
    m = MLModel(ModelID=(s.scalar(select(func.max(MLModel.ModelID))) or 0) + 1, ModelName=name, ModelVersion=ver, Purpose=purpose,
                Algorithm=algorithm, TrainedAt=dt.datetime.now(), TrainingDataObjectID=train_data.ObjectID, MetricsJSON=json.dumps(mets),
                Status='CANDIDATE', ParentModelID=parent.ModelID if parent else None, ArtifactObjectID=art.ObjectID, TrainReason=reason[:120])
    s.add(m); s.flush()
    return m


def manifest(s, name, content, parent):
    rel = f"consumption/training_sets/{name}_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    return register(s, rel, json.dumps(content, indent=1, default=str).encode(), 'CONSUMPTION', 'FEATURES', 'JSON', 'FABSIGHT_ML', parent=parent)


def promote(s, log, cand, old, who=None, auto=True):
    if old is not None:
        old.Status = 'RETIRED'; s.flush()
    for c in s.scalars(select(MLModel).where(MLModel.Purpose == cand.Purpose, MLModel.Status == 'CANDIDATE', MLModel.ModelID != cand.ModelID)):
        c.Status = 'RETIRED'                                  # older candidates are superseded
    cand.Status, cand.PromotedAt = 'ACTIVE', dt.datetime.now()
    if who: cand.ApprovedBy = who
    s.add(AuditLog(EmployeeID=who, Action='MODEL_PROMOTED', EntityType='MLModel', EntityID=cand.ModelID,
                   Detail=f"{cand.ModelName} {cand.ModelVersion} {'auto-promoted by rule' if auto else 'promoted by engineer'}"
                          + (f', replaces {old.ModelVersion}' if old else '')))
    s.commit()
    log('RETRAIN', f'{cand.ModelName} {cand.ModelVersion} is now ACTIVE' + (f' (replaces {old.ModelVersion})' if old else ''))


def train_A(s, log, reason, old):
    F, y, split, wm_obj = wm811k_features(s, log)
    own = s.scalars(select(WaferMap).where(WaferMap.LabelSource == 'MANUAL').order_by(WaferMap.WaferMapID)).all()
    test_mask = ml.holdout([m.WaferMapID for m in own])
    Xo = map_arrays(own); yo = np.array([m.PatternCode for m in own])
    tr = split != 'Test'
    clf = ml.train_map_model(F[tr], y[tr], Xo[~test_mask], yo[~test_mask])
    ev_own = ml.eval_map_model(clf, Xo[test_mask], yo[test_mask])
    ev_ext = ml.eval_map_model(clf, F[~tr], y[~tr])
    mets = dict(eval_inhouse=ev_own, eval_wm811k_test=ev_ext, train_wm811k=int(tr.sum()), own_labels=int(len(own)),
                own_train=int((~test_mask).sum()), metric='eval_inhouse.macro_f1', score=ev_own.get('macro_f1', ev_ext['macro_f1']))
    if old is not None:   # champion re-evaluated on the same test maps
        mets['active_score_same_test'] = ml.eval_map_model(load_model(old), Xo[test_mask], yo[test_mask]).get('macro_f1')
    data = manifest(s, 'wafer_map_pattern', dict(external='WM-811K Training split', external_maps=int(tr.sum()),
                    inhouse_confirmed_maps=[m.WaferMapID for m in np.array(own)[~test_mask]],
                    inhouse_test_maps=[m.WaferMapID for m in np.array(own)[test_mask]]), wm_obj)
    algo = 'Random forest, 150 trees, WM-811K' + (' + FabSight labels (x10)' if (~test_mask).any() else '')
    return save_model(s, 'MAP_PATTERN', clf, data, algo, reason, mets, old), mets


def train_B(s, log, reason, old):
    texts = note_texts(s)
    mdl, mets = ml.train_topic_model(list(texts.values()))
    mets.update(metric='silhouette', score=mets['silhouette'])
    src = s.scalars(select(DataLakeObject).where(DataLakeObject.Zone == 'CURATED', DataLakeObject.DataDomain == 'MAINT_LOG')
                    .order_by(DataLakeObject.ObjectID)).first()
    data = manifest(s, 'repair_note_topic', dict(notes=len(texts), source='curated/maint_log_masked/*.jsonl (names removed)'), src)
    return save_model(s, 'NOTE_TOPIC', mdl, data, f"TF-IDF + K-means (k={mets['k']})", reason, mets, old), mets


def train_C(s, log, reason, old, external=False):
    t, X = lot_features(s)
    cut = int(len(t) * 0.7)                                   # time split: train on older lots, test on the newest 30%
    test_t, test_X = t.iloc[cut:], X[cut:]
    if external:
        sec = ml.load_secom_features()
        mdl = ml.train_lot_model(sec[ml.FEATS].to_numpy(float))
        src = s.scalars(select(DataLakeObject).where(DataLakeObject.ObjectURI.like('%secom_lot_features.csv.gz'))).first()
        data = manifest(s, 'abnormal_lot', dict(external='UCI SECOM', lots=len(sec)), src)
        algo, own = 'Isolation forest, 300 trees, SECOM (external)', 0
    else:
        mdl = ml.train_lot_model(X[:cut])
        snap = pd.DataFrame(X[:cut], columns=ml.FEATS); snap.insert(0, 'LotID', t.lotid[:cut].values)
        data = register(s, f"consumption/features/fab_lot_features_{dt.datetime.now():%Y%m%d_%H%M%S}.csv.gz",
                        gzip.compress(snap.to_csv(index=False).encode(), mtime=0), 'CONSUMPTION', 'FEATURES', 'CSV', 'FABSIGHT_ML')
        algo, own = 'Isolation forest, 300 trees, FabSight lots', cut
    ev = ml.eval_lot_model(mdl, test_X, test_t.fail.values)
    # bias check: flag rate per product must stay close to the overall flag rate
    _, flag, _ = ml.score_lots(mdl, test_X)
    by_prod = {p: round(float(flag[(test_t['product'] == p).values].mean()), 3) for p in sorted(test_t['product'].unique())}
    mets = dict(eval_inhouse=ev, flag_rate_by_product=by_prod, own_lots=int(own), lots_total=int(len(t)), test_from=str(test_t.testtime.min()),
                metric='eval_inhouse.recall', score=ev['recall'])
    if old is not None:
        mets['active_score_same_test'] = ml.eval_lot_model(load_model(old), test_X, test_t.fail.values)['recall']
    return save_model(s, 'LOT_FAIL_RISK', mdl, data, algo, reason, mets, old), mets


def checks_pass(purpose, mets, log):
    """automatic safety checks before a model may be promoted without a person"""
    if purpose == 'MAP_PATTERN':
        ev = mets['eval_inhouse']   # every pattern with at least 5 test maps must reach F1 0.3 (no pattern is ignored)
        weak = {k: v for k, v in ev.get('per_class_f1', {}).items() if v < 0.3 and ev['support'].get(k, 0) >= 5}
        if weak: log('RETRAIN', f'check failed - patterns with F1 < 0.3: {weak}', 'WARN'); return False
    if purpose == 'LOT_FAIL_RISK':
        ev = mets['eval_inhouse']
        if ev['flag_rate'] > 0.25: log('RETRAIN', f"check failed - flags {ev['flag_rate']:.0%} of lots (limit 25%)", 'WARN'); return False
        rates = mets['flag_rate_by_product'].values()
        if max(rates) > 2 * max(ev['flag_rate'], 0.02):
            log('RETRAIN', f"check failed - flag rate differs too much by product {mets['flag_rate_by_product']}", 'WARN'); return False
    return True


def retrain_if_needed(s, log, run, force=None):
    trained = []
    A, B, C = active(s, 'MAP_PATTERN'), active(s, 'NOTE_TOPIC'), active(s, 'LOT_FAIL_RISK')
    n_labels = s.scalar(select(func.count()).where(WaferMap.LabelSource == 'MANUAL'))
    n_notes = len(note_texts(s))
    n_lots = s.scalar(select(func.count()).where(LotTestResult.TestType == 'INLINE'))
    rules = [('MAP_PATTERN', A, n_labels - metrics(A).get('own_labels', 0) if A else 1e9, RETRAIN_MIN_NEW_LABELS, 'engineer-confirmed wafer maps', train_A),
             ('NOTE_TOPIC', B, n_notes - metrics(B).get('notes', 0) if B else 1e9, RETRAIN_MIN_NEW_NOTES, 'repair notes', train_B),
             ('LOT_FAIL_RISK', C, n_lots - metrics(C).get('lots_total', 0) if C and metrics(C).get('own_lots') else
              (n_lots if C else 1e9), RETRAIN_MIN_NEW_LOTS, 'tested lots', train_C)]
    for purpose, old, new, limit, what, fn in rules:
        if force and purpose not in force: continue
        if new < limit and not force:
            log('RETRAIN', f'{NAMES[purpose]}: {int(new)} new {what} since {old.ModelVersion if old else "-"} (rule: {limit}) - no retraining'); continue
        reason = f'{int(new)} new {what} (rule: >= {limit})' if not force else 'requested by engineer'
        log('RETRAIN', f'{NAMES[purpose]}: {reason} - training a candidate')
        t0 = time.time()
        cand, mets = fn(s, log, reason, old)
        run.ModelsTrained += 1; trained.append(cand)
        cur = mets.get('active_score_same_test')
        log('RETRAIN', f"{cand.ModelName} {cand.ModelVersion}: {mets['metric']} = {mets['score']}"
                       + (f' vs active {old.ModelVersion} = {cur}' if cur is not None else '') + f' ({time.time() - t0:.0f} s)')
        better = old is None or cur is None or (mets['score'] >= cur + (PROMOTE_MIN_GAIN if purpose != 'NOTE_TOPIC' else -0.05))
        if better and checks_pass(purpose, mets, log):
            promote(s, log, cand, old)
            if purpose == 'MAP_PATTERN': run.MapsLabeled += score_maps(s, log, cand, relabel=True)
            if purpose == 'LOT_FAIL_RISK': run.LotsScored += score_lots(s, log, cand, rescore=True)
            if purpose == 'NOTE_TOPIC': run.NotesTagged += tag_notes(s, log, cand, retag=True)
        else:
            if not better:
                cand.Status = 'REJECTED'
                log('RETRAIN', f'{cand.ModelVersion} is not better than {old.ModelVersion} - kept {old.ModelVersion}', 'WARN')
            else:
                log('RETRAIN', f'{cand.ModelVersion} stays CANDIDATE - an engineer must approve it in the app', 'WARN')
            s.commit()
    return trained


# =====================================================================================================
# orchestration
# =====================================================================================================
def run(triggered_by='SCHEDULE', retrain=True, force=None):
    s = session()
    pr = PipelineRun(TriggeredBy=triggered_by, StartedAt=dt.datetime.now()); s.add(pr); s.commit()
    log = RunLog(s, pr)
    print(f'pipeline run {pr.PipelineRunID} ({triggered_by})')
    try:
        ingest(s, log, pr)
        A, B, C = active(s, 'MAP_PATTERN'), active(s, 'NOTE_TOPIC'), active(s, 'LOT_FAIL_RISK')
        if A: pr.MapsLabeled += score_maps(s, log, A)
        if C: pr.LotsScored += score_lots(s, log, C)
        if B: pr.NotesTagged += tag_notes(s, log, B)
        if retrain: retrain_if_needed(s, log, pr, force)
        refresh(s, log)
        pr.Status = 'OK'
    except Exception as e:
        s.rollback(); pr.Status = 'FAILED'
        log('ERROR', f'{type(e).__name__}: {e}', 'ERROR')
        raise
    finally:
        pr.FinishedAt = dt.datetime.now(); s.commit()
        print(f'run {pr.PipelineRunID} {pr.Status}: files {pr.FilesLoaded}/{pr.FilesFound} loaded, {pr.FilesRejected} rejected, '
              f'{pr.MapsLabeled} maps labeled, {pr.LotsScored} lots scored, {pr.NotesTagged} notes tagged, {pr.ModelsTrained} models trained')
        s.close()
    return pr.PipelineRunID


def bootstrap():
    """first versions (v1) of the three models, trained on external data (cold start); then label/score the history"""
    s = session()
    pr = PipelineRun(TriggeredBy='BOOTSTRAP', StartedAt=dt.datetime.now()); s.add(pr); s.commit()
    log = RunLog(s, pr)
    print(f'pipeline run {pr.PipelineRunID} (BOOTSTRAP)')
    qe = s.scalar(select(func.min(Employee.EmployeeID)).where(Employee.JobRole == 'QUALITY_ENG'))
    for purpose, fn, kw in [('MAP_PATTERN', train_A, {}), ('NOTE_TOPIC', train_B, {}), ('LOT_FAIL_RISK', train_C, {'external': True})]:
        if active(s, purpose): continue
        reason = 'first version (cold start)'
        if purpose == 'MAP_PATTERN':      # v1 = external maps only: keep the in-house labels out of training
            cand, mets = _train_A_external_only(s, log, reason)
        else:
            cand, mets = fn(s, log, reason, None, **kw)
        log('RETRAIN', f"{cand.ModelName} {cand.ModelVersion}: {mets['metric']} = {mets['score']}")
        pr.ModelsTrained += 1
        promote(s, log, cand, None, who=qe, auto=False)
    pr.FinishedAt = dt.datetime.now(); pr.Status = 'OK'; s.commit(); s.close()
    return run('BOOTSTRAP', retrain=False)


def _train_A_external_only(s, log, reason):
    F, y, split, wm_obj = wm811k_features(s, log)
    own = s.scalars(select(WaferMap).where(WaferMap.LabelSource == 'MANUAL').order_by(WaferMap.WaferMapID)).all()
    test_mask = ml.holdout([m.WaferMapID for m in own])
    Xo = map_arrays([m for m, t in zip(own, test_mask) if t]); yo = np.array([m.PatternCode for m, t in zip(own, test_mask) if t])
    tr = split != 'Test'
    clf = ml.train_map_model(F[tr], y[tr])
    ev_own, ev_ext = ml.eval_map_model(clf, Xo, yo), ml.eval_map_model(clf, F[~tr], y[~tr])
    mets = dict(eval_inhouse=ev_own, eval_wm811k_test=ev_ext, train_wm811k=int(tr.sum()), own_labels=0, own_train=0,
                metric='eval_inhouse.macro_f1', score=ev_own.get('macro_f1', ev_ext['macro_f1']))
    data = manifest(s, 'wafer_map_pattern', dict(external='WM-811K Training split', external_maps=int(tr.sum())), wm_obj)
    return save_model(s, 'MAP_PATTERN', clf, data, 'Random forest, 150 trees, WM-811K', reason, mets, None), mets


def approve_candidate(model_id, who):
    """engineer approves a CANDIDATE in the app: it becomes ACTIVE and re-scores the data it is responsible for"""
    s = session()
    pr = PipelineRun(TriggeredBy='APP_USER', StartedAt=dt.datetime.now()); s.add(pr); s.commit()
    log = RunLog(s, pr)
    cand = s.get(MLModel, model_id); old = active(s, cand.Purpose)
    log('RETRAIN', f'{cand.ModelName} {cand.ModelVersion} approved by employee {who}')
    promote(s, log, cand, old, who=who, auto=False)
    if cand.Purpose == 'MAP_PATTERN': pr.MapsLabeled += score_maps(s, log, cand, relabel=True)
    if cand.Purpose == 'LOT_FAIL_RISK': pr.LotsScored += score_lots(s, log, cand, rescore=True)
    if cand.Purpose == 'NOTE_TOPIC': pr.NotesTagged += tag_notes(s, log, cand, retag=True)
    refresh(s, log)
    pr.Status, pr.FinishedAt = 'OK', dt.datetime.now(); s.commit(); s.close()


def status():
    s = session()
    print('MODELS')
    for m in s.scalars(select(MLModel).order_by(MLModel.Purpose, MLModel.ModelID)):
        mt = metrics(m)
        print(f'  {m.ModelName:18} {m.ModelVersion:4} {m.Status:9} {mt.get("metric", ""):22} {mt.get("score", "")}   {m.TrainReason or ""}')
    print('LAST RUNS')
    for r in s.scalars(select(PipelineRun).order_by(PipelineRun.PipelineRunID.desc()).limit(5)):
        print(f'  #{r.PipelineRunID} {r.StartedAt:%Y-%m-%d %H:%M} {r.TriggeredBy:9} {r.Status:6} files {r.FilesLoaded}/{r.FilesFound} '
              f'rejected {r.FilesRejected} maps {r.MapsLabeled} lots {r.LotsScored} notes {r.NotesTagged} trained {r.ModelsTrained}')
    s.close()


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'run'
    if cmd == 'bootstrap': bootstrap()
    elif cmd == 'run': run('SCHEDULE')
    elif cmd == 'watch':
        every = int(sys.argv[2]) if len(sys.argv) > 2 else 60
        while True:
            run('SCHEDULE'); print(f'next run in {every} s (Ctrl+C to stop)'); time.sleep(every)
    elif cmd == 'status': status()
    else: print(__doc__)

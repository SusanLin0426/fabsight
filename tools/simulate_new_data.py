"""Simulate new production at FabSight so the pipeline has new data to process (demo tool).   Author: Susan Lin

It plays the role of the factory systems:
  MES / FDC  -> new lots, wafers, process runs, tool sensor readings, in-line test results (written to the ODS with the ORM)
  Prober     -> wafer-map files (.npy + .json) dropped in lake/landing/prober/
  CMMS       -> repair notes (.json, with technician names) dropped in lake/landing/cmms/
and optionally the engineers: --review N confirms / corrects N model-labeled wafer maps (as the review page of the app does).

usage: python3 tools/simulate_new_data.py --lots 60 --notes 20 --bad 3 [--fault] [--review 200]
"""
import os, sys, io, json, argparse, datetime as dt, random
import numpy as np
from sqlalchemy import select, func, text, insert

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from fabsight.config import LANDING, lake_path, lake_uri, ROOT
from fabsight.orm import (session, Lot, Wafer, ProcessRun, SensorReading, LotTestResult, WorkOrder, WaferMap, AuditLog, Employee,
                          Equipment)
from fabsight.sim import make_map, pick_pattern

ap = argparse.ArgumentParser()
ap.add_argument('--lots', type=int, default=60)
ap.add_argument('--notes', type=int, default=20)
ap.add_argument('--bad', type=int, default=3, help='number of broken files (to show the quality checks)')
ap.add_argument('--fault', action='store_true', help='a new tool problem on CVD-02 (pad oxide deposition)')
ap.add_argument('--review', type=int, default=0, help='engineers confirm/correct this many model-labeled maps')
ap.add_argument('--seed', type=int, default=None)
a = ap.parse_args()
rng = np.random.default_rng(a.seed)
s = session()
TRUTH = os.path.join(ROOT, 'out', 'sim_truth'); os.makedirs(TRUTH, exist_ok=True)
truth_file = os.path.join(TRUTH, 'wafer_pattern_truth_by_scribe.csv')


def truth_by_map():
    """true pattern of each wafer map (known only because the data is simulated) - used to play the engineers"""
    t = {}
    p0 = os.path.join(TRUTH, 'wafer_pattern_truth.csv')
    if os.path.exists(p0):
        for line in open(p0).read().split('\n')[1:]:
            if line: i, p = line.split(','); t[int(i)] = p
    if os.path.exists(truth_file):
        sc = dict(line.split(',') for line in open(truth_file).read().split('\n') if line)
        for wid, scribe in s.execute(select(WaferMap.WaferMapID, Wafer.ScribeID).join(Wafer)):
            if scribe in sc: t[wid] = sc[scribe]
    return t


# ------------------------------------------------------------------------------------------- engineers review maps
if a.review:
    truth = truth_by_map()
    engineers = list(s.scalars(select(Employee.EmployeeID).where(Employee.JobRole.in_(['QUALITY_ENG', 'PROCESS_ENG']))))
    maps = s.scalars(select(WaferMap).where(WaferMap.LabelSource == 'MODEL', WaferMap.ReviewedBy.is_(None))
                     .order_by(WaferMap.LabelConfidence, WaferMap.WaferMapID).limit(a.review)).all()
    fixed = 0
    for m in maps:
        true = truth.get(m.WaferMapID, m.PatternCode); who = int(rng.choice(engineers))
        if true != m.PatternCode: fixed += 1
        s.add(AuditLog(EmployeeID=who, Action='LABEL_CONFIRMED' if true == m.PatternCode else 'LABEL_CORRECTED', EntityType='WaferMap',
                       EntityID=m.WaferMapID, Detail=f'model said {m.PatternCode} ({m.LabelConfidence}), engineer: {true}'))
        m.PatternCode, m.LabelSource, m.ReviewedBy, m.ReviewedAt = true, 'MANUAL', who, dt.datetime.now()
    s.commit()
    print(f'engineers reviewed {len(maps)} model-labeled maps: {len(maps) - fixed} confirmed, {fixed} corrected')

if a.lots == 0 and a.notes == 0 and a.bad == 0:
    sys.exit(0)

# ------------------------------------------------------------------------------------------- reference data
steps = s.execute(text("""SELECT rs.RouteID, rs.StepSeq, rs.StepName, rc.StepType, rs.DefaultRecipeID FROM ods.RouteStep rs
                          JOIN ods.Recipe rc ON rc.RecipeID = rs.DefaultRecipeID ORDER BY rs.RouteID, rs.StepSeq""")).all()
latest_recipe = dict(s.execute(text("""SELECT DISTINCT ON (RecipeName) RecipeName, RecipeID FROM ods.Recipe
                                       ORDER BY RecipeName, RecipeVersion DESC""")).all())
recipe_name = dict(s.execute(text('SELECT RecipeID, RecipeName FROM ods.Recipe')).all())
pool = {}
for eid, st in s.execute(text('SELECT e.EquipmentID, t.StepType FROM ods.Equipment e JOIN ods.EquipmentType t USING (EquipTypeCode)')):
    pool.setdefault(st, []).append(eid)
chambers = {}
for eid, ch in s.execute(text('SELECT EquipmentID, ChamberCode FROM ods.Chamber')): chambers.setdefault(eid, []).append(ch)
sensors = {}
for sid, eid, name, k in s.execute(text('SELECT SensorID, EquipmentID, SensorName, SecomFeature FROM ods.Sensor')):
    sensors.setdefault((eid, name.split('_F')[0]), []).append((sid, k))
code = {e.EquipmentID: e.EquipmentCode for e in s.scalars(select(Equipment))}
ops = list(s.scalars(select(Employee.EmployeeID).where(Employee.JobRole == 'OPERATOR')))
techs = s.execute(select(Employee.EmployeeID, Employee.FirstName, Employee.LastName).where(Employee.JobRole == 'TECHNICIAN')).all()
# sensor behavior of the line (value distribution of each sensor), from the external SECOM file
X = np.array([[float('nan') if v == 'NaN' else float(v) for v in line.split()]
              for line in open(lake_path(lake_uri('raw/external/secom/secom.data'))).read().strip().split('\n')])
med = np.nanmedian(X, 0); mad = 1.4826 * np.nanmedian(np.abs(X - med), 0)
sd = np.where(mad > 1e-9, mad, np.nan_to_num(np.nanstd(X, 0)))
fault_tool = next(e for e, c in code.items() if c == 'CVD-02')
fault_feats = [k for k in range(100, 200) if sd[k] > 1e-9 and np.isnan(X[:, k]).mean() < 0.2][:12]

# ------------------------------------------------------------------------------------------- new lots (MES / FDC)
t_last = s.scalar(select(func.max(LotTestResult.TestTime)).where(LotTestResult.TestType == 'INLINE'))
open_orders = s.execute(text("""SELECT w.WorkOrderID, w.ProductID, w.WaferQty - coalesce(sum(l.WaferCount), 0) AS left_ FROM ods.WorkOrder w
                                LEFT JOIN ods.Lot l ON l.WorkOrderID = w.WorkOrderID GROUP BY w.WorkOrderID
                                HAVING w.WaferQty - coalesce(sum(l.WaferCount), 0) >= 25 ORDER BY (w.QuoteID IS NULL), w.WorkOrderID DESC""")).all()
open_orders = [dict(wo=r[0], pid=r[1], left=r[2]) for r in open_orders]
route_of = {1: 2, 2: 3}
sensor_rows, new_maps, truth_lines = [], [], []
n_fail = n_fault = 0
for i in range(a.lots):
    test_t = (t_last + dt.timedelta(hours=float(rng.uniform(1, 2.5)) * (i + 1))).replace(second=0, microsecond=0)
    start = test_t - dt.timedelta(hours=int(rng.integers(60, 100)))
    wo = next((o for o in open_orders if o['left'] >= 25), None)
    if wo is not None:
        pid = wo['pid']; wo['left'] -= 25
    else:
        pid = 1 if rng.random() < 0.7 else 2
    lot = Lot(LotCode='TMP', RouteID=route_of[pid], WorkOrderID=wo['wo'] if wo is not None else None, FabID=1, LotType='PROD',
              StartTime=start, WaferCount=25, Status='WIP')
    s.add(lot); s.flush(); lot.LotCode = f'L6{lot.LotID:05d}'
    wafers = [Wafer(ScribeID=f'{lot.LotCode}-W{k:02d}', LotID=lot.LotID, SlotNo=k, Status='ACTIVE') for k in range(1, 26)]
    s.add_all(wafers)
    t = start; faulty = False
    v = X[rng.integers(0, len(X), 590), np.arange(590)]
    for rid, seq, nm, st, rec in [x for x in steps if x[0] == lot.RouteID]:
        e = int(rng.choice(pool[st]))
        if a.fault and nm == 'PAD_OXIDE_DEP' and rng.random() < 0.25: e = fault_tool
        ch = str(rng.choice(chambers[e])) if chambers.get(e) else None
        dur = dt.timedelta(minutes=int(rng.integers(40, 180)))
        run = ProcessRun(LotID=lot.LotID, RouteID=rid, StepSeq=seq, PassNo=1, EquipmentID=e, ChamberCode=ch,
                         RecipeID=latest_recipe[recipe_name[rec]], OperatorID=int(rng.choice(ops)), TrackInTime=t, TrackOutTime=t + dur)
        s.add(run); s.flush()
        if a.fault and e == fault_tool and nm == 'PAD_OXIDE_DEP':
            faulty = True
            v[fault_feats] = np.nan_to_num(v[fault_feats], nan=0) + rng.uniform(2.5, 4.5, len(fault_feats)) * sd[fault_feats]
        for sid, k in sensors.get((e, nm[:10]), []):
            if not np.isnan(v[k - 1]): sensor_rows.append(dict(RunID=run.RunID, SensorID=sid, Value=float(v[k - 1])))
        t = t + dur + dt.timedelta(minutes=int(rng.integers(20, 240)))
    fail = rng.random() < (0.40 if faulty else 0.045)
    n_fail += fail; n_fault += faulty
    s.add(LotTestResult(LotID=lot.LotID, TestTime=test_t, TestType='INLINE', PassFail='FAIL' if fail else 'PASS'))
    lot.Status = 'HOLD' if fail else 'WIP'
    sort_t = test_t + dt.timedelta(hours=int(rng.integers(20, 48)))
    for w in [wafers[0], wafers[12]]:
        pat = pick_pattern(rng, fail, 'Center' if faulty else None)
        new_maps.append((w.ScribeID, sort_t, make_map(pat, rng))); truth_lines.append(f'{w.ScribeID},{pat}')
if sensor_rows:
    s.execute(insert(SensorReading), sensor_rows)        # ORM bulk insert (one statement, many rows)
s.commit()
with open(truth_file, 'a') as f: f.write(''.join(line + '\n' for line in truth_lines))

# ------------------------------------------------------------------------------------------- prober files
pdir = os.path.join(LANDING, 'prober'); os.makedirs(pdir, exist_ok=True)
for scribe, ts_, m in new_maps:
    buf = io.BytesIO(); np.save(buf, m); open(os.path.join(pdir, f'{scribe}.npy'), 'wb').write(buf.getvalue())
    json.dump(dict(scribe_id=scribe, test_time=ts_.isoformat(), tester='PRB-01', die_rows=32, die_cols=32), open(os.path.join(pdir, f'{scribe}.json'), 'w'))

# ------------------------------------------------------------------------------------------- CMMS repair notes
cdir = os.path.join(LANDING, 'cmms'); os.makedirs(cdir, exist_ok=True)
symptoms = {'ETCH': ['RF reflected power high', 'chamber pressure drift', 'endpoint signal noisy'], 'DEP': ['film thickness out of range',
            'heater zone 2 unstable', 'showerhead temperature drift'], 'CMP': ['removal rate low', 'slurry flow alarm'],
            'LITHO': ['overlay drift on lot sampling', 'focus offset'], 'CLEAN': ['particle count high'], 'IMPLANT': ['beam current unstable']}
st_of = {e: st for st, es in pool.items() for e in es}
for i in range(a.notes):
    e = fault_tool if (a.fault and i < a.notes // 3) else int(rng.choice([x for x in code if st_of[x] in symptoms]))
    tid, fn, ln = techs[int(rng.integers(len(techs)))]
    opened = t_last + dt.timedelta(hours=float(rng.uniform(0, 48)))
    sym = 'showerhead temperature drift' if e == fault_tool and a.fault else str(rng.choice(symptoms[st_of[e]]))
    hrs = float(rng.uniform(1, 10))
    doc = dict(tool=code[e], chamber=str(rng.choice(chambers[e])) if chambers.get(e) else None, technician=f'{fn} {ln}', technician_id=int(tid),
               type='UNSCHEDULED', opened=opened.isoformat(timespec='minutes'), closed=(opened + dt.timedelta(hours=hrs)).isoformat(timespec='minutes'),
               symptom=sym, actions=['checked interlocks', 'ran qualification wafer: PASS'],
               notes=f'{fn} {ln} took {code[e]} down. Symptom: {sym}. Tool back after {hrs:.1f} h. Call {fn} at ext. {4000 + tid}.')
    json.dump(doc, open(os.path.join(cdir, f'cmms_{opened:%Y%m%d%H%M}_{i:03d}.json'), 'w'), indent=1)

# ------------------------------------------------------------------------------------------- broken files (quality checks)
bad = []
if a.bad >= 1:
    m = make_map('none', rng); m[5, 5] = 7; buf = io.BytesIO(); np.save(buf, m)
    open(os.path.join(pdir, 'BADCODE-W01.npy'), 'wb').write(buf.getvalue())
    json.dump(dict(scribe_id=new_maps[0][0] if new_maps else 'X', test_time=dt.datetime.now().isoformat()), open(os.path.join(pdir, 'BADCODE-W01.json'), 'w'))
    bad.append('wafer map with an unknown die code')
if a.bad >= 2:
    buf = io.BytesIO(); np.save(buf, make_map('none', rng)); open(os.path.join(pdir, 'L699999-W01.npy'), 'wb').write(buf.getvalue())
    json.dump(dict(scribe_id='L699999-W01', test_time=dt.datetime.now().isoformat()), open(os.path.join(pdir, 'L699999-W01.json'), 'w'))
    bad.append('wafer map of a wafer that does not exist')
if a.bad >= 3:
    open(os.path.join(cdir, 'cmms_broken.json'), 'w').write('{"tool": "ETCH-01", "notes": "cut off')
    bad.append('repair note that is not valid JSON')
print(f'new lots {a.lots} ({n_fail} failed in-line, {n_fault} ran on the faulty tool) | sensor readings {len(sensor_rows)} | '
      f'wafer-map files {len(new_maps)} | repair notes {a.notes} | broken files {len(bad)}: {"; ".join(bad)}')

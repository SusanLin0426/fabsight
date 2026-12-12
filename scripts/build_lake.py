"""Build the FabSight data lake (local mirror of gs://fabsight-lake-susan) and the ODS load files.
Author: Susan Lin, Database Systems CSCI-GA.2433-001   (final version, Part IV)

Two kinds of data are kept apart (rule from class: operational data vs. analytics data):
  OPERATIONAL (ODS) : FabSight's own day-to-day records - lots, wafers, process runs, tool sensor readings,
                      wafer-sort maps, repair notes, orders. FabSight is a teaching company, so these records
                      are produced by this script (fixed random seed = repeatable).
  EXTERNAL (lake)   : public real-world semiconductor data used to TRAIN the models -
                      UCI SECOM (1,567 lots x 590 sensors, pass/fail) and WM-811K (811,457 real wafer maps).
                      They are stored unchanged in raw/external/ and never loaded into the ODS tables.
"""
import os, io, re, json, csv, hashlib, gzip, datetime as dt, shutil
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LAKE = os.path.join(ROOT, 'lake')
ODS = os.path.join(ROOT, 'out', 'ods_csv')
BUCKET = 'gs://fabsight-lake-susan'
rng = np.random.default_rng(2433)
shutil.rmtree(LAKE, ignore_errors=True); shutil.rmtree(ODS, ignore_errors=True)
os.makedirs(LAKE); os.makedirs(ODS)
TRUTH = os.path.join(ROOT, 'out', 'sim_truth'); shutil.rmtree(TRUTH, ignore_errors=True); os.makedirs(TRUTH)

T = {}
def add(t, **r): T.setdefault(t, []).append(r)
catalog = []
NOW = '2026-11-01 06:00:00'
def put(rel, data, zone, domain, fmt, source, pii=False, retention='WARM', schema='v1', parent=None):
    """Write a file into the lake and register it in the catalog (DataLakeObject)."""
    p = os.path.join(LAKE, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb' if isinstance(data, bytes) else 'w') as f: f.write(data)
    b = open(p, 'rb').read()
    oid = len(catalog) + 1
    catalog.append(dict(ObjectID=oid, ObjectURI=f'{BUCKET}/{rel}', Zone=zone, DataDomain=domain, FileFormat=fmt,
                        SourceSystem=source, SizeBytes=len(b), Checksum=hashlib.sha1(b).hexdigest(),
                        IngestedAt=NOW, SchemaVersion=schema, ContainsPII=pii, RetentionClass=retention, DerivedFromObjectID=parent))
    return oid
def ts(x): return x.strftime('%Y-%m-%d %H:%M:%S')

# =====================================================================================
# 1. EXTERNAL DATA -> raw/external (copied unchanged, used only for model training)
# =====================================================================================
src = os.path.join(ROOT, 'data')
secom_raw = open(os.path.join(src, 'secom', 'secom.data')).read()
labels_raw = open(os.path.join(src, 'secom', 'secom_labels.data')).read()
SECOM_OID = put('raw/external/secom/secom.data', secom_raw, 'RAW', 'EXTERNAL', 'TXT', 'UCI', retention='ARCHIVE')
LABEL_OID = put('raw/external/secom/secom_labels.data', labels_raw, 'RAW', 'EXTERNAL', 'TXT', 'UCI', retention='ARCHIVE')
X = np.array([[float('nan') if v == 'NaN' else float(v) for v in line.split()] for line in secom_raw.strip().split('\n')])
lab = []
for line in labels_raw.strip().split('\n'):
    y, t = line.split(' ', 1)
    lab.append((int(y), dt.datetime.strptime(t.strip().strip('"'), '%d/%m/%Y %H:%M:%S')))
N, F = X.shape
assert (N, F) == (1567, 590)
wm_file = os.path.join(src, 'wm811k', 'wm811k_32.npz')
if not os.path.exists(wm_file):
    raise SystemExit('missing data/wm811k/wm811k_32.npz - run tools/prep_wm811k.py on LSWMD.pkl first (see README)')
WM_OID = put('raw/external/wm811k/wm811k_32.npz', open(wm_file, 'rb').read(), 'RAW', 'EXTERNAL', 'NPZ', 'WM-811K', retention='ARCHIVE')
put('raw/external/wm811k/wm811k_summary.json', open(os.path.join(src, 'wm811k', 'wm811k_summary.json')).read(), 'RAW', 'EXTERNAL', 'JSON',
    'WM-811K', retention='ARCHIVE', parent=WM_OID)
# analysis-ready copy of SECOM (one row per lot) for training the abnormal-lot model
rows = ['SecomRow,TestTime,FAIL,' + ','.join(f'F{k + 1:03d}' for k in range(F))]
for i in range(N):
    rows.append(f"{i + 1},{ts(lab[i][1])},{1 if lab[i][0] == 1 else 0}," + ','.join('' if np.isnan(v) else repr(float(v)) for v in X[i]))
put('consumption/features/secom_lot_features.csv.gz', gzip.compress(('\n'.join(rows) + '\n').encode(), mtime=0),
    'CONSUMPTION', 'FEATURES', 'CSV', 'FABSIGHT_ETL', retention='ARCHIVE', parent=SECOM_OID)

# =====================================================================================
# 2. MASTER DATA (FabSight operational records)
# =====================================================================================
add('Fab', FabID=1, FabCode='TW-F1', FabName='FabSight Fab 1', Country='Taiwan', City='Taichung', WaferSizeMM=300, TimeZone='Asia/Taipei')
add('Fab', FabID=2, FabCode='US-F2', FabName='FabSight Fab 2', Country='United States', City='Boise', WaferSizeMM=300, TimeZone='America/Boise')

first = ['Amy', 'Ben', 'Chen', 'Dana', 'Eric', 'Fang', 'Grace', 'Hao', 'Ivy', 'Jack', 'Kai', 'Lena', 'Ming', 'Nina', 'Owen',
         'Pei', 'Quinn', 'Rui', 'Sara', 'Tom', 'Uma', 'Vic', 'Wei', 'Xin', 'Yan', 'Zoe']
last = ['Wang', 'Lin', 'Chang', 'Huang', 'Liu', 'Tsai', 'Yang', 'Wu', 'Hsu', 'Cheng', 'Smith', 'Lee', 'Kim', 'Garcia']
roles = ['OPERATOR'] * 16 + ['TECHNICIAN'] * 10 + ['PROCESS_ENG'] * 6 + ['EQUIP_ENG'] * 4 + ['QUALITY_ENG'] * 4
for i, r in enumerate(roles, 1):
    add('Employee', EmployeeID=i, EmployeeNumber=f'E{10000 + i}', FabID=1, LastName=last[i % len(last)], FirstName=first[i % len(first)],
        JobRole=r, Shift='ABCD'[i % 4] if r in ('OPERATOR', 'TECHNICIAN') else 'DAY', HireDate=f'20{i % 8:02d}-0{1 + i % 9}-15', Status='ACTIVE')
emp = T['Employee']
by_role = lambda r: [e['EmployeeID'] for e in emp if e['JobRole'] == r]
OPS, TECHS, PENG, EENG, QENG = map(by_role, ['OPERATOR', 'TECHNICIAN', 'PROCESS_ENG', 'EQUIP_ENG', 'QUALITY_ENG'])
name_of = {e['EmployeeID']: f"{e['FirstName']} {e['LastName']}" for e in emp}

for i, (code, nm, cty, seg, q) in enumerate([
        ('C-NOVA', 'Nova Modules Inc.', 'United States', 'DATACENTER', 'STD'),
        ('C-ORBIT', 'Orbit Mobile Co.', 'South Korea', 'MOBILE', 'STD'),
        ('C-PIX', 'Pixel PC Ltd.', 'Taiwan', 'PC', 'STD'),
        ('C-AUTO', 'Delta Auto Electronics', 'Germany', 'AUTOMOTIVE', 'AUTO'),
        ('C-HOME', 'HomeSmart Devices', 'Japan', 'CONSUMER', 'STD'),
        ('C-CLOUD', 'CloudScale Systems', 'United States', 'DATACENTER', 'STD')], 1):
    add('Customer', CustomerID=i, CustomerCode=code, CustomerName=nm, Country=cty, Segment=seg, QualityLevel=q)

add('Product', ProductID=1, ProductCode='D1B-16G', ProductName='16Gb DDR5 DRAM', ProductFamily='DRAM', TechnologyNode='1-beta', DieSizeMM2=68.5, GrossDiePerWafer=812)
add('Product', ProductID=2, ProductCode='N176-512G', ProductName='512Gb 176L TLC NAND', ProductFamily='NAND', TechnologyNode='176L', DieSizeMM2=82.0, GrossDiePerWafer=698)

for vid, vn, vc in [(1, 'Applied Materials', 'United States'), (2, 'Lam Research', 'United States'), (3, 'Tokyo Electron', 'Japan'),
                    (4, 'ASML', 'Netherlands'), (5, 'KLA', 'United States'), (6, 'Advantest', 'Japan')]:
    add('Vendor', VendorID=vid, VendorName=vn, Country=vc)
vname = {v['VendorID']: v for v in T['Vendor']}
etypes = [('ETCH-X9', 'Conductor etch, 4 chambers', 'ETCH', 2, 4), ('CVD-P5', 'PECVD deposition, 3 chambers', 'DEP', 1, 3),
          ('LITHO-I7', 'ArF immersion scanner', 'LITHO', 4, 0), ('CMP-R3', 'CMP polisher, 2 platens', 'CMP', 1, 2),
          ('IMP-H2', 'High-current implanter', 'IMPLANT', 1, 0), ('WET-S4', 'Single-wafer wet clean', 'CLEAN', 3, 2),
          ('MET-C8', 'CD-SEM / overlay metrology', 'METRO', 5, 0), ('PROBE-T6', 'Wafer prober + memory tester', 'TEST', 6, 0)]
for code, d, st, vid, nch in etypes:
    add('EquipmentType', EquipTypeCode=code, Description=d, StepType=st, VendorID=vid,
        VendorName=vname[vid]['VendorName'], VendorCountry=vname[vid]['Country'])
CODE = dict(ETCH='ETCH', DEP='CVD', LITHO='SCAN', CMP='CMP', IMPLANT='IMP', CLEAN='WET', METRO='MET', TEST='PRB')
pool, eid = {}, 0
for code, d, st, vid, nch in etypes:
    for k in range(1, (3 if st in ('ETCH', 'DEP') else 2) + 1):
        eid += 1
        add('Equipment', EquipmentID=eid, EquipmentCode=f'{CODE[st]}-{k:02d}', FabID=1, EquipTypeCode=code, InstallDate=f'200{4 + k}-03-01', Status='PRODUCTIVE')
        pool.setdefault(st, []).append(eid)
        for c in 'ABCD'[:nch]:
            add('Chamber', EquipmentID=eid, ChamberCode=c, Status='UP', LastPMDate='2026-10-20')
eq_code = {e['EquipmentID']: e['EquipmentCode'] for e in T['Equipment']}
chambers = {}
for c in T['Chamber']: chambers.setdefault(c['EquipmentID'], []).append(c['ChamberCode'])

# route steps: (name, type, monitored SECOM feature range)
STEPS = [('PRE_CLEAN', 'CLEAN', None), ('PAD_OXIDE_DEP', 'DEP', (100, 200)), ('ACTIVE_LITHO', 'LITHO', (300, 400)),
         ('STI_ETCH', 'ETCH', (0, 100)), ('STI_CMP', 'CMP', (200, 300)), ('WELL_IMPLANT', 'IMPLANT', (400, 500)),
         ('POST_IMPLANT_CLEAN', 'CLEAN', (500, 590)), ('GATE_DEP', 'DEP', None), ('GATE_LITHO', 'LITHO', None),
         ('GATE_ETCH', 'ETCH', None), ('CD_MEASURE', 'METRO', None), ('METAL_DEP', 'DEP', None),
         ('METAL_CMP', 'CMP', None), ('FINAL_INSPECT', 'METRO', None)]
rid = 0; recipe_of = {}
for nm, st, _ in STEPS:
    rid += 1
    add('Recipe', RecipeID=rid, RecipeName=f'RCP_{nm}', RecipeVersion=1, StepType=st, ApprovedBy=PENG[rid % len(PENG)],
        ApprovedAt='2026-06-01 09:00:00', Status='RELEASED'); recipe_of[(nm, 1)] = rid
rid += 1   # STI_ETCH recipe v2 released mid-August (recipe version case)
add('Recipe', RecipeID=rid, RecipeName='RCP_STI_ETCH', RecipeVersion=2, StepType='ETCH', ApprovedBy=PENG[0],
    ApprovedAt='2026-08-15 10:00:00', Status='RELEASED'); recipe_of[('STI_ETCH', 2)] = rid
RECIPE_V2_FROM = dt.datetime(2026, 8, 15, 10)

routes = [(1, 'R-D1B', 1, 1, '2026-06-01', '2026-08-31'), (2, 'R-D1B', 2, 1, '2026-09-01', None), (3, 'R-N176', 1, 2, '2026-06-01', None)]
pname = {1: '16Gb DDR5 DRAM', 2: '512Gb 176L TLC NAND'}
for r_id, rc, rv, pid, f, t in routes:
    add('Route', RouteID=r_id, RouteCode=rc, RouteVersion=rv, ProductID=pid, ProductName=pname[pid], EffectiveFrom=f, EffectiveTo=t)
    for s, (nm, st, mon) in enumerate(STEPS, 1):
        add('RouteStep', RouteID=r_id, StepSeq=s * 10, StepName=nm, StepType=st, DefaultRecipeID=recipe_of[(nm, 1)], IsMonitored=mon is not None)

# sensors: FabSight tools carry the same 590-sensor layout as the SECOM line (feature k = sensor k on that step's tools)
sid = 0; sensor_of = {}
for s, (nm, st, mon) in enumerate(STEPS, 1):
    if not mon: continue
    for e_ in pool[st]:
        for k in range(mon[0], mon[1]):
            sid += 1
            add('Sensor', SensorID=sid, EquipmentID=e_, ChamberCode='', SensorName=f'{nm[:10]}_F{k + 1:03d}', Unit=None, SecomFeature=k + 1)
            sensor_of[(e_, k)] = sid

pats = [('Center', 'Failing dies clustered in the wafer center', 'Non-uniform deposition or CMP center-fast removal'),
        ('Donut', 'Ring of failures between center and edge', 'Chuck temperature ring, spin-coat issue'),
        ('Edge-Loc', 'Failures in one local area at the edge', 'Clamp ring / edge exclusion, handling'),
        ('Edge-Ring', 'Failures all around the wafer edge', 'Etch or deposition edge non-uniformity'),
        ('Loc', 'Local cluster of failures inside the wafer', 'Particle or local contamination'),
        ('Near-full', 'Almost all dies fail', 'Wrong recipe, mis-processing, tool fault'),
        ('Random', 'Failures spread randomly', 'Particles, random defects'),
        ('Scratch', 'Line of failures across the wafer', 'Robot or CMP scratch'),
        ('none', 'No spatial pattern (normal wafer)', None)]
for p in pats: add('DefectPattern', PatternCode=p[0], Description=p[1], TypicalRootCause=p[2])
pdesc = {p[0]: p[1] for p in pats}
put('raw/external/wm811k_pattern_reference.json', json.dumps([dict(pattern=p[0], description=p[1], root_cause=p[2]) for p in pats], indent=2),
    'RAW', 'EXTERNAL', 'JSON', 'WM-811K', retention='ARCHIVE')

# =====================================================================================
# 3. LOTS, WORK ORDERS, WAFERS, PROCESS RUNS, SENSOR READINGS, IN-LINE TEST (FabSight operations, Jul-Oct 2026)
# =====================================================================================
N_LOTS = 1567
T0, T1 = dt.datetime(2026, 7, 19, 6), dt.datetime(2026, 10, 17, 6)
test_times = sorted(T0 + (T1 - T0) * float(u) for u in rng.random(N_LOTS))
lot_info = {}
wo_id = 0; wo_left = 0
for n, test_t in enumerate(test_times, 1):
    test_t = test_t.replace(second=0, microsecond=0)
    start = test_t - dt.timedelta(hours=int(rng.integers(60, 100)))
    pid = 1 if rng.random() < 0.7 else 2
    route = 3 if pid == 2 else (2 if start >= dt.datetime(2026, 9, 1) else 1)
    eng = rng.random() < 0.06
    if not eng:
        if wo_left == 0:
            wo_id += 1; wo_left = int(rng.integers(12, 30))
            add('WorkOrder', WorkOrderID=wo_id, WorkOrderNumber=f'WO-2026-{wo_id:04d}', CustomerID=int(rng.integers(1, 7)) if rng.random() < 0.9 else None,
                ProductID=pid, WaferQty=wo_left * 25, DueDate=(start + dt.timedelta(days=45)).date().isoformat(), Priority=1 if rng.random() < 0.08 else 5)
        wo_left -= 1
    add('Lot', LotID=n, LotCode=f'L6{n:05d}', ProductID=pid, ProductName=pname[pid], RouteID=route, WorkOrderID=None if eng else wo_id,
        FabID=1, ParentLotID=None, LotType='ENG' if eng else 'PROD', StartTime=ts(start), WaferCount=25, Status='SHIPPED')
    lot_info[n] = dict(test=test_t, start=start, pid=pid, route=route)
# a work order is for one product: align lots with their order's product
wo_prod = {}
for l in T['Lot']:
    if l['WorkOrderID']: wo_prod.setdefault(l['WorkOrderID'], l['ProductID'])
for w in T['WorkOrder']: w['ProductID'] = wo_prod[w['WorkOrderID']]
for l in T['Lot']:
    if l['WorkOrderID'] and l['ProductID'] != wo_prod[l['WorkOrderID']]:
        l['ProductID'] = wo_prod[l['WorkOrderID']]; l['ProductName'] = pname[l['ProductID']]
        li = lot_info[l['LotID']]; li['pid'] = l['ProductID']
        l['RouteID'] = li['route'] = 3 if l['ProductID'] == 2 else (2 if li['start'] >= dt.datetime(2026, 9, 1) else 1)

# lot splits: a few lots are split; children get the remaining wafers and are not tested yet
nlots = len(T['Lot'])
for parent in [50, 400, 900, 1300]:
    pl = T['Lot'][parent - 1]; nlots += 1
    pl['WaferCount'] = 20
    add('Lot', LotID=nlots, LotCode=pl['LotCode'] + '.1', ProductID=pl['ProductID'], ProductName=pl['ProductName'], RouteID=pl['RouteID'],
        WorkOrderID=pl['WorkOrderID'], FabID=1, ParentLotID=parent, LotType=pl['LotType'], StartTime=pl['StartTime'], WaferCount=5, Status='WIP')

wafer_id = 0; wafers_of = {}
for l in T['Lot']:
    slots = range(1, 21) if l['WaferCount'] == 20 else (range(21, 26) if l['ParentLotID'] else range(1, 26))
    for s in slots:
        wafer_id += 1
        add('Wafer', WaferID=wafer_id, ScribeID=f"{l['LotCode'].replace('.', '')}-W{s:02d}", LotID=l['LotID'], SlotNo=s, Status='ACTIVE')
        wafers_of.setdefault(l['LotID'], []).append(wafer_id)

# Tool sensor values. Each sensor behaves like the matching sensor of the SECOM line: a value is drawn from that
# sensor's own value distribution (one SECOM sensor at a time, so no SECOM lot is copied). Three tool problems
# ("fault episodes") are added on top: affected lots get shifted sensor values and fail more often.
EPISODES = [dict(step='STI_ETCH', tool='ETCH-02', start=dt.datetime(2026, 8, 12), end=dt.datetime(2026, 8, 20), pattern='Edge-Ring'),
            dict(step='STI_CMP', tool='CMP-01', start=dt.datetime(2026, 9, 24), end=dt.datetime(2026, 9, 30), pattern='Scratch'),
            dict(step='WELL_IMPLANT', tool='IMP-01', start=dt.datetime(2026, 10, 8), end=dt.datetime(2026, 10, 12), pattern='Donut')]
code_id = {v: k for k, v in eq_code.items()}
med = np.nanmedian(X, 0); mad = 1.4826 * np.nanmedian(np.abs(X - med), 0)
sd = np.where(mad > 1e-9, mad, np.nan_to_num(np.nanstd(X, 0)))
ep_feats = {}
for e in EPISODES:
    lo, hi = [m for nm, st, m in STEPS if nm == e['step']][0]
    cand = [k for k in range(lo, hi) if sd[k] > 1e-9 and np.isnan(X[:, k]).mean() < 0.2]
    ep_feats[e['tool']] = rng.choice(cand, 12, replace=False)
V = X[rng.integers(0, N, size=(N_LOTS, F)), np.arange(F)]          # sensor values per lot (row = lot)

run_id = 0; readings = []; runs_by_lot = {}
for lid, info in lot_info.items():
    t = info['start']; info['fault'] = None
    for s, (nm, st, mon) in enumerate(STEPS, 1):
        passes = 2 if (nm == 'ACTIVE_LITHO' and rng.random() < 0.03) else 1     # litho rework
        for p in range(1, passes + 1):
            run_id += 1
            e_ = int(rng.choice(pool[st])); ch = rng.choice(chambers[e_]) if chambers.get(e_) else None
            ep_hit = [ep for ep in EPISODES if nm == ep['step'] and eq_code[e_] == ep['tool'] and ep['start'] <= t < ep['end']]
            if ep_hit and p == passes:
                info['fault'] = ep_hit[0]
                k = ep_feats[ep_hit[0]['tool']]
                V[lid - 1, k] = np.nan_to_num(V[lid - 1, k], nan=med[k]) + rng.uniform(2.5, 4.5, len(k)) * sd[k]
            dur = dt.timedelta(minutes=int(rng.integers(40, 180)))
            rv = 2 if (nm == 'STI_ETCH' and t >= RECIPE_V2_FROM) else 1
            add('ProcessRun', RunID=run_id, LotID=lid, RouteID=info['route'], StepSeq=s * 10, PassNo=p, StepName=nm, EquipmentID=e_,
                ChamberCode=ch, RecipeID=recipe_of[(nm, rv)], OperatorID=int(rng.choice(OPS)), TrackInTime=ts(t), TrackOutTime=ts(t + dur))
            runs_by_lot.setdefault(lid, []).append((run_id, nm, e_, t))
            if mon and p == passes:
                for k in range(mon[0], mon[1]):
                    v = V[lid - 1, k]
                    if not np.isnan(v): readings.append((run_id, sensor_of[(e_, k)], repr(float(v))))
            t = t + dur + dt.timedelta(minutes=int(rng.integers(20, 240)))
    info['y'] = 1 if rng.random() < (0.40 if info['fault'] else 0.045) else -1
    add('LotTestResult', LotTestID=len(T.get('LotTestResult', [])) + 1, LotID=lid, TestTime=ts(info['test']), TestType='INLINE',
        PassFail='PASS' if info['y'] == -1 else 'FAIL', YieldPct=None, TesterID=None)
for l in T['Lot']:
    if not l['ParentLotID'] and lot_info[l['LotID']]['y'] == 1: l['Status'] = 'HOLD'
with open(os.path.join(TRUTH, 'lot_truth.csv'), 'w') as f:
    f.write('LotID,FaultTool,FaultStep,Fail\n')
    for lid, info in lot_info.items():
        f.write(f"{lid},{info['fault']['tool'] if info['fault'] else ''},{info['fault']['step'] if info['fault'] else ''},{1 if info['y'] == 1 else 0}\n")

# curated sensor data: long format, one gzip CSV per month (what the ODS loader reads)
by_month = {}
run_month = {r['RunID']: r['TrackInTime'][:7] for r in T['ProcessRun']}
for r in readings: by_month.setdefault(run_month[r[0]], []).append(r)
for m, rows in sorted(by_month.items()):
    body = 'RunID,SensorID,Value\n' + '\n'.join(','.join(map(str, r)) for r in rows) + '\n'
    put(f'curated/sensor_reading/month={m}/part-0000.csv.gz', gzip.compress(body.encode(), mtime=0), 'CURATED', 'SENSOR_RAW', 'CSV', 'FDC')

# =====================================================================================
# 4. WAFER MAPS from FabSight's prober (WM-811K encoding: 0 = no die, 1 = pass die, 2 = fail die)
# =====================================================================================
import sys; sys.path.insert(0, ROOT)
from fabsight.sim import make_map, pick_pattern, png_bytes, G
truth_rows = ['WaferMapID,TruePattern']
wm_id = 0; lot_yield = {}
for lid, info in lot_info.items():
    sort_t = info['test'] + dt.timedelta(hours=int(rng.integers(20, 48)))
    for w in [wafers_of[lid][0], wafers_of[lid][min(12, len(wafers_of[lid]) - 1)]]:
        pat = pick_pattern(rng, info['y'] == 1, info['fault']['pattern'] if info['fault'] else None)
        m = make_map(pat, rng)
        scribe = T['Wafer'][w - 1]['ScribeID']; day = sort_t.date().isoformat()
        buf = io.BytesIO(); np.save(buf, m)
        raw_oid = put(f'raw/wafer_map/sort_date={day}/{scribe}.npy', buf.getvalue(), 'RAW', 'WAFER_MAP', 'NPY', 'PROBER')
        png_oid = put(f'curated/wafer_map_png/sort_date={day}/{scribe}.png', png_bytes(m), 'CURATED', 'WAFER_MAP', 'PNG', 'PROBER', parent=raw_oid)
        good = int((m == 1).sum()); total = int((m > 0).sum())
        wm_id += 1
        manual = rng.random() < 0.25            # engineers reviewed about 1 in 4 maps by hand; the rest wait for the model
        add('WaferMap', WaferMapID=wm_id, WaferID=w, TestTime=ts(sort_t), DieRows=G, DieCols=G, GoodDie=good, TotalDie=total,
            PatternCode=pat if manual else None, PatternDescription=pdesc[pat] if manual else None, LabelSource='MANUAL' if manual else None,
            LabelConfidence=None, ImagePath=f'/prober/maps/{day}/{scribe}.png', RawObjectID=raw_oid, ImageObjectID=png_oid)
        truth_rows.append(f'{wm_id},{pat}')
        lot_yield.setdefault(lid, []).append((good, total, sort_t))
open(os.path.join(TRUTH, 'wafer_pattern_truth.csv'), 'w').write('\n'.join(truth_rows) + '\n')
for lid, ys in lot_yield.items():
    yp = sum(g for g, _, _ in ys) / sum(t for _, t, _ in ys)
    add('LotTestResult', LotTestID=len(T['LotTestResult']) + 1, LotID=lid, TestTime=ts(max(s for _, _, s in ys)), TestType='WAFER_SORT',
        PassFail='PASS' if yp >= 0.80 else 'FAIL', YieldPct=round(100 * yp, 2), TesterID=int(rng.choice(pool['TEST'])))

# =====================================================================================
# 5. EXCURSIONS: >= 3 FAIL lots with gaps < 24 h
# =====================================================================================
fails = sorted([(info['test'], lid) for lid, info in lot_info.items() if info['y'] == 1])
clusters, cur = [], [fails[0]]
for a, b in zip(fails, fails[1:]):
    if (b[0] - a[0]) < dt.timedelta(hours=24): cur.append(b)
    else:
        if len(cur) >= 3: clusters.append(cur)
        cur = [b]
if len(cur) >= 3: clusters.append(cur)
wm_by_lot = {}
for w in T['WaferMap']: wm_by_lot.setdefault(T['Wafer'][w['WaferID'] - 1]['LotID'], []).append(w['PatternCode'])
monitored = {s[0] for s in STEPS if s[2]}
for k, cl in enumerate(clusters, 1):
    lots = [l for _, l in cl]
    cnt = {}
    for l in lots:
        for _, nm, e_, _ in runs_by_lot[l]:
            if nm in monitored: cnt[e_] = cnt.get(e_, 0) + 1
    suspect = max(cnt, key=cnt.get)
    pc = [p for l in lots for p in wm_by_lot.get(l, []) if p and p != 'none']
    dom = max(sorted(set(pc)), key=pc.count) if pc else None
    sev = 'LOW' if len(lots) <= 4 else ('MEDIUM' if len(lots) <= 7 else 'HIGH')
    det = cl[2][0]; closed = cl[-1][0] + dt.timedelta(days=int(rng.integers(2, 6)))
    add('Excursion', ExcursionID=k, ExcursionCode=f'EXC-2026-{k:03d}', DetectedAt=ts(det), DetectionRule='>=3 FAIL lots, gaps < 24 h',
        Severity=sev, PatternCode=dom, SuspectEquipmentID=suspect, OwnerID=int(rng.choice(QENG)), Status='CLOSED', ClosedAt=ts(closed))
    for l in lots:
        add('ExcursionLot', ExcursionID=k, LotID=l, Disposition=str(rng.choice(['HOLD', 'REWORK', 'SCRAP', 'RELEASE'], p=[0.2, 0.3, 0.2, 0.3])))

# =====================================================================================
# 6. MAINTENANCE EVENTS + free-text technician logs (contain technician names = PII)
# =====================================================================================
symptoms = {'ETCH': ['RF reflected power high', 'chamber pressure drift', 'endpoint signal noisy', 'He backside leak'],
            'DEP': ['film thickness out of range', 'showerhead clog suspected', 'heater zone 2 unstable'],
            'LITHO': ['overlay drift on lot sampling', 'stage vibration alarm', 'focus offset'],
            'CMP': ['removal rate low', 'pad life reached', 'slurry flow alarm', 'scratch found on monitor wafer'],
            'IMPLANT': ['beam current unstable', 'dose uniformity fail'], 'CLEAN': ['particle count high', 'chemical concentration low'],
            'METRO': ['calibration due'], 'TEST': ['probe card contact fail']}
actions = ['replaced O-ring', 'cleaned chamber walls', 'replaced RF match unit', 'recalibrated MFC', 'replaced pad and conditioner disk',
           'seasoned chamber with 5 dummy wafers', 'replaced heater thermocouple', 'ran qualification wafer: PASS', 'leak check: PASS']
st_of = {e['EquipmentID']: dict((t[0], t[2]) for t in etypes)[e['EquipTypeCode']] for e in T['Equipment']}
events = []
def maint(e_, start, etype, exc=None):
    hrs = float(rng.uniform(2, 6) if etype == 'PM' else rng.uniform(1, 14))
    end = start + dt.timedelta(hours=hrs); tech = int(rng.choice(TECHS))
    ch = str(rng.choice(chambers[e_])) if chambers.get(e_) else None
    sym = str(rng.choice(symptoms[st_of[e_]])) if etype != 'PM' else 'scheduled preventive maintenance'
    acts = [str(a) for a in rng.choice(actions, size=int(rng.integers(2, 4)), replace=False)]
    events.append(dict(e_=e_, start=start, end=end, etype=etype, exc=exc, tech=tech, ch=ch, sym=sym, acts=acts, hrs=hrs))
t0, t1 = min(i['start'] for i in lot_info.values()), max(i['test'] for i in lot_info.values())
for e in T['Equipment']:
    d = t0 + dt.timedelta(days=float(rng.uniform(0, 14)))
    while d < t1:
        maint(e['EquipmentID'], d, 'PM'); d += dt.timedelta(days=14)
for _ in range(45):
    maint(int(rng.choice([e['EquipmentID'] for e in T['Equipment']])), t0 + (t1 - t0) * float(rng.random()), str(rng.choice(['UNSCHEDULED', 'CALIBRATION'], p=[0.8, 0.2])))
for x in T['Excursion']:
    maint(x['SuspectEquipmentID'], dt.datetime.strptime(x['DetectedAt'], '%Y-%m-%d %H:%M:%S') + dt.timedelta(hours=3), 'UNSCHEDULED', x['ExcursionID'])
events.sort(key=lambda r: r['start'])
masked = []; log_oids = []
for mid, ev in enumerate(events, 1):
    e_, start, tech, ch = ev['e_'], ev['start'], ev['tech'], ev['ch']
    note = (f"{name_of[tech]} took {eq_code[e_]}{'/' + ch if ch else ''} down at {start:%H:%M}. Symptom: {ev['sym']}. "
            f"Work done: {'; '.join(ev['acts'])}. " + (f"Opened because of excursion EXC-2026-{ev['exc']:03d}. " if ev['exc'] else '') +
            f"Tool returned to production after {ev['hrs']:.1f} h. Call {name_of[tech].split()[0]} at ext. {4000 + tech} for details.")
    doc = dict(event_id=mid, tool=eq_code[e_], chamber=ch, technician=name_of[tech], type=ev['etype'], opened=ts(start), closed=ts(ev['end']),
               symptom=ev['sym'], actions=ev['acts'], excursion=f"EXC-2026-{ev['exc']:03d}" if ev['exc'] else None, notes=note)
    oid = put(f'raw/maint_log/{start:%Y/%m}/ME{mid:05d}.json', json.dumps(doc, indent=2), 'RAW', 'MAINT_LOG', 'JSON', 'CMMS', pii=True)
    log_oids.append(oid)
    add('MaintenanceEvent', MaintEventID=mid, EquipmentID=e_, ChamberCode=ch, EventType=ev['etype'], StartTime=ts(start), EndTime=ts(ev['end']),
        TechnicianID=tech, TechnicianName=name_of[tech], Summary=f"{ev['etype']}: {ev['sym']}"[:200], ExcursionID=ev['exc'],
        LogFilePath=f'\\\\cmms\\logs\\ME{mid:05d}.txt', LogObjectID=oid)
    # curated copy with PII masked (names and phone extensions removed) for analysts
    nm = doc['technician']; tag = f'TECH-{tech:03d}'
    m = dict(doc, technician=tag, notes=re.sub(r'ext\. \d+', 'ext. ****', note.replace(nm, tag).replace(nm.split()[0], tag)))
    masked.append(json.dumps(m))
put('curated/maint_log_masked/maint_logs_2026.jsonl', '\n'.join(masked) + '\n', 'CURATED', 'MAINT_LOG', 'JSON', 'CMMS', pii=False, parent=log_oids[0])

# =====================================================================================
# 7. CONSUMPTION ZONE: FabSight lot feature table (one row per tested lot, 590 sensors + in-line result)
# =====================================================================================
rows = ['LotID,LotCode,TestTime,FAIL,' + ','.join(f'F{k + 1:03d}' for k in range(F))]
for lid, info in lot_info.items():
    rows.append(f"{lid},L6{lid:05d},{ts(info['test'])},{1 if info['y'] == 1 else 0}," + ','.join('' if np.isnan(v) else repr(float(v)) for v in V[lid - 1]))
put('consumption/features/fab_lot_features_2026.csv.gz', gzip.compress(('\n'.join(rows) + '\n').encode(), mtime=0),
    'CONSUMPTION', 'FEATURES', 'CSV', 'FABSIGHT_ETL')

# =====================================================================================
# 8. write ODS load files + catalog
# =====================================================================================
T['DataLakeObject'] = catalog
for t, rows_ in T.items():
    cols = list(rows_[0].keys())
    with open(os.path.join(ODS, f'{t}.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(cols)
        for r in rows_: w.writerow(['' if r.get(c) is None else r.get(c) for c in cols])
with open(os.path.join(ODS, 'SensorReading.csv'), 'w') as f:
    f.write('RunID,SensorID,Value\n'); f.write('\n'.join(','.join(map(str, r)) for r in readings) + '\n')
with open(os.path.join(LAKE, '_catalog.csv'), 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(catalog[0].keys())); w.writeheader(); w.writerows(catalog)
print({t: len(r) for t, r in T.items()}, 'SensorReading', len(readings))
print('lake files', len(catalog), 'excursions', len(clusters), 'fail lots', len(fails))

"""Export the analytics tables for Google Cloud (Cloud Storage -> BigQuery).   Author: Susan Lin, CSCI-GA.2433-001
Writes gcp_upload/ - upload its content to gs://fabsight-lake-susan (same folder names), then run sql/lin_p4_bigquery.sql.
usage: python3 tools/export_for_gcp.py
"""
import os, sys, shutil, gzip, glob
import pandas as pd
from sqlalchemy import text
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from fabsight.orm import session
from fabsight.config import ROOT, LAKE
from fabsight.pipeline import lot_features
from fabsight import ml

OUT = os.path.join(ROOT, 'gcp_upload'); shutil.rmtree(OUT, ignore_errors=True); os.makedirs(os.path.join(OUT, 'analytics'))
s = session()
t, X = lot_features(s)
f = pd.DataFrame(X, columns=ml.FEATS); f.insert(0, 'lotid', t.lotid.values); f.insert(1, 'testtime', t.testtime.values)
f.insert(2, 'product', t['product'].values); f.insert(3, 'fail', t.fail.values)
f.to_csv(os.path.join(OUT, 'analytics', 'lot_features.csv.gz'), index=False, compression='gzip')
q = {'lot_summary': 'SELECT LotID, LotCode, ProductCode, TestTime, InlineFail::int AS InlineFail, SortYieldPct, PatternedWafers FROM ods.mv_lot_review',
     'process_run': """SELECT r.RunID, r.LotID, rs.StepName, e.EquipmentCode, r.ChamberCode, r.TrackInTime, r.TrackOutTime FROM ods.ProcessRun r
                       JOIN ods.RouteStep rs ON rs.RouteID = r.RouteID AND rs.StepSeq = r.StepSeq JOIN ods.Equipment e ON e.EquipmentID = r.EquipmentID""",
     'lot_risk_local': """SELECT x.LotID, m.ModelVersion, x.RiskScore, (x.ActionTaken = 'EXTRA_METRO')::int AS Flagged FROM ods.LotRiskScore x
                          JOIN ods.MLModel m ON m.ModelID = x.ModelID WHERE m.Status = 'ACTIVE'"""}
for name, sql in q.items():
    pd.DataFrame(s.execute(text(sql)).mappings().all()).to_csv(os.path.join(OUT, 'analytics', f'{name}.csv'), index=False)
for p in glob.glob(os.path.join(LAKE, 'curated', 'sensor_reading', '*', '*.csv.gz')):
    d = os.path.join(OUT, os.path.relpath(os.path.dirname(p), LAKE)); os.makedirs(d, exist_ok=True); shutil.copy(p, d)
for root, _, files in os.walk(OUT):
    for fn in files:
        p = os.path.join(root, fn); print(f'{os.path.relpath(p, OUT):60} {os.path.getsize(p) / 1e6:6.2f} MB')

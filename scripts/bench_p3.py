"""Measure query times before and after the Part III physical design.   Author: Susan Lin"""
import os, subprocess, re, json, statistics, sys
CONN = os.environ.get('FABSIGHT_PG', '-d fabsight').split()   # psql connection options
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
def run(sql):
    out = subprocess.run(['psql'] + CONN + ['-At', '-c', 'SET search_path TO ods; EXPLAIN (ANALYZE, BUFFERS) ' + sql], text=True, capture_output=True)
    if out.returncode: raise SystemExit(out.stderr)
    return out.stdout
def t(sql, n=7):
    vals = [float(re.search(r'Execution Time: ([\d.]+)', run(sql)).group(1)) for _ in range(n)]
    return round(statistics.median(vals), 2)
Q = {
 'Q1 Tool history (one tool, one week)': (
   "SELECT r.RunID, r.LotID, r.TrackInTime FROM ProcessRun r WHERE r.EquipmentID = 7 AND r.TrackInTime BETWEEN '2026-09-01' AND '2026-09-08'",
   None),
 'Q2 Failed lots in September': (
   "SELECT LotID, TestTime FROM LotTestResult WHERE PassFail = 'FAIL' AND TestTime >= '2026-09-01' AND TestTime < '2026-10-01'",
   None),
 'Q3 Lot summary for dashboard (all lots)': (
   """SELECT l.LotID, l.LotCode, p.ProductCode, i.PassFail, s.YieldPct,
      (SELECT count(*) FROM WaferMap m JOIN Wafer wf USING (WaferID) WHERE wf.LotID = l.LotID AND m.PatternCode IS NOT NULL AND m.PatternCode <> 'none')
      FROM Lot l JOIN Route r USING (RouteID) JOIN Product p USING (ProductID)
      JOIN LotTestResult i ON i.LotID = l.LotID AND i.TestType = 'INLINE'
      LEFT JOIN LotTestResult s ON s.LotID = l.LotID AND s.TestType = 'WAFER_SORT'""",
   "SELECT * FROM mv_lot_summary"),
 'Q4 Weekly yield report': (
   """SELECT date_trunc('week', i.TestTime), p.ProductCode, count(*), avg((i.PassFail='FAIL')::int), avg(s.YieldPct)
      FROM Lot l JOIN Route r USING (RouteID) JOIN Product p USING (ProductID)
      JOIN LotTestResult i ON i.LotID = l.LotID AND i.TestType = 'INLINE'
      LEFT JOIN LotTestResult s ON s.LotID = l.LotID AND s.TestType = 'WAFER_SORT' GROUP BY 1, 2""",
   "SELECT * FROM mv_weekly_quality"),
 'Q5 Fail rate by tool and chamber': (
   """SELECT rs.StepName, e.EquipmentCode, r.ChamberCode, count(*), avg((i.PassFail='FAIL')::int)
      FROM ProcessRun r JOIN RouteStep rs ON rs.RouteID = r.RouteID AND rs.StepSeq = r.StepSeq
      JOIN Equipment e ON e.EquipmentID = r.EquipmentID JOIN LotTestResult i ON i.LotID = r.LotID AND i.TestType = 'INLINE'
      WHERE rs.IsMonitored GROUP BY 1, 2, 3""",
   "SELECT * FROM mv_tool_step_fail"),
 'Q6 Sensor readings of a run range (one month)': (
   "SELECT SensorID, avg(Value) FROM SensorReading WHERE RunID BETWEEN 11000 AND 16499 GROUP BY SensorID",
   None),
}
mode = sys.argv[1]
f = os.path.join(ROOT, 'out', 'bench_p3.json')
res = json.load(open(f)) if os.path.exists(f) and mode == 'after' else {}
for k, (base, mv) in Q.items():
    res.setdefault(k, {})[mode] = t(mv if (mode == 'after' and mv) else base)
json.dump(res, open(f, 'w'), indent=1); print(json.dumps(res, indent=1))
if mode == 'after':
    plan = run(Q['Q6 Sensor readings of a run range (one month)'][0])
    open(os.path.join(ROOT, 'out', 'bench_q6_plan.txt'), 'w').write(plan)
    open(os.path.join(ROOT, 'out', 'bench_q1_plan.txt'), 'w').write(run(Q['Q1 Tool history (one tool, one week)'][0]))

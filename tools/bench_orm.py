"""How the ORM queries of the application were optimized - measured.   Author: Susan Lin, CSCI-GA.2433-001
Counts the SQL statements and the time of the same screen built in different ways.
usage: python3 tools/bench_orm.py
"""
import os, sys, time, statistics
from sqlalchemy import event, select, func, text
from sqlalchemy.orm import selectinload, joinedload, lazyload

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from fabsight.orm import session, engine, Lot, LotTestResult, LotRiskScore, MLModel, LotReview, WorkOrder

N = {'n': 0}
event.listen(engine(), 'before_cursor_execute', lambda *a, **k: N.__setitem__('n', N['n'] + 1))


def measure(name, fn, reps=5):
    times, n = [], 0
    for _ in range(reps):
        s = session(); N['n'] = 0; t = time.perf_counter(); rows = fn(s); times.append((time.perf_counter() - t) * 1000); n = N['n']; s.close()
    print(f'{name:58} {n:6} SQL statements  {statistics.median(times):8.1f} ms   ({rows} rows)')


# the 10 work orders with the most lots
s0 = session()
WOS = [w for w, in s0.execute(select(Lot.WorkOrderID).where(Lot.WorkOrderID.is_not(None)).group_by(Lot.WorkOrderID).order_by(func.count().desc()).limit(10))]
s0.close()


def order_tracking_lazy(s):          # default lazy loading: 1 query for the lots + 1 query per lot for its tests (N+1 problem)
    rows = 0
    for wo in WOS:
        for l in s.scalars(select(Lot).options(lazyload(Lot.tests)).where(Lot.WorkOrderID == wo)):
            rows += len(l.tests)
    return rows


def order_tracking_selectin(s):      # eager loading: 1 query for the lots + 1 query for ALL their tests (WHERE LotID IN (...))
    rows = 0
    for wo in WOS:
        for l in s.scalars(select(Lot).options(selectinload(Lot.tests)).where(Lot.WorkOrderID == wo)):
            rows += len(l.tests)
    return rows


def review_queue_join(s):            # review screen built from base tables: score + lot + model + in-line result (4 tables)
    q = (select(LotRiskScore).join(MLModel).options(joinedload(LotRiskScore.lot), joinedload(LotRiskScore.model))
         .where(MLModel.Status == 'ACTIVE', LotRiskScore.ActionTaken == 'EXTRA_METRO', LotRiskScore.ReviewDecision.is_(None))
         .order_by(LotRiskScore.RiskScore.desc()).limit(50))
    return len(s.scalars(q).all())


def dashboard_base_tables(s):        # dashboard KPI computed from base tables each time
    return len(s.execute(text("""SELECT l.LotID, p.ProductCode, i.PassFail, srt.YieldPct, r.RiskScore FROM ods.Lot l
        JOIN ods.Route ro ON ro.RouteID = l.RouteID JOIN ods.Product p ON p.ProductID = ro.ProductID
        JOIN ods.LotTestResult i ON i.LotID = l.LotID AND i.TestType = 'INLINE'
        LEFT JOIN ods.LotTestResult srt ON srt.LotID = l.LotID AND srt.TestType = 'WAFER_SORT'
        LEFT JOIN LATERAL (SELECT RiskScore FROM ods.LotRiskScore x WHERE x.LotID = l.LotID ORDER BY ScoredAt DESC LIMIT 1) r ON true""")).all())


def dashboard_mv(s):                 # same data from the denormalized materialized view mv_lot_review (ORM class LotReview)
    return len(s.scalars(select(LotReview)).all())


def server_ms(s, sql):
    out = s.execute(text('EXPLAIN (ANALYZE) ' + sql)).scalars().all()
    return float([l for l in out if 'Execution Time' in l][0].split(':')[1].split()[0])


DASH_JOIN = """SELECT l.LotID, p.ProductCode, i.PassFail, srt.YieldPct, r.RiskScore FROM ods.Lot l
        JOIN ods.Route ro ON ro.RouteID = l.RouteID JOIN ods.Product p ON p.ProductID = ro.ProductID
        JOIN ods.LotTestResult i ON i.LotID = l.LotID AND i.TestType = 'INLINE'
        LEFT JOIN ods.LotTestResult srt ON srt.LotID = l.LotID AND srt.TestType = 'WAFER_SORT'
        LEFT JOIN LATERAL (SELECT RiskScore FROM ods.LotRiskScore x WHERE x.LotID = l.LotID ORDER BY ScoredAt DESC LIMIT 1) r ON true"""


def insert_rowwise(s):               # one ORM object per row, flushed one by one
    from fabsight.orm import SensorReading
    rid = s.scalar(text('SELECT max(RunID) FROM ods.ProcessRun')); sids = s.scalars(text('SELECT SensorID FROM ods.Sensor LIMIT 400')).all()
    s.execute(text('DELETE FROM ods.SensorReading WHERE RunID = :r'), {'r': rid})
    for sid in sids:
        s.add(SensorReading(RunID=rid, SensorID=sid, Value=1.0)); s.flush()
    s.rollback(); return len(sids)


def insert_bulk(s):                  # ORM bulk insert: one INSERT statement with many rows (used by the simulator)
    from sqlalchemy import insert
    from fabsight.orm import SensorReading
    rid = s.scalar(text('SELECT max(RunID) FROM ods.ProcessRun')); sids = s.scalars(text('SELECT SensorID FROM ods.Sensor LIMIT 400')).all()
    s.execute(text('DELETE FROM ods.SensorReading WHERE RunID = :r'), {'r': rid})
    s.execute(insert(SensorReading), [dict(RunID=rid, SensorID=x, Value=1.0) for x in sids])
    s.rollback(); return len(sids)


print('Order tracking screen (10 work orders):')
measure('  lazy loading (N+1 queries)', order_tracking_lazy)
measure('  selectinload (eager, 2 queries per order)', order_tracking_selectin)
print('Dashboard (one row per lot), time inside PostgreSQL (EXPLAIN ANALYZE, median of 5):')
s = session()
for name, sql in [('  5-table join on base tables', DASH_JOIN), ('  materialized view mv_lot_review (denormalized)', 'SELECT * FROM ods.mv_lot_review')]:
    print(f'{name:58} {statistics.median(server_ms(s, sql) for _ in range(5)):8.2f} ms in the database')
s.close()
print('Writing 400 sensor readings (rolled back):')
measure('  row by row (add + flush per object)', insert_rowwise, reps=3)
measure('  ORM bulk insert (insert(SensorReading), list of rows)', insert_bulk, reps=3)
print('Review queue (50 riskiest unreviewed lots, joinedload + partial index ix_lotrisk_open):')
measure('  joinedload lot + model in one query', review_queue_join)

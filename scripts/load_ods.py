"""Load the ODS (PostgreSQL schema ods) from out/ods_csv using the stage-2 logical schema.
usage: python3 load_ods.py [psql connection args...]   (default: local test server)   Author: Susan Lin"""
import sys, os, csv, subprocess, tempfile
sys.path.insert(0, os.path.dirname(__file__))
from model import entities
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
CSV = os.path.join(ROOT, 'out', 'ods_csv')
PSQL = ['psql', '-v', 'ON_ERROR_STOP=1', '-q'] + (sys.argv[1:] or os.environ.get('FABSIGHT_PG', '-d fabsight').split())
ORDER = ['Fab', 'Employee', 'Customer', 'Product', 'Vendor', 'EquipmentType', 'Equipment', 'Chamber', 'Recipe', 'Route', 'RouteStep',
         'Sensor', 'DefectPattern', 'DataLakeObject', 'WorkOrder', 'Lot', 'Wafer', 'ProcessRun', 'SensorReading', 'LotTestResult',
         'WaferMap', 'Excursion', 'ExcursionLot', 'MaintenanceEvent']
ents = {e['name']: e for e in entities(2)}
tmp = tempfile.mkdtemp()
script = ['SET search_path TO ods;', 'BEGIN;']
for t in ORDER:
    cols = [c[0] for c in ents[t]['cols']]
    with open(os.path.join(CSV, f'{t}.csv')) as f:
        r = csv.DictReader(f)
        keep = [c for c in cols if c in r.fieldnames]          # columns removed by normalization are dropped here
        out = os.path.join(tmp, f'{t}.csv')
        with open(out, 'w', newline='') as g:
            w = csv.writer(g); w.writerow(keep)
            for row in r: w.writerow([row[c] for c in keep])
    notnull = [c[0] for c in ents[t]['cols'] if 'D' in c[2]]
    fnn = f", FORCE_NOT_NULL ({', '.join(notnull)})" if notnull else ''
    script.append(f"\\copy {t} ({', '.join(keep)}) FROM '{out}' WITH (FORMAT csv, HEADER true{fnn})")
script += ['COMMIT;', 'ANALYZE;']
p = subprocess.run(PSQL, input='\n'.join(script), text=True, capture_output=True)
print(p.stdout[-2000:], p.stderr[-3000:])
if p.returncode: sys.exit(p.returncode)
cnt = subprocess.run(PSQL + ['-At', '-c', 'SET search_path TO ods; ' + ' UNION ALL '.join(
    f"SELECT '{t}', count(*) FROM {t}" for t in ORDER)], text=True, capture_output=True).stdout
print(cnt)

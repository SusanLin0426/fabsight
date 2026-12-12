#!/usr/bin/env bash
# Susan Lin - CSCI-GA.2433-001 - FabSight: build the whole project from scratch (Parts II, III and IV)
# Needs: Python 3.10+, PostgreSQL 15+ (psql, createdb, dropdb on PATH). Graphviz (dot) is optional - only for pictures.
# Database: FABSIGHT_PG = psql options (default "-d fabsight"); FABSIGHT_DB_URL = SQLAlchemy URL for the app/pipeline
set -euo pipefail
cd "$(dirname "$0")"
export FABSIGHT_PG="${FABSIGHT_PG:--d fabsight}"
PSQL="psql $FABSIGHT_PG -v ON_ERROR_STOP=1 -q"
DB=$(echo "$FABSIGHT_PG" | sed -n 's/.*-d *\([^ ]*\).*/\1/p'); OPTS=$(echo "$FABSIGHT_PG" | sed 's/-d *[^ ]*//')

echo "== 1. Part II: logical schema (DDL, DBML, ER diagram)";        python3 scripts/gen.py 2 out/p2 lin_semi_p2
echo "== 2. data lake (external zone + FabSight operations) and ODS load files"; python3 scripts/build_lake.py
echo "== 3. create database $DB and the ods schema"
dropdb $OPTS --if-exists "$DB"; createdb $OPTS "$DB"
$PSQL -f out/p2/lin_semi_p2_schema.sql
echo "== 4. load the ODS";                                            python3 scripts/load_ods.py
echo "== 5. Part II checks + SPC limits (SensorSpec)";                psql $FABSIGHT_PG -f sql/lin_p2_queries.sql > out/p2_query_results.txt
echo "== 6. Part III: query times before physical design";            python3 scripts/bench_p3.py before > /dev/null
echo "== 7. Part III: physical design";                               $PSQL -f sql/lin_p3_physical.sql
echo "== 8. Part III: query times after";                             python3 scripts/bench_p3.py after
echo "== 9. Part IV: schema additions (model registry, pipeline log, audit log, review view)"; $PSQL -f sql/lin_p4_schema.sql > /dev/null
echo "== 10. Part IV: first models (v1) from external data + label/score the history"; python3 -m fabsight.pipeline bootstrap
echo "== 11. diagrams";                                               python3 scripts/diagrams_p4.py
echo "DONE - next: python3 -m fabsight.pipeline run   and   streamlit run app/streamlit_app.py"

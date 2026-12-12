# FabSight – a data platform for a memory-chip fab

**Susan (Shu-Yen) Lin · NYU CSCI-GA.2433-001 Database Systems · Fall 2026 · Prof. Jean-Claude Franchitti**

FabSight helps engineers of a (teaching) memory-chip factory find out quickly why lots of wafers fail, and helps sales quote
prices that reflect the real yield. It combines an operational database (ODS, PostgreSQL), a data lake, three machine-learning
models and a workflow application. This repository holds the final version of all four project parts.

| Part | What | Where |
|---|---|---|
| I | Course modeling exercise (insurance example, not part of FabSight) – see note | `part1/README.md` |
| Proposal | FabSight idea | `docs/susan_lin_proposal.docx` |
| II | Data lake + optimized logical schema (27 tables) | `scripts/model.py`, `scripts/gen.py` → `out/p2/lin_semi_p2_schema.sql`, `scripts/build_lake.py`, `sql/lin_p2_queries.sql`, `docs/lin_p2_report.docx` |
| III | Physical design, use cases, ML, cloud | `sql/lin_p3_physical.sql`, `scripts/bench_p3.py`, `sql/lin_p3_bigquery.sql`, `archive/part3/ml_p3.py`, `docs/lin_p3_report.docx` |
| IV | End-to-end application + data-driven module | `sql/lin_p4_schema.sql`, `fabsight/` (ORM, pipeline, ML), `app/streamlit_app.py`, `tools/`, `sql/lin_p4_bigquery.sql` |

## Architecture in one picture

```
 MES / FDC ─────────────────────────────► ODS (PostgreSQL) ◄──── Streamlit app (SQLAlchemy ORM)
 Prober files, CMMS notes ─► lake/landing ─► pipeline ─┤             quotes → orders, lot review,
 SECOM, WM-811K ──────────► lake/raw/external          │             wafer-map review, model approval
                                                        ├─► quality checks → quarantine/
                                                        ├─► raw / curated copies + catalog (DataLakeObject)
                                                        ├─► score with ACTIVE models → write back to ODS
                                                        └─► retrain rules → candidate → promote if better
```

**Data rule:** the ODS holds only FabSight's own operational records (produced by `scripts/build_lake.py` and
`tools/simulate_new_data.py`, fixed seeds). Public real-world data – **UCI SECOM** and **WM-811K** – stays in the lake's
external zone and is used only to train models.

## Setup (macOS)

1. PostgreSQL: install [Postgres.app](https://postgresapp.com), click *Initialize*, then
   `echo 'export PATH="/Applications/Postgres.app/Contents/Versions/latest/bin:$PATH"' >> ~/.zshrc` and open a new terminal.
2. Python packages (inside the project folder):
   ```
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Optional: Graphviz (`brew install graphviz`) only redraws the diagrams.
4. WM-811K: the repository already contains `data/wm811k/wm811k_32.npz` (50,519 labeled maps, 32×32). To rebuild it from the
   original `LSWMD.pkl` (2.1 GB, Kaggle): `python3 tools/prep_wm811k.py LSWMD.pkl data/wm811k`.

Database settings (defaults work with Postgres.app):
`FABSIGHT_PG="-d fabsight"` (psql options) and `FABSIGHT_DB_URL="postgresql+psycopg:///fabsight"` (SQLAlchemy URL).

## Run

```
./run_all.sh                                    # build everything: schema, lake, ODS, Part III design, Part IV tables, models v1  (~2 min)
python3 -m fabsight.pipeline run                # one pipeline run (first run retrains A and C on FabSight data)
streamlit run app/streamlit_app.py              # the application, http://localhost:8501
```

Demo of new data arriving and the model being retrained:
```
python3 tools/simulate_new_data.py --lots 60 --notes 20 --bad 3 --fault   # new lots + files (3 broken on purpose)
python3 -m fabsight.pipeline run                                           # ingest, reject the bad files, score, retrain
python3 tools/simulate_new_data.py --lots 0 --notes 0 --bad 0 --review 200 # engineers confirm 200 model labels
python3 -m fabsight.pipeline run                                           # rule met -> new Model A version
python3 -m fabsight.pipeline status                                        # model registry + last runs
python3 tools/bench_orm.py                                                 # query optimization measurements
python3 -m fabsight.pipeline watch 60                                      # run every 60 s (hourly in production)
```

Google Cloud: `python3 tools/export_for_gcp.py`, upload `gcp_upload/` to `gs://fabsight-lake-susan`, run `sql/lin_p4_bigquery.sql`.

## Main files

| File | Content |
|---|---|
| `fabsight/orm.py` | SQLAlchemy mapping of the ODS tables and materialized views |
| `fabsight/pipeline.py` | data-driven module: ingest → quality → curate → score → refresh → retrain/promote, run log |
| `fabsight/ml.py` | Model A (random forest, wafer maps), B (TF-IDF + K-means, repair notes), C (isolation forest, sensors) |
| `fabsight/sim.py` | wafer-map generator for FabSight's prober |
| `app/streamlit_app.py` | workflow application (6 pages) |
| `sql/lin_p4_schema.sql` | model registry columns, review columns, PipelineRun/Event, AuditLog, mv_lot_review |
| `tools/simulate_new_data.py` | plays MES/FDC, prober, CMMS and engineers for the demo |
| `tools/bench_orm.py` | lazy vs. eager loading, base tables vs. materialized view, row-by-row vs. bulk insert |

## Data sources
* UCI SECOM data set – archive.ics.uci.edu/dataset/179/secom (CC BY 4.0)
* WM-811K wafer maps – M.-J. Wu, J.-S. R. Jang, J.-L. Chen, *Wafer Map Failure Pattern Recognition and Similarity Ranking for
  Large-Scale Data Sets*, IEEE Trans. Semiconductor Manufacturing 28(1), 2015

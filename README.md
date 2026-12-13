# FabSight – a data platform for a memory-chip fab

**Susan Lin · NYU CSCI-GA.2433-001 Database Systems · Fall 2026 · Prof. Jean-Claude Franchitti**

FabSight helps engineers of a memory-chip factory find out quickly why lots of wafers fail, and helps sales quote
prices that reflect the real yield. It combines an operational database (ODS, PostgreSQL), a data lake, three machine-learning
models and a workflow application. This repository holds the final version of all four project parts.

| Part | What | Where |
|---|---|---|
| Proposal | FabSight idea | `docs/susan_lin_proposal.docx` |
| I | Conceptual ER model (22 entities) – diagram, DBML, DDL | `part1/` |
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

![Final reference architecture](docs/images/architecture.png)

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
4. WM-811K: the repository already contains `data/wm811k/wm811k_32.npz` – all 25,519 maps with a defect pattern plus a random
   25,000 of the 147,431 "none" maps (class balance), resized to 32×32. The original `LSWMD.pkl` (2.1 GB, Kaggle) is too large
   for GitHub; rebuild the file with `python3 tools/prep_wm811k.py LSWMD.pkl data/wm811k` (fixed seed, same result).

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

## Screenshots (run on my Mac)

### Build and data pipeline
`./run_all.sh` builds everything and trains the first model versions on the external data:

![run_all.sh](docs/images/terminal_build.png)

First scheduled run – Models A and C are re-trained on FabSight's own data and replace v1 automatically:

![retraining](docs/images/terminal_retrain.png)

New data arrives – three broken files are rejected by the quality checks, new lots are scored, Model B is re-trained:

![quality checks](docs/images/terminal_quality_checks.png)

After engineers confirm 200 more wafer maps, Model A v3 is promoted (macro F1 0.604 → 0.776 → 0.919):

![model registry status](docs/images/terminal_status.png)

<img src="docs/images/pipeline.png" alt="pipeline activity diagram" width="520">

### Application (Streamlit + SQLAlchemy ORM)
| | |
|---|---|
| **Dashboard** – KPIs and weekly charts from materialized views ![dashboard](docs/images/app_dashboard.png) | **Data-driven pricing** – recent yield and Model C flags set the price ![pricing](docs/images/app_quote_pricing.png) |
| **Order tracking** – the work order created from the quote and its lots ![orders](docs/images/app_order_tracking.png) | **Lot risk review** – the model advises, the engineer decides ![lot review](docs/images/app_lot_review.png) |
| **Wafer-map review** – engineers correct low-confidence labels (feeds re-training) ![wafer review](docs/images/app_wafer_review.png) | **Model registry** – versions, metrics, re-training rules ![registry](docs/images/app_model_registry.png) |

Audit log – who did what in the quote-to-order workflow:

![audit log](docs/images/app_audit_quotes.png)

### Query optimization (`tools/bench_orm.py`)
![ORM benchmark](docs/images/terminal_bench_orm.png)

### Google Cloud (Cloud Storage, BigQuery, BigQuery ML)
| | |
|---|---|
| Data-lake bucket ![bucket](docs/images/gcp_bucket.png) | K-means model trained in BigQuery ML ![bqml](docs/images/gcp_bqml_model.png) |

Cloud model vs. local Model C on the same lots – lots flagged by both fail 33.3% of the time, lots flagged by neither 10.3%:

![comparison](docs/images/gcp_compare.png)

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

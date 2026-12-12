-- FabSight - Project Part IV - Big Data analytics on Google Cloud (BigQuery + BigQuery ML)
-- Author: Susan Lin, CSCI-GA.2433-001
-- Before: python3 tools/export_for_gcp.py, then upload the folders of gcp_upload/ (analytics/, curated/) to gs://fabsight-lake-susan
-- Run one block at a time in the BigQuery console (project "My First Project").

-- 0. Dataset
CREATE SCHEMA IF NOT EXISTS fabsight OPTIONS (location = 'US');

-- 1. Load the analytics tables from the data lake bucket (schema detected from the CSV header)
LOAD DATA OVERWRITE fabsight.lot_features FROM FILES (format = 'CSV', skip_leading_rows = 1,
  uris = ['gs://fabsight-lake-susan/analytics/lot_features.csv.gz']);
LOAD DATA OVERWRITE fabsight.lot_summary FROM FILES (format = 'CSV', skip_leading_rows = 1,
  uris = ['gs://fabsight-lake-susan/analytics/lot_summary.csv']);
LOAD DATA OVERWRITE fabsight.process_run_raw FROM FILES (format = 'CSV', skip_leading_rows = 1,
  uris = ['gs://fabsight-lake-susan/analytics/process_run.csv']);
LOAD DATA OVERWRITE fabsight.lot_risk_local FROM FILES (format = 'CSV', skip_leading_rows = 1,
  uris = ['gs://fabsight-lake-susan/analytics/lot_risk_local.csv']);

-- 2. External table: query the curated sensor files where they are (no copy into BigQuery)
CREATE OR REPLACE EXTERNAL TABLE fabsight.ext_sensor_reading (RunID INT64, SensorID INT64, Value FLOAT64)
OPTIONS (format = 'CSV', skip_leading_rows = 1, compression = 'GZIP',
         uris = ['gs://fabsight-lake-susan/curated/sensor_reading/*.csv.gz']);
SELECT COUNT(*) AS readings, COUNT(DISTINCT RunID) AS runs FROM fabsight.ext_sensor_reading;

-- 3. Physical design in BigQuery: partition by day, cluster by tool (most common filters)
CREATE OR REPLACE TABLE fabsight.process_run
PARTITION BY DATE(trackintime) CLUSTER BY equipmentcode, chambercode AS
SELECT * FROM fabsight.process_run_raw;
-- tool history for one week: compare "Bytes processed" with the same query on process_run_raw
SELECT runid, lotid, stepname, trackintime FROM fabsight.process_run
WHERE equipmentcode = 'ETCH-02' AND trackintime BETWEEN '2026-08-12' AND '2026-08-20';

-- 4. Weekly yield report (source of a Looker Studio chart)
SELECT DATE_TRUNC(DATE(testtime), WEEK) AS week, productcode, COUNT(*) AS lots,
       ROUND(100 * AVG(inlinefail), 2) AS fail_pct, ROUND(AVG(sortyieldpct), 2) AS avg_yield
FROM fabsight.lot_summary GROUP BY 1, 2 ORDER BY 1, 2;

-- 5. BigQuery ML: unusual-lot model trained in the cloud on FabSight's older lots (same idea as Model C)
CREATE OR REPLACE MODEL fabsight.abnormal_lot_kmeans
OPTIONS (model_type = 'KMEANS', num_clusters = 4, standardize_features = TRUE) AS
SELECT * EXCEPT (lotid, testtime, product, fail)
FROM fabsight.lot_features WHERE testtime < '2026-09-20';

-- 6. Flag the 10% most unusual of the newer lots
CREATE OR REPLACE TABLE fabsight.lot_anomaly AS
SELECT lotid, testtime, product, fail, is_anomaly, normalized_distance
FROM ML.DETECT_ANOMALIES(MODEL fabsight.abnormal_lot_kmeans, STRUCT(0.10 AS contamination),
     (SELECT * FROM fabsight.lot_features WHERE testtime >= '2026-09-20'));

-- 7. Business check: do flagged lots fail more often?
SELECT is_anomaly, COUNT(*) AS lots, ROUND(100 * AVG(fail), 1) AS fail_pct
FROM fabsight.lot_anomaly GROUP BY 1;

-- 8. Cloud model vs. the local model C (Isolation Forest, written back to the ODS): how often do they agree?
SELECT a.is_anomaly AS bigquery_flag, CAST(r.flagged AS BOOL) AS local_model_c_flag, COUNT(*) AS lots, ROUND(100 * AVG(a.fail), 1) AS fail_pct
FROM fabsight.lot_anomaly a JOIN fabsight.lot_risk_local r ON r.lotid = a.lotid
GROUP BY 1, 2 ORDER BY 1, 2;

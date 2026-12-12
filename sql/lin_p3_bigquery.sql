-- FabSight - Project Part III - Big Data analytics on Google Cloud (BigQuery + BigQuery ML)
-- Author: Susan Lin, CSCI-GA.2433-001
-- Bucket: gs://fabsight-lake-susan   (change this name everywhere if your bucket name is different)
-- Dataset: fabsight. Tables loaded from the bucket first: process_run_raw, lot_summary, lot_features.
-- Run one block at a time in the BigQuery console.

-- 1. External table: read the sensor files straight from the data lake (no copy into BigQuery)
CREATE OR REPLACE EXTERNAL TABLE fabsight.ext_sensor_reading (RunID INT64, SensorID INT64, Value FLOAT64)
OPTIONS (format = 'CSV', skip_leading_rows = 1, compression = 'GZIP',
         uris = ['gs://fabsight-lake-susan/curated/sensor_reading/*.csv.gz']);

SELECT COUNT(*) AS readings, COUNT(DISTINCT RunID) AS runs FROM fabsight.ext_sensor_reading;

-- 2. Physical design in BigQuery: partition by day, cluster by tool (the most common filters)
CREATE OR REPLACE TABLE fabsight.process_run
PARTITION BY DATE(trackintime)
CLUSTER BY equipmentcode, chambercode AS
SELECT * FROM fabsight.process_run_raw;

-- tool history for one week: compare "Bytes processed" with the same query on process_run_raw
SELECT runid, lotid, stepname, trackintime
FROM fabsight.process_run
WHERE equipmentcode = 'ETCH-01' AND trackintime BETWEEN '2026-09-01' AND '2026-09-08';

-- 3. Streaming target: Pub/Sub -> Dataflow template "Pub/Sub to BigQuery" writes each sensor message here
CREATE TABLE IF NOT EXISTS fabsight.sensor_stream (EventTime TIMESTAMP, EquipmentID INT64, SensorID INT64, Value FLOAT64)
PARTITION BY DATE(EventTime) CLUSTER BY EquipmentID;

-- 4. Materialized view on the stream, kept up to date by BigQuery
CREATE MATERIALIZED VIEW IF NOT EXISTS fabsight.mv_tool_hourly AS
SELECT EquipmentID, TIMESTAMP_TRUNC(EventTime, HOUR) AS Hour, SensorID, AVG(Value) AS AvgValue, COUNT(*) AS N
FROM fabsight.sensor_stream GROUP BY 1, 2, 3;

-- 5. Weekly yield report (source for the Looker Studio chart)
SELECT DATE_TRUNC(DATE(testtime), WEEK) AS week, productcode, COUNT(*) AS lots,
       ROUND(100 * AVG(inlinefail), 2) AS fail_pct, ROUND(AVG(sortyieldpct), 2) AS avg_yield
FROM fabsight.lot_summary GROUP BY 1, 2 ORDER BY 1, 2;

-- 6. BigQuery ML: unusual-lot model (same idea as Model C), trained on lots before September
CREATE OR REPLACE MODEL fabsight.abnormal_lot_kmeans
OPTIONS (model_type = 'KMEANS', num_clusters = 4, standardize_features = TRUE) AS
SELECT * EXCEPT (lotid, lotcode, testtime, fail)
FROM fabsight.lot_features WHERE testtime < '2026-09-01';

-- 7. Flag the 10% most unusual lots from September on
CREATE OR REPLACE TABLE fabsight.lot_anomaly AS
SELECT lotid, testtime, fail, is_anomaly, normalized_distance
FROM ML.DETECT_ANOMALIES(MODEL fabsight.abnormal_lot_kmeans, STRUCT(0.10 AS contamination),
     (SELECT * FROM fabsight.lot_features WHERE testtime >= '2026-09-01'));

-- 8. Did the flagged lots fail more often? (real pass/fail result)
SELECT is_anomaly, COUNT(*) AS lots, ROUND(100 * AVG(fail), 1) AS fail_pct
FROM fabsight.lot_anomaly GROUP BY 1;

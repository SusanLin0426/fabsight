-- Susan Lin - CSCI-GA.2433-001 - FabSight demo queries (run in psql:  \i sql/demo_queries.sql  or paste one by one)
SET search_path TO ods;
\pset border 2

-- ===== Part II: logical schema =====
-- D1. all tables in the ODS (27 + Quote after Part III)
\dt

-- D2. normalization: a lot's product comes from its route (Lot -> Route -> Product)
SELECT l.LotCode, r.RouteCode, r.RouteVersion, p.ProductCode
FROM Lot l JOIN Route r USING (RouteID) JOIN Product p USING (ProductID) ORDER BY l.LotID LIMIT 5;

-- D3. data-lake catalog: what is in the lake
SELECT Zone, DataDomain, FileFormat, count(*) AS files, round(sum(SizeBytes)/1e6, 1) AS mb
FROM DataLakeObject GROUP BY 1, 2, 3 ORDER BY 1, 2;

-- D4. hybrid link: wafer -> wafer map row -> image file in the lake
SELECT w.ScribeID, m.PatternCode, o.ObjectURI
FROM WaferMap m JOIN Wafer w USING (WaferID) JOIN DataLakeObject o ON o.ObjectID = m.ImageObjectID
WHERE m.PatternCode = 'Scratch' LIMIT 3;

-- D5. constraint test: this INSERT must be rejected (two catalog rows for the same file)
INSERT INTO DataLakeObject (ObjectID, ObjectURI, Zone, DataDomain, FileFormat, SourceSystem, SizeBytes, Checksum, IngestedAt, ContainsPII, RetentionClass)
SELECT 99999999, ObjectURI, Zone, DataDomain, FileFormat, SourceSystem, SizeBytes, Checksum, IngestedAt, ContainsPII, RetentionClass
FROM DataLakeObject WHERE ObjectID = 1;

-- ===== Part III: physical design =====
-- D6. partitions of the biggest table
SELECT 'sensorreading_r1' AS partition, count(*) AS rows FROM sensorreading_r1 UNION ALL
SELECT 'sensorreading_r2', count(*) FROM sensorreading_r2 UNION ALL
SELECT 'sensorreading_r3', count(*) FROM sensorreading_r3 UNION ALL
SELECT 'sensorreading_r4', count(*) FROM sensorreading_r4 UNION ALL
SELECT 'sensorreading_rx (default)', count(*) FROM sensorreading_rx;

-- D7. partition pruning: only one partition is read
EXPLAIN SELECT SensorID, avg(Value) FROM SensorReading WHERE RunID BETWEEN 11000 AND 16499 GROUP BY SensorID;

-- D8. materialized view (dashboard summary, < 1 ms)
\timing on
SELECT * FROM mv_weekly_quality ORDER BY WeekStart LIMIT 8;
\timing off

-- ===== Part III: machine learning results written back to the ODS =====
-- D9. models registered with a link to their training data in the lake
SELECT m.ModelID, m.ModelName, m.Algorithm, o.ObjectURI AS training_data
FROM MLModel m JOIN DataLakeObject o ON o.ObjectID = m.TrainingDataObjectID;

-- D10. Model A labels written back to wafer maps
SELECT LabelSource, count(*) AS maps, round(avg(LabelConfidence), 3) AS avg_conf FROM WaferMap GROUP BY 1;

-- D11. Model C: unusual lots flagged for extra measurement, with the sensors behind the score
SELECT l.LotCode, z.RiskScore, z.TopSensors, z.ActionTaken, t.PassFail AS real_result
FROM LotRiskScore z JOIN Lot l USING (LotID)
JOIN LotTestResult t ON t.LotID = z.LotID AND t.TestType = 'INLINE'
WHERE z.ActionTaken = 'EXTRA_METRO' ORDER BY z.RiskScore DESC LIMIT 8;

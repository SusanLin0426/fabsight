-- FabSight Part II - checks of the logical schema and the hybrid (structured + unstructured) links
-- Author: Susan Lin, CSCI-GA.2433-001.  Run on the loaded ODS (PostgreSQL).
SET search_path TO ods;

-- Q1  Hybrid link: wafer -> wafer map row -> raw matrix file and rendered image in the lake
SELECT w.ScribeID, m.PatternCode, m.LabelSource, raw.ObjectURI AS raw_npy, img.ObjectURI AS image_png
FROM WaferMap m JOIN Wafer w USING (WaferID)
JOIN DataLakeObject raw ON raw.ObjectID = m.RawObjectID
JOIN DataLakeObject img ON img.ObjectID = m.ImageObjectID
WHERE m.PatternCode = 'Scratch' ORDER BY w.ScribeID LIMIT 3;

-- Q2  Hybrid link: excursion -> repair on the suspect tool -> technician log document (contains PII)
SELECT x.ExcursionCode, e.EquipmentCode, me.EventType, me.StartTime, o.ObjectURI, o.ContainsPII
FROM Excursion x JOIN MaintenanceEvent me ON me.ExcursionID = x.ExcursionID
JOIN Equipment e ON e.EquipmentID = me.EquipmentID JOIN DataLakeObject o ON o.ObjectID = me.LogObjectID
ORDER BY x.ExcursionCode LIMIT 5;

-- Q3  Lineage: every curated / consumption file and the raw file it was made from
SELECT c.Zone, c.DataDomain, count(*) AS files, min(p.ObjectURI) AS example_source
FROM DataLakeObject c JOIN DataLakeObject p ON p.ObjectID = c.DerivedFromObjectID
GROUP BY 1, 2 ORDER BY 1, 2;

-- Q4  Catalog summary (what is in the lake)
SELECT Zone, DataDomain, FileFormat, count(*) AS files, round(sum(SizeBytes) / 1e6, 2) AS mb,
       bool_or(ContainsPII) AS has_pii, min(RetentionClass) AS retention
FROM DataLakeObject GROUP BY 1, 2, 3 ORDER BY 1, 2;

-- Q5  Governance: files analysts must NOT read (PII) - used to build IAM rules
SELECT count(*) AS pii_files, min(ObjectURI) AS example FROM DataLakeObject WHERE ContainsPII;

-- Q6  Normalization: product of a lot comes from its route (Lot.ProductID was removed, step O2)
SELECT l.LotCode, r.RouteCode, r.RouteVersion, p.ProductCode
FROM Lot l JOIN Route r USING (RouteID) JOIN Product p USING (ProductID) ORDER BY l.LotID LIMIT 3;

-- Q7  Normalization: vendor of a tool through EquipmentType -> Vendor (step O6)
SELECT e.EquipmentCode, t.EquipTypeCode, v.VendorName, v.Country
FROM Equipment e JOIN EquipmentType t USING (EquipTypeCode) JOIN Vendor v USING (VendorID) ORDER BY 1 LIMIT 5;

-- Q8  Long sensor table (step O9): readings per run and missing values not stored
SELECT count(*) AS readings, count(DISTINCT RunID) AS monitored_runs,
       round(count(*)::numeric / count(DISTINCT RunID), 1) AS avg_readings_per_run,
       round(100 - 100.0 * count(*) / (count(DISTINCT RunID) * 98.33), 1) AS approx_missing_pct
FROM SensorReading;

-- Q9  Insight feedback (step O11): SPC limits computed from the July baseline and stored in SensorSpec
DELETE FROM SensorSpec;
INSERT INTO SensorSpec (SensorID, RecipeID, LCL, Target, UCL, ComputedFrom, ComputedTo)
SELECT sr.SensorID, r.RecipeID, avg(Value) - 3 * stddev_samp(Value), avg(Value), avg(Value) + 3 * stddev_samp(Value), '2026-07-01', '2026-07-31'
FROM SensorReading sr JOIN ProcessRun r USING (RunID)
WHERE r.TrackInTime < '2026-08-01' GROUP BY 1, 2 HAVING count(*) >= 10 AND stddev_samp(Value) > 0;
SELECT count(*) AS spc_limits FROM SensorSpec;

-- Q10 Using the feedback: readings after July that are outside their limits (flag in real time)
SELECT count(*) AS readings_checked, sum(CASE WHEN v.Value < s.LCL OR v.Value > s.UCL THEN 1 ELSE 0 END) AS out_of_control
FROM SensorReading v JOIN ProcessRun r USING (RunID) JOIN SensorSpec s ON s.SensorID = v.SensorID AND s.RecipeID = r.RecipeID
WHERE r.TrackInTime >= '2026-08-01';

-- ===== Negative tests: each statement must FAIL (run one at a time) =====
-- N1 wafer map that points to a file not in the catalog       -> fk_wafermap_4
-- UPDATE WaferMap SET ImageObjectID = 99999999 WHERE WaferMapID = 1;
-- N2 catalog row in an unknown zone                            -> ck_datalakeobject_1
-- UPDATE DataLakeObject SET Zone = 'SWAMP' WHERE ObjectID = 1;
-- N3 two catalog rows for the same file                        -> ak_datalakeobject
-- INSERT INTO DataLakeObject (ObjectID, ObjectURI, Zone, DataDomain, FileFormat, SourceSystem, SizeBytes, Checksum, IngestedAt, ContainsPII, RetentionClass)
--   SELECT 99999999, ObjectURI, Zone, DataDomain, FileFormat, SourceSystem, SizeBytes, Checksum, IngestedAt, ContainsPII, RetentionClass FROM DataLakeObject WHERE ObjectID = 1;
-- N4 process run on a chamber that the tool does not have      -> fk_processrun_4
-- UPDATE ProcessRun SET ChamberCode = 'Z' WHERE RunID = (SELECT min(RunID) FROM ProcessRun WHERE ChamberCode IS NOT NULL);
-- N5 classifier confidence above 1                             -> ck_wafermap_3
-- UPDATE WaferMap SET LabelConfidence = 1.5 WHERE WaferMapID = 1;

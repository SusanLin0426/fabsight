-- FabSight - Project Part III - Physical database design (PostgreSQL 16 / Google Cloud SQL for PostgreSQL)
-- Author: Susan Lin, CSCI-GA.2433-001
-- Runs on top of the Part II logical schema (schema ods). Re-runnable.
SET search_path TO ods;

-- =====================================================================
-- P1. PARTITIONING: SensorReading (largest table, ~90% of all rows)
--     RANGE on RunID. RunIDs are given in lot order, so each range holds about one month of runs.
--     Benefits: old ranges can be detached / archived in one step (retention), VACUUM and index
--     rebuilds work on one small partition at a time, and queries on a RunID range skip other partitions.
-- =====================================================================
DROP TABLE IF EXISTS SensorReading_new CASCADE;
CREATE TABLE SensorReading_new (
    RunID     BIGINT NOT NULL,
    SensorID  INTEGER NOT NULL,
    Value     DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_sensorreading_p PRIMARY KEY (RunID, SensorID)
) PARTITION BY RANGE (RunID);
CREATE TABLE SensorReading_r1 PARTITION OF SensorReading_new FOR VALUES FROM (MINVALUE) TO (5500);
CREATE TABLE SensorReading_r2 PARTITION OF SensorReading_new FOR VALUES FROM (5500) TO (11000);
CREATE TABLE SensorReading_r3 PARTITION OF SensorReading_new FOR VALUES FROM (11000) TO (16500);
CREATE TABLE SensorReading_r4 PARTITION OF SensorReading_new FOR VALUES FROM (16500) TO (22000);
CREATE TABLE SensorReading_rx PARTITION OF SensorReading_new DEFAULT;          -- new data lands here until the next range is added
INSERT INTO SensorReading_new SELECT RunID, SensorID, Value FROM SensorReading;
DROP TABLE SensorReading CASCADE;                                              -- also drops its old FKs/indexes
ALTER TABLE SensorReading_new RENAME TO SensorReading;
ALTER TABLE SensorReading ADD CONSTRAINT fk_sensorreading_1 FOREIGN KEY (RunID) REFERENCES ProcessRun (RunID);
ALTER TABLE SensorReading ADD CONSTRAINT fk_sensorreading_2 FOREIGN KEY (SensorID) REFERENCES Sensor (SensorID);
CREATE INDEX ix_sensorreading_sensor ON SensorReading (SensorID);              -- created on every partition

-- =====================================================================
-- P2. INDEXING (beyond the FK indexes of Part II)
-- =====================================================================
-- Remove a redundant index: (EquipmentID) is already the first column of ix_processrun_equip_time
DROP INDEX IF EXISTS ix_processrun_equipmentid;
-- BRIN index: tiny index for time ranges on a table that is inserted in time order
CREATE INDEX IF NOT EXISTS ix_processrun_trackin_brin ON ProcessRun USING BRIN (TrackInTime);
-- Partial indexes: only the rows engineers search for
CREATE INDEX IF NOT EXISTS ix_lottest_fail ON LotTestResult (TestTime) WHERE PassFail = 'FAIL';
CREATE INDEX IF NOT EXISTS ix_wafermap_pattern ON WaferMap (PatternCode) WHERE PatternCode IS NOT NULL AND PatternCode <> 'none';
-- Covering index: lot -> its runs without reading the table (index-only scan)
CREATE INDEX IF NOT EXISTS ix_processrun_lot_cover ON ProcessRun (LotID) INCLUDE (StepSeq, EquipmentID, ChamberCode, RecipeID, TrackInTime);
-- Composite index: catalog search by domain and zone (e.g. all curated wafer-map files)
CREATE INDEX IF NOT EXISTS ix_lake_domain_zone ON DataLakeObject (DataDomain, Zone);

-- =====================================================================
-- P3. CLUSTERING: store ProcessRun rows of the same tool next to each other, in time order.
--     "Tool history" is the most common engineering query (what did tool X run last week?).
-- =====================================================================
CLUSTER ProcessRun USING ix_processrun_equip_time;

-- =====================================================================
-- P4. SELECTIVE MATERIALIZATION: only the heavy, often-read summaries
-- =====================================================================
DROP MATERIALIZED VIEW IF EXISTS mv_lot_summary, mv_weekly_quality, mv_tool_step_fail;
-- one row per lot: product, result, yield, number of patterned wafers (dashboard + quote pricing)
CREATE MATERIALIZED VIEW mv_lot_summary AS
SELECT l.LotID, l.LotCode, p.ProductCode, l.LotType, w.CustomerID,
       i.TestTime, (i.PassFail = 'FAIL') AS InlineFail, s.YieldPct AS SortYieldPct,
       (SELECT count(*) FROM WaferMap m JOIN Wafer wf USING (WaferID)
         WHERE wf.LotID = l.LotID AND m.PatternCode IS NOT NULL AND m.PatternCode <> 'none') AS PatternedWafers
FROM Lot l JOIN Route r USING (RouteID) JOIN Product p USING (ProductID)
JOIN LotTestResult i ON i.LotID = l.LotID AND i.TestType = 'INLINE'
LEFT JOIN LotTestResult s ON s.LotID = l.LotID AND s.TestType = 'WAFER_SORT'
LEFT JOIN WorkOrder w ON w.WorkOrderID = l.WorkOrderID;
CREATE UNIQUE INDEX ON mv_lot_summary (LotID);                                 -- allows REFRESH ... CONCURRENTLY

CREATE MATERIALIZED VIEW mv_weekly_quality AS
SELECT date_trunc('week', TestTime)::date AS WeekStart, ProductCode, count(*) AS Lots,
       sum(InlineFail::int) AS FailLots, round(100.0 * avg(InlineFail::int), 2) AS FailPct, round(avg(SortYieldPct), 2) AS AvgYield
FROM mv_lot_summary GROUP BY 1, 2;
CREATE UNIQUE INDEX ON mv_weekly_quality (WeekStart, ProductCode);

CREATE MATERIALIZED VIEW mv_tool_step_fail AS
SELECT rs.StepName, e.EquipmentCode, r.ChamberCode, count(*) AS Runs, sum(ms.InlineFail::int) AS FailLots,
       round(100.0 * avg(ms.InlineFail::int), 2) AS FailPct
FROM ProcessRun r JOIN RouteStep rs ON rs.RouteID = r.RouteID AND rs.StepSeq = r.StepSeq
JOIN Equipment e ON e.EquipmentID = r.EquipmentID JOIN mv_lot_summary ms ON ms.LotID = r.LotID
WHERE rs.IsMonitored GROUP BY 1, 2, 3;
CREATE UNIQUE INDEX ON mv_tool_step_fail (StepName, EquipmentCode, ChamberCode);

-- refresh plan (Cloud Scheduler or cron, every hour):
--   REFRESH MATERIALIZED VIEW CONCURRENTLY mv_lot_summary;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY mv_weekly_quality;
--   REFRESH MATERIALIZED VIEW CONCURRENTLY mv_tool_step_fail;

-- =====================================================================
-- P5. STORAGE SETTINGS
-- =====================================================================
ALTER TABLE ProcessRun SET (fillfactor = 90);          -- room for TrackOutTime updates without moving rows
ANALYZE;

-- =====================================================================
-- P6. TABLES FOR THE QUOTE-TO-ORDER APPLICATION (use cases UC1-UC7)
-- =====================================================================
CREATE TABLE IF NOT EXISTS Quote (
    QuoteID           INTEGER       NOT NULL,
    QuoteNumber       VARCHAR(20)   NOT NULL,
    CustomerID        INTEGER       NOT NULL REFERENCES Customer (CustomerID),
    ProductID         INTEGER       NOT NULL REFERENCES Product (ProductID),
    WaferQty          INTEGER       NOT NULL,
    RequestedDueDate  DATE          NOT NULL,
    ProposedDueDate   DATE,                                 -- set by planning when capacity is short
    ExpectedYieldPct  NUMERIC(5,2),                         -- read from mv_weekly_quality (UC2)
    PricePerWafer     NUMERIC(10,2),                        -- UC3
    Status            VARCHAR(10)   NOT NULL DEFAULT 'REQUESTED',
    ApprovedBy        INTEGER       REFERENCES Employee (EmployeeID),   -- UC4
    ValidUntil        DATE,
    CreatedAt         TIMESTAMP     NOT NULL DEFAULT now(),
    CONSTRAINT pk_quote PRIMARY KEY (QuoteID),
    CONSTRAINT ak_quote UNIQUE (QuoteNumber),
    CONSTRAINT ck_quote_1 CHECK (WaferQty > 0),
    CONSTRAINT ck_quote_2 CHECK (Status IN ('REQUESTED','PRICED','SENT','ACCEPTED','REJECTED','EXPIRED'))
);
CREATE INDEX IF NOT EXISTS ix_quote_customer_status ON Quote (CustomerID, Status);
ALTER TABLE WorkOrder ADD COLUMN IF NOT EXISTS QuoteID INTEGER REFERENCES Quote (QuoteID);   -- UC5: accepted quote becomes an order
ANALYZE;

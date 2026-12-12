-- FabSight - Project Part IV - schema additions for the end-to-end application and the data pipeline
-- Author: Susan Lin, CSCI-GA.2433-001
-- Runs after lin_p3_physical.sql. Re-runnable.
SET search_path TO ods;

-- =====================================================================
-- A. MODEL REGISTRY: versions, status and lineage (champion / challenger)
-- =====================================================================
ALTER TABLE MLModel DROP CONSTRAINT IF EXISTS ck_mlmodel_1;
ALTER TABLE MLModel ADD CONSTRAINT ck_mlmodel_1 CHECK (Purpose IN ('LOT_FAIL_RISK', 'MAP_PATTERN', 'NOTE_TOPIC'));
ALTER TABLE MLModel ADD COLUMN IF NOT EXISTS Status VARCHAR(10) NOT NULL DEFAULT 'CANDIDATE';
ALTER TABLE MLModel ADD COLUMN IF NOT EXISTS ParentModelID INTEGER REFERENCES MLModel (ModelID);        -- version it was retrained from
ALTER TABLE MLModel ADD COLUMN IF NOT EXISTS ArtifactObjectID BIGINT REFERENCES DataLakeObject (ObjectID); -- the saved model file in the lake
ALTER TABLE MLModel ADD COLUMN IF NOT EXISTS TrainReason VARCHAR(120);                                  -- why it was (re)trained
ALTER TABLE MLModel ADD COLUMN IF NOT EXISTS PromotedAt TIMESTAMP;
ALTER TABLE MLModel DROP CONSTRAINT IF EXISTS ck_mlmodel_status;
ALTER TABLE MLModel ADD CONSTRAINT ck_mlmodel_status CHECK (Status IN ('CANDIDATE', 'ACTIVE', 'RETIRED', 'REJECTED'));
-- at most one ACTIVE version per purpose
CREATE UNIQUE INDEX IF NOT EXISTS ux_mlmodel_active ON MLModel (Purpose) WHERE Status = 'ACTIVE';

-- =====================================================================
-- B. MODEL OUTPUTS WRITTEN BACK TO THE ODS (with the model version = transparency)
-- =====================================================================
ALTER TABLE WaferMap ADD COLUMN IF NOT EXISTS LabelModelID INTEGER REFERENCES MLModel (ModelID);   -- which model version labeled it
ALTER TABLE WaferMap ADD COLUMN IF NOT EXISTS ReviewedBy INTEGER REFERENCES Employee (EmployeeID); -- engineer who confirmed / corrected
ALTER TABLE WaferMap ADD COLUMN IF NOT EXISTS ReviewedAt TIMESTAMP;
ALTER TABLE MaintenanceEvent ADD COLUMN IF NOT EXISTS SymptomTopic VARCHAR(60);                    -- Model B topic of the repair note
ALTER TABLE MaintenanceEvent ADD COLUMN IF NOT EXISTS TopicModelID INTEGER REFERENCES MLModel (ModelID);
-- the model only advises; an engineer decides (limits the decision power of the system)
ALTER TABLE LotRiskScore ADD COLUMN IF NOT EXISTS ReviewDecision VARCHAR(12);
ALTER TABLE LotRiskScore ADD COLUMN IF NOT EXISTS ReviewedBy INTEGER REFERENCES Employee (EmployeeID);
ALTER TABLE LotRiskScore ADD COLUMN IF NOT EXISTS ReviewedAt TIMESTAMP;
ALTER TABLE LotRiskScore DROP CONSTRAINT IF EXISTS ck_lotriskscore_review;
ALTER TABLE LotRiskScore ADD CONSTRAINT ck_lotriskscore_review CHECK (ReviewDecision IS NULL OR ReviewDecision IN ('RELEASE', 'EXTRA_METRO', 'HOLD'));
CREATE INDEX IF NOT EXISTS ix_lotrisk_open ON LotRiskScore (RiskScore DESC) WHERE ActionTaken = 'EXTRA_METRO' AND ReviewDecision IS NULL;
CREATE INDEX IF NOT EXISTS ix_wafermap_review ON WaferMap (WaferMapID) WHERE LabelSource = 'MODEL' AND ReviewedBy IS NULL;

-- =====================================================================
-- C. PIPELINE RUN LOG (monitoring, audit, minimal human intervention)
-- =====================================================================
CREATE TABLE IF NOT EXISTS PipelineRun (
    PipelineRunID  SERIAL       PRIMARY KEY,
    StartedAt      TIMESTAMP    NOT NULL DEFAULT now(),
    FinishedAt     TIMESTAMP,
    TriggeredBy    VARCHAR(20)  NOT NULL,                    -- SCHEDULE, APP_USER, BOOTSTRAP
    FilesFound     INTEGER      NOT NULL DEFAULT 0,
    FilesLoaded    INTEGER      NOT NULL DEFAULT 0,
    FilesRejected  INTEGER      NOT NULL DEFAULT 0,
    MapsLabeled    INTEGER      NOT NULL DEFAULT 0,
    LotsScored     INTEGER      NOT NULL DEFAULT 0,
    NotesTagged    INTEGER      NOT NULL DEFAULT 0,
    ModelsTrained  INTEGER      NOT NULL DEFAULT 0,
    Status         VARCHAR(10)  NOT NULL DEFAULT 'RUNNING',
    CONSTRAINT ck_pipelinerun_status CHECK (Status IN ('RUNNING', 'OK', 'FAILED'))
);
CREATE TABLE IF NOT EXISTS PipelineEvent (
    EventID        SERIAL       PRIMARY KEY,
    PipelineRunID  INTEGER      NOT NULL REFERENCES PipelineRun (PipelineRunID),
    At             TIMESTAMP    NOT NULL DEFAULT clock_timestamp(),
    Level          VARCHAR(5)   NOT NULL,                    -- INFO, WARN, ERROR
    Step           VARCHAR(20)  NOT NULL,                    -- INGEST, QUALITY, CURATE, SCORE, RETRAIN, REFRESH
    Message        VARCHAR(400) NOT NULL,
    CONSTRAINT ck_pipelineevent_level CHECK (Level IN ('INFO', 'WARN', 'ERROR'))
);
CREATE INDEX IF NOT EXISTS ix_pipelineevent_run ON PipelineEvent (PipelineRunID);

-- =====================================================================
-- D. AUDIT LOG of user decisions in the application (accountability)
-- =====================================================================
CREATE TABLE IF NOT EXISTS AuditLog (
    AuditID     SERIAL       PRIMARY KEY,
    At          TIMESTAMP    NOT NULL DEFAULT now(),
    EmployeeID  INTEGER      REFERENCES Employee (EmployeeID),
    Action      VARCHAR(30)  NOT NULL,                       -- QUOTE_PRICED, QUOTE_APPROVED, LOT_DECISION, LABEL_CONFIRMED, MODEL_PROMOTED ...
    EntityType  VARCHAR(20)  NOT NULL,
    EntityID    BIGINT       NOT NULL,
    Detail      VARCHAR(300)
);
CREATE INDEX IF NOT EXISTS ix_auditlog_entity ON AuditLog (EntityType, EntityID);

-- =====================================================================
-- E. QUOTE WORKFLOW: new roles (sales, planning) and approval details
-- =====================================================================
ALTER TABLE Employee DROP CONSTRAINT IF EXISTS ck_employee_1;
ALTER TABLE Employee ADD CONSTRAINT ck_employee_1 CHECK (JobRole IN ('OPERATOR', 'PROCESS_ENG', 'EQUIP_ENG', 'TECHNICIAN', 'QUALITY_ENG',
                                                                    'SALES_REP', 'SALES_MGR', 'PLANNER'));
INSERT INTO Employee (EmployeeID, EmployeeNumber, FabID, LastName, FirstName, JobRole, Shift, HireDate, Status) VALUES
 (41, 'E10041', 1, 'Chen', 'Olivia', 'SALES_REP', 'DAY', '2021-03-01', 'ACTIVE'),
 (42, 'E10042', 1, 'Park', 'Daniel', 'SALES_MGR', 'DAY', '2018-07-16', 'ACTIVE'),
 (43, 'E10043', 1, 'Lopez', 'Maria', 'PLANNER', 'DAY', '2020-01-06', 'ACTIVE')
ON CONFLICT DO NOTHING;
-- =====================================================================
-- =====================================================================
ALTER TABLE Quote ADD COLUMN IF NOT EXISTS RiskAdjustPct NUMERIC(5,2);      -- yield haircut from recent model-flagged lots
ALTER TABLE Quote ADD COLUMN IF NOT EXISTS DecidedAt TIMESTAMP;
ALTER TABLE Quote DROP CONSTRAINT IF EXISTS ck_quote_2;
ALTER TABLE Quote ADD CONSTRAINT ck_quote_2 CHECK (Status IN ('REQUESTED', 'PRICED', 'APPROVED', 'SENT', 'ACCEPTED', 'DECLINED', 'REJECTED', 'EXPIRED'));
CREATE SEQUENCE IF NOT EXISTS quote_seq;
CREATE SEQUENCE IF NOT EXISTS workorder_seq;
SELECT setval('workorder_seq', (SELECT coalesce(max(WorkOrderID), 0) + 1 FROM WorkOrder), false);
SELECT setval('quote_seq', (SELECT coalesce(max(QuoteID), 0) + 1 FROM Quote), false);
-- sequences for rows that the pipeline adds
CREATE SEQUENCE IF NOT EXISTS lakeobject_seq;
SELECT setval('lakeobject_seq', (SELECT coalesce(max(ObjectID), 0) + 1 FROM DataLakeObject), false);
CREATE SEQUENCE IF NOT EXISTS wafermap_seq;
SELECT setval('wafermap_seq', (SELECT coalesce(max(WaferMapID), 0) + 1 FROM WaferMap), false);
CREATE SEQUENCE IF NOT EXISTS maintevent_seq;
SELECT setval('maintevent_seq', (SELECT coalesce(max(MaintEventID), 0) + 1 FROM MaintenanceEvent), false);
CREATE SEQUENCE IF NOT EXISTS lottest_seq;
SELECT setval('lottest_seq', (SELECT coalesce(max(LotTestID), 0) + 1 FROM LotTestResult), false);
CREATE SEQUENCE IF NOT EXISTS lot_seq;
SELECT setval('lot_seq', (SELECT coalesce(max(LotID), 0) + 1 FROM Lot), false);
CREATE SEQUENCE IF NOT EXISTS wafer_seq;
SELECT setval('wafer_seq', (SELECT coalesce(max(WaferID), 0) + 1 FROM Wafer), false);
CREATE SEQUENCE IF NOT EXISTS run_seq;
SELECT setval('run_seq', (SELECT coalesce(max(RunID), 0) + 1 FROM ProcessRun), false);

-- =====================================================================
-- F. DENORMALIZED READ MODEL for the engineer's review screen (refreshed by the pipeline)
--    one row per lot with its latest risk score, sort yield and patterned wafers - avoids 5 joins per page view
-- =====================================================================
DROP MATERIALIZED VIEW IF EXISTS mv_lot_review;
CREATE MATERIALIZED VIEW mv_lot_review AS
SELECT s.LotID, s.LotCode, s.ProductCode, s.TestTime, s.InlineFail, s.SortYieldPct, s.PatternedWafers,
       r.ModelID, r.RiskScore, r.TopSensors, r.ActionTaken, r.ReviewDecision
FROM mv_lot_summary s
LEFT JOIN LATERAL (SELECT * FROM LotRiskScore x WHERE x.LotID = s.LotID ORDER BY x.ScoredAt DESC, x.ModelID DESC LIMIT 1) r ON true;
CREATE UNIQUE INDEX IF NOT EXISTS ux_mv_lot_review ON mv_lot_review (LotID);
CREATE INDEX IF NOT EXISTS ix_mv_lot_review_risk ON mv_lot_review (RiskScore DESC);
ANALYZE;

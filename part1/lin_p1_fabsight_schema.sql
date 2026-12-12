-- FabSight - semiconductor fab data model - Conceptual model (Part I level)
-- Author: Susan Lin, Database Systems CSCI-GA.2433-001
-- Target: PostgreSQL 15+ (Google Cloud SQL for PostgreSQL). Generated from scripts/model.py.

-- Fab: A wafer fabrication plant of the company.
CREATE TABLE Fab (
    FabID                    INTEGER NOT NULL,
    FabCode                  VARCHAR(10) NOT NULL,
    FabName                  VARCHAR(60) NOT NULL,
    Country                  VARCHAR(40) NOT NULL,
    City                     VARCHAR(40) NOT NULL,
    WaferSizeMM              SMALLINT NOT NULL,
    TimeZone                 VARCHAR(40) NOT NULL,
    CONSTRAINT pk_fab PRIMARY KEY (FabID),
    CONSTRAINT ak_fab UNIQUE (FabCode),
    CONSTRAINT ck_fab_1 CHECK (WaferSizeMM IN (200, 300))
);

-- Employee: Fab staff: operators, process / equipment engineers and maintenance technicians.
CREATE TABLE Employee (
    EmployeeID               INTEGER NOT NULL,
    EmployeeNumber           VARCHAR(20) NOT NULL,
    FabID                    INTEGER NOT NULL,
    LastName                 VARCHAR(40) NOT NULL,
    FirstName                VARCHAR(40) NOT NULL,
    JobRole                  VARCHAR(20) NOT NULL,
    Shift                    VARCHAR(10),
    HireDate                 DATE NOT NULL,
    Status                   VARCHAR(10) NOT NULL,
    CONSTRAINT pk_employee PRIMARY KEY (EmployeeID),
    CONSTRAINT ak_employee UNIQUE (EmployeeNumber),
    CONSTRAINT ck_employee_1 CHECK (JobRole IN ('OPERATOR','PROCESS_ENG','EQUIP_ENG','TECHNICIAN','QUALITY_ENG')),
    CONSTRAINT ck_employee_2 CHECK (Status IN ('ACTIVE','LEFT'))
);

-- Customer: A company that buys memory products (module makers, OEMs, cloud, automotive).
CREATE TABLE Customer (
    CustomerID               INTEGER NOT NULL,
    CustomerCode             VARCHAR(20) NOT NULL,
    CustomerName             VARCHAR(80) NOT NULL,
    Country                  VARCHAR(40) NOT NULL,
    Segment                  VARCHAR(20) NOT NULL,
    QualityLevel             VARCHAR(10) NOT NULL,
    CONSTRAINT pk_customer PRIMARY KEY (CustomerID),
    CONSTRAINT ak_customer UNIQUE (CustomerCode),
    CONSTRAINT ck_customer_1 CHECK (Segment IN ('DATACENTER','MOBILE','PC','AUTOMOTIVE','CONSUMER')),
    CONSTRAINT ck_customer_2 CHECK (QualityLevel IN ('STD','AUTO'))
);

-- Product: A chip product (device) made in the fab.
CREATE TABLE Product (
    ProductID                INTEGER NOT NULL,
    ProductCode              VARCHAR(20) NOT NULL,
    ProductName              VARCHAR(60) NOT NULL,
    ProductFamily            VARCHAR(10) NOT NULL,
    TechnologyNode           VARCHAR(10) NOT NULL,
    DieSizeMM2               NUMERIC(6,2) NOT NULL,
    GrossDiePerWafer         INTEGER NOT NULL,
    CONSTRAINT pk_product PRIMARY KEY (ProductID),
    CONSTRAINT ak_product UNIQUE (ProductCode),
    CONSTRAINT ck_product_1 CHECK (ProductFamily IN ('DRAM','NAND'))
);

-- Route: The ordered list of process steps (flow) used to make a product. A product can have several route versions.
CREATE TABLE Route (
    RouteID                  INTEGER NOT NULL,
    RouteCode                VARCHAR(20) NOT NULL,
    RouteVersion             SMALLINT NOT NULL,
    ProductID                INTEGER NOT NULL,
    ProductName              VARCHAR(60) NOT NULL,
    EffectiveFrom            DATE NOT NULL,
    EffectiveTo              DATE,
    CONSTRAINT pk_route PRIMARY KEY (RouteID),
    CONSTRAINT ak_route UNIQUE (RouteCode, RouteVersion)
);

-- Recipe: A versioned set of tool settings (time, temperature, gas flow, power) for one kind of step.
CREATE TABLE Recipe (
    RecipeID                 INTEGER NOT NULL,
    RecipeName               VARCHAR(40) NOT NULL,
    RecipeVersion            SMALLINT NOT NULL,
    StepType                 VARCHAR(10) NOT NULL,
    ApprovedBy               INTEGER,
    ApprovedAt               TIMESTAMP,
    Status                   VARCHAR(10) NOT NULL,
    CONSTRAINT pk_recipe PRIMARY KEY (RecipeID),
    CONSTRAINT ak_recipe UNIQUE (RecipeName, RecipeVersion),
    CONSTRAINT ck_recipe_1 CHECK (StepType IN ('LITHO','ETCH','DEP','CMP','IMPLANT','CLEAN','METRO')),
    CONSTRAINT ck_recipe_2 CHECK (Status IN ('DRAFT','RELEASED','RETIRED'))
);

-- RouteStep: One step of a route, in order. Weak entity identified by its route.
CREATE TABLE RouteStep (
    RouteID                  INTEGER NOT NULL,
    StepSeq                  SMALLINT NOT NULL,
    StepName                 VARCHAR(40) NOT NULL,
    StepType                 VARCHAR(10) NOT NULL,
    DefaultRecipeID          INTEGER NOT NULL,
    IsMonitored              BOOLEAN NOT NULL,
    CONSTRAINT pk_routestep PRIMARY KEY (RouteID, StepSeq)
);

-- EquipmentType: A tool model, e.g. a specific etch platform.
CREATE TABLE EquipmentType (
    EquipTypeCode            VARCHAR(20) NOT NULL,
    Description              VARCHAR(80) NOT NULL,
    StepType                 VARCHAR(10) NOT NULL,
    VendorName               VARCHAR(60) NOT NULL,
    VendorCountry            VARCHAR(40) NOT NULL,
    CONSTRAINT pk_equipmenttype PRIMARY KEY (EquipTypeCode)
);

-- Equipment: One physical process or test tool installed in a fab.
CREATE TABLE Equipment (
    EquipmentID              INTEGER NOT NULL,
    EquipmentCode            VARCHAR(20) NOT NULL,
    FabID                    INTEGER NOT NULL,
    EquipTypeCode            VARCHAR(20) NOT NULL,
    InstallDate              DATE NOT NULL,
    Status                   VARCHAR(10) NOT NULL,
    CONSTRAINT pk_equipment PRIMARY KEY (EquipmentID),
    CONSTRAINT ak_equipment UNIQUE (EquipmentCode),
    CONSTRAINT ck_equipment_1 CHECK (Status IN ('PRODUCTIVE','STANDBY','DOWN','PM','RETIRED'))
);

-- Chamber: A process chamber inside a cluster tool. Weak entity identified by its tool.
CREATE TABLE Chamber (
    EquipmentID              INTEGER NOT NULL,
    ChamberCode              VARCHAR(4) NOT NULL,
    Status                   VARCHAR(10) NOT NULL,
    LastPMDate               DATE,
    CONSTRAINT pk_chamber PRIMARY KEY (EquipmentID, ChamberCode),
    CONSTRAINT ck_chamber_1 CHECK (Status IN ('UP','DOWN'))
);

-- Sensor: A signal recorded by a tool or chamber (temperature, pressure, RF power...). SECOM feature columns map to sensors.
CREATE TABLE Sensor (
    SensorID                 INTEGER NOT NULL,
    EquipmentID              INTEGER NOT NULL,
    ChamberCode              VARCHAR(4) NOT NULL DEFAULT '',
    SensorName               VARCHAR(40) NOT NULL,
    Unit                     VARCHAR(10),
    SecomFeature             SMALLINT,
    CONSTRAINT pk_sensor PRIMARY KEY (SensorID),
    CONSTRAINT ak_sensor UNIQUE (EquipmentID, ChamberCode, SensorName)
);

-- MaintenanceEvent: Preventive (PM) or unscheduled repair work on a tool. The free-text technician log lives in the data lake.
CREATE TABLE MaintenanceEvent (
    MaintEventID             INTEGER NOT NULL,
    EquipmentID              INTEGER NOT NULL,
    ChamberCode              VARCHAR(4),
    EventType                VARCHAR(12) NOT NULL,
    StartTime                TIMESTAMP NOT NULL,
    EndTime                  TIMESTAMP,
    TechnicianID             INTEGER NOT NULL,
    TechnicianName           VARCHAR(80) NOT NULL,
    Summary                  VARCHAR(200),
    ExcursionID              INTEGER,
    LogFilePath              VARCHAR(200) NOT NULL,
    CONSTRAINT pk_maintenanceevent PRIMARY KEY (MaintEventID),
    CONSTRAINT ck_maintenanceevent_1 CHECK (EventType IN ('PM','UNSCHEDULED','CALIBRATION')),
    CONSTRAINT ck_maintenanceevent_2 CHECK (EndTime IS NULL OR EndTime >= StartTime)
);

-- WorkOrder: A production order: a number of wafers of one product, usually for one customer.
CREATE TABLE WorkOrder (
    WorkOrderID              INTEGER NOT NULL,
    WorkOrderNumber          VARCHAR(20) NOT NULL,
    CustomerID               INTEGER,
    ProductID                INTEGER NOT NULL,
    WaferQty                 INTEGER NOT NULL,
    DueDate                  DATE NOT NULL,
    Priority                 SMALLINT NOT NULL,
    CONSTRAINT pk_workorder PRIMARY KEY (WorkOrderID),
    CONSTRAINT ak_workorder UNIQUE (WorkOrderNumber),
    CONSTRAINT ck_workorder_1 CHECK (WaferQty > 0),
    CONSTRAINT ck_workorder_2 CHECK (Priority BETWEEN 1 AND 5)
);

-- Lot: A group of up to 25 wafers that move through the fab together. One SECOM record = one lot.
CREATE TABLE Lot (
    LotID                    INTEGER NOT NULL,
    LotCode                  VARCHAR(20) NOT NULL,
    ProductID                INTEGER NOT NULL,
    ProductName              VARCHAR(60) NOT NULL,
    RouteID                  INTEGER NOT NULL,
    WorkOrderID              INTEGER,
    FabID                    INTEGER NOT NULL,
    ParentLotID              INTEGER,
    LotType                  VARCHAR(10) NOT NULL,
    StartTime                TIMESTAMP NOT NULL,
    WaferCount               SMALLINT NOT NULL,
    Status                   VARCHAR(10) NOT NULL,
    CONSTRAINT pk_lot PRIMARY KEY (LotID),
    CONSTRAINT ak_lot UNIQUE (LotCode),
    CONSTRAINT ck_lot_1 CHECK (LotType IN ('PROD','ENG','MONITOR')),
    CONSTRAINT ck_lot_2 CHECK (Status IN ('WIP','HOLD','SHIPPED','SCRAPPED')),
    CONSTRAINT ck_lot_3 CHECK (WaferCount BETWEEN 1 AND 25),
    CONSTRAINT ck_lot_4 CHECK (ParentLotID IS NULL OR ParentLotID <> LotID)
);

-- Wafer: One silicon wafer, identified by its laser scribe ID.
CREATE TABLE Wafer (
    WaferID                  BIGINT NOT NULL,
    ScribeID                 VARCHAR(20) NOT NULL,
    LotID                    INTEGER NOT NULL,
    SlotNo                   SMALLINT NOT NULL,
    Status                   VARCHAR(10) NOT NULL,
    CONSTRAINT pk_wafer PRIMARY KEY (WaferID),
    CONSTRAINT ak_wafer UNIQUE (ScribeID),
    CONSTRAINT ck_wafer_1 CHECK (SlotNo BETWEEN 1 AND 25),
    CONSTRAINT ck_wafer_2 CHECK (Status IN ('ACTIVE','SCRAPPED','SHIPPED'))
);

-- ProcessRun: One pass of a lot through one route step on one tool/chamber with one recipe (track-in to track-out).
CREATE TABLE ProcessRun (
    RunID                    BIGINT NOT NULL,
    LotID                    INTEGER NOT NULL,
    RouteID                  INTEGER NOT NULL,
    StepSeq                  SMALLINT NOT NULL,
    PassNo                   SMALLINT NOT NULL,
    StepName                 VARCHAR(40) NOT NULL,
    EquipmentID              INTEGER NOT NULL,
    ChamberCode              VARCHAR(4),
    RecipeID                 INTEGER NOT NULL,
    OperatorID               INTEGER,
    TrackInTime              TIMESTAMP NOT NULL,
    TrackOutTime             TIMESTAMP,
    CONSTRAINT pk_processrun PRIMARY KEY (RunID),
    CONSTRAINT ak_processrun UNIQUE (LotID, RouteID, StepSeq, PassNo),
    CONSTRAINT ck_processrun_1 CHECK (PassNo >= 1),
    CONSTRAINT ck_processrun_2 CHECK (TrackOutTime IS NULL OR TrackOutTime >= TrackInTime)
);

-- SensorReading: Summary value of one sensor during one process run (the 590 SECOM measurements). Missing values are simply not stored.
CREATE TABLE SensorReading (
    RunID                    BIGINT NOT NULL,
    SensorID                 INTEGER NOT NULL,
    Value                    DOUBLE PRECISION NOT NULL,
    CONSTRAINT pk_sensorreading PRIMARY KEY (RunID, SensorID)
);

-- LotTestResult: In-line pass/fail test of a lot (the SECOM label: -1 = pass, 1 = fail) plus wafer-sort yield.
CREATE TABLE LotTestResult (
    LotTestID                INTEGER NOT NULL,
    LotID                    INTEGER NOT NULL,
    TestTime                 TIMESTAMP NOT NULL,
    TestType                 VARCHAR(12) NOT NULL,
    PassFail                 CHAR(4) NOT NULL,
    YieldPct                 NUMERIC(5,2),
    TesterID                 INTEGER,
    CONSTRAINT pk_lottestresult PRIMARY KEY (LotTestID),
    CONSTRAINT ak_lottestresult UNIQUE (LotID, TestTime),
    CONSTRAINT ck_lottestresult_1 CHECK (PassFail IN ('PASS','FAIL')),
    CONSTRAINT ck_lottestresult_2 CHECK (TestType IN ('INLINE','WAFER_SORT')),
    CONSTRAINT ck_lottestresult_3 CHECK (YieldPct IS NULL OR YieldPct BETWEEN 0 AND 100)
);

-- DefectPattern: Reference list of wafer-map failure patterns (the 9 WM-811K classes) and their usual root causes.
CREATE TABLE DefectPattern (
    PatternCode              VARCHAR(10) NOT NULL,
    Description              VARCHAR(120) NOT NULL,
    TypicalRootCause         VARCHAR(120),
    CONSTRAINT pk_defectpattern PRIMARY KEY (PatternCode)
);

-- WaferMap: Result of electrical wafer sort for one wafer: a die-level pass/fail map (image) and its failure pattern.
CREATE TABLE WaferMap (
    WaferMapID               BIGINT NOT NULL,
    WaferID                  BIGINT NOT NULL,
    TestTime                 TIMESTAMP NOT NULL,
    DieRows                  SMALLINT NOT NULL,
    DieCols                  SMALLINT NOT NULL,
    GoodDie                  INTEGER NOT NULL,
    TotalDie                 INTEGER NOT NULL,
    PatternCode              VARCHAR(10),
    PatternDescription       VARCHAR(120) NOT NULL,
    LabelSource              VARCHAR(10),
    LabelConfidence          NUMERIC(4,3),
    ImagePath                VARCHAR(200) NOT NULL,
    CONSTRAINT pk_wafermap PRIMARY KEY (WaferMapID),
    CONSTRAINT ak_wafermap UNIQUE (WaferID, TestTime),
    CONSTRAINT ck_wafermap_1 CHECK (GoodDie <= TotalDie),
    CONSTRAINT ck_wafermap_2 CHECK (LabelSource IS NULL OR LabelSource IN ('MANUAL','MODEL')),
    CONSTRAINT ck_wafermap_3 CHECK (LabelConfidence IS NULL OR LabelConfidence BETWEEN 0 AND 1)
);

-- Excursion: A yield excursion: an abnormal run of failing lots or wafers that engineers must investigate.
CREATE TABLE Excursion (
    ExcursionID              INTEGER NOT NULL,
    ExcursionCode            VARCHAR(20) NOT NULL,
    DetectedAt               TIMESTAMP NOT NULL,
    DetectionRule            VARCHAR(40) NOT NULL,
    Severity                 VARCHAR(8) NOT NULL,
    PatternCode              VARCHAR(10),
    SuspectEquipmentID       INTEGER,
    OwnerID                  INTEGER,
    Status                   VARCHAR(10) NOT NULL,
    ClosedAt                 TIMESTAMP,
    CONSTRAINT pk_excursion PRIMARY KEY (ExcursionID),
    CONSTRAINT ak_excursion UNIQUE (ExcursionCode),
    CONSTRAINT ck_excursion_1 CHECK (Severity IN ('LOW','MEDIUM','HIGH')),
    CONSTRAINT ck_excursion_2 CHECK (Status IN ('OPEN','CONTAINED','CLOSED'))
);

-- ExcursionLot: Lots affected by an excursion (an excursion hits many lots; a lot can be in several excursions).
CREATE TABLE ExcursionLot (
    ExcursionID              INTEGER NOT NULL,
    LotID                    INTEGER NOT NULL,
    Disposition              VARCHAR(10) NOT NULL,
    CONSTRAINT pk_excursionlot PRIMARY KEY (ExcursionID, LotID),
    CONSTRAINT ck_excursionlot_1 CHECK (Disposition IN ('RELEASE','REWORK','SCRAP','HOLD'))
);

-- ===== Foreign keys (added after all tables so creation order does not matter) =====
ALTER TABLE Employee ADD CONSTRAINT fk_employee_1 FOREIGN KEY (FabID) REFERENCES Fab (FabID);
ALTER TABLE Route ADD CONSTRAINT fk_route_1 FOREIGN KEY (ProductID) REFERENCES Product (ProductID);
ALTER TABLE Recipe ADD CONSTRAINT fk_recipe_1 FOREIGN KEY (ApprovedBy) REFERENCES Employee (EmployeeID);
ALTER TABLE RouteStep ADD CONSTRAINT fk_routestep_1 FOREIGN KEY (RouteID) REFERENCES Route (RouteID);
ALTER TABLE RouteStep ADD CONSTRAINT fk_routestep_2 FOREIGN KEY (DefaultRecipeID) REFERENCES Recipe (RecipeID);
ALTER TABLE Equipment ADD CONSTRAINT fk_equipment_1 FOREIGN KEY (FabID) REFERENCES Fab (FabID);
ALTER TABLE Equipment ADD CONSTRAINT fk_equipment_2 FOREIGN KEY (EquipTypeCode) REFERENCES EquipmentType (EquipTypeCode);
ALTER TABLE Chamber ADD CONSTRAINT fk_chamber_1 FOREIGN KEY (EquipmentID) REFERENCES Equipment (EquipmentID);
ALTER TABLE Sensor ADD CONSTRAINT fk_sensor_1 FOREIGN KEY (EquipmentID) REFERENCES Equipment (EquipmentID);
ALTER TABLE MaintenanceEvent ADD CONSTRAINT fk_maintenanceevent_1 FOREIGN KEY (EquipmentID) REFERENCES Equipment (EquipmentID);
ALTER TABLE MaintenanceEvent ADD CONSTRAINT fk_maintenanceevent_2 FOREIGN KEY (TechnicianID) REFERENCES Employee (EmployeeID);
ALTER TABLE MaintenanceEvent ADD CONSTRAINT fk_maintenanceevent_3 FOREIGN KEY (ExcursionID) REFERENCES Excursion (ExcursionID);
ALTER TABLE WorkOrder ADD CONSTRAINT fk_workorder_1 FOREIGN KEY (CustomerID) REFERENCES Customer (CustomerID);
ALTER TABLE WorkOrder ADD CONSTRAINT fk_workorder_2 FOREIGN KEY (ProductID) REFERENCES Product (ProductID);
ALTER TABLE Lot ADD CONSTRAINT fk_lot_1 FOREIGN KEY (ProductID) REFERENCES Product (ProductID);
ALTER TABLE Lot ADD CONSTRAINT fk_lot_2 FOREIGN KEY (RouteID) REFERENCES Route (RouteID);
ALTER TABLE Lot ADD CONSTRAINT fk_lot_3 FOREIGN KEY (WorkOrderID) REFERENCES WorkOrder (WorkOrderID);
ALTER TABLE Lot ADD CONSTRAINT fk_lot_4 FOREIGN KEY (FabID) REFERENCES Fab (FabID);
ALTER TABLE Lot ADD CONSTRAINT fk_lot_5 FOREIGN KEY (ParentLotID) REFERENCES Lot (LotID);
ALTER TABLE Wafer ADD CONSTRAINT fk_wafer_1 FOREIGN KEY (LotID) REFERENCES Lot (LotID);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_1 FOREIGN KEY (LotID) REFERENCES Lot (LotID);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_2 FOREIGN KEY (RouteID, StepSeq) REFERENCES RouteStep (RouteID, StepSeq);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_3 FOREIGN KEY (EquipmentID) REFERENCES Equipment (EquipmentID);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_4 FOREIGN KEY (EquipmentID, ChamberCode) REFERENCES Chamber (EquipmentID, ChamberCode);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_5 FOREIGN KEY (RecipeID) REFERENCES Recipe (RecipeID);
ALTER TABLE ProcessRun ADD CONSTRAINT fk_processrun_6 FOREIGN KEY (OperatorID) REFERENCES Employee (EmployeeID);
ALTER TABLE SensorReading ADD CONSTRAINT fk_sensorreading_1 FOREIGN KEY (RunID) REFERENCES ProcessRun (RunID);
ALTER TABLE SensorReading ADD CONSTRAINT fk_sensorreading_2 FOREIGN KEY (SensorID) REFERENCES Sensor (SensorID);
ALTER TABLE LotTestResult ADD CONSTRAINT fk_lottestresult_1 FOREIGN KEY (LotID) REFERENCES Lot (LotID);
ALTER TABLE LotTestResult ADD CONSTRAINT fk_lottestresult_2 FOREIGN KEY (TesterID) REFERENCES Equipment (EquipmentID);
ALTER TABLE WaferMap ADD CONSTRAINT fk_wafermap_1 FOREIGN KEY (WaferID) REFERENCES Wafer (WaferID);
ALTER TABLE WaferMap ADD CONSTRAINT fk_wafermap_2 FOREIGN KEY (PatternCode) REFERENCES DefectPattern (PatternCode);
ALTER TABLE Excursion ADD CONSTRAINT fk_excursion_1 FOREIGN KEY (PatternCode) REFERENCES DefectPattern (PatternCode);
ALTER TABLE Excursion ADD CONSTRAINT fk_excursion_2 FOREIGN KEY (SuspectEquipmentID) REFERENCES Equipment (EquipmentID);
ALTER TABLE Excursion ADD CONSTRAINT fk_excursion_3 FOREIGN KEY (OwnerID) REFERENCES Employee (EmployeeID);
ALTER TABLE ExcursionLot ADD CONSTRAINT fk_excursionlot_1 FOREIGN KEY (ExcursionID) REFERENCES Excursion (ExcursionID);
ALTER TABLE ExcursionLot ADD CONSTRAINT fk_excursionlot_2 FOREIGN KEY (LotID) REFERENCES Lot (LotID);

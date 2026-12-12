# Single source of truth for the FabSight semiconductor fab data model.
# Stage 1 = conceptual ER model (Part I level). Stage 2 = optimized logical schema (Part II).
# Author: Susan Lin, Database Systems CSCI-GA.2433-001
# col tuple: (name, type, flags, description)
#   flags: P=PK part, A=alternate (natural) key part, N=nullable, D=NOT NULL DEFAULT ''
#          R=redundant attribute kept in the conceptual model only (removed by normalization in Part II)
#          L=added in the logical schema only (Part II)
# fk tuple: (cols, ref, refcols, verb, parentMin('1' or '0'), childMax('0..N' or '1..N'), identifying, stage)

AREAS = {
    'org':     ('Organization & Customers', '#EAF2F8', '#2E86C1'),
    'product': ('Product & Process Definition', '#FEF5E7', '#CA6F1E'),
    'equip':   ('Equipment & Maintenance', '#E8F8F5', '#148F77'),
    'wip':     ('Production (WIP) & Sensor Data', '#F4ECF7', '#7D3C98'),
    'quality': ('Quality, Test & Excursions', '#FDEDEC', '#C0392B'),
    'lake':    ('Hybrid / Data Lake Integration (Part II)', '#E9F7EF', '#1E8449'),
}

E = []
def ent(name, area, desc, cols, fks=(), checks=(), stage=1, indexes=()):
    fks = [fk if len(fk) == 8 else tuple(fk) + (1,) for fk in fks]
    E.append(dict(name=name, area=area, desc=desc, cols=cols, fks=fks, checks=list(checks),
                  stage=stage, indexes=list(indexes)))

ID = 'INTEGER'; BIG = 'BIGINT'; TS = 'TIMESTAMP'; DT = 'DATE'
def V(n): return f'VARCHAR({n})'

# ---------------- Organization ----------------
ent('Fab', 'org', 'A wafer fabrication plant of the company.',
 [('FabID', ID, 'P', 'Surrogate key'),
  ('FabCode', V(10), 'A', 'Business code, e.g. TW-F1'),
  ('FabName', V(60), '', 'Plant name'),
  ('Country', V(40), '', 'Country'),
  ('City', V(40), '', 'City'),
  ('WaferSizeMM', 'SMALLINT', '', 'Wafer diameter processed (200 or 300 mm)'),
  ('TimeZone', V(40), '', 'IANA time zone used for shift reporting')],
 checks=['WaferSizeMM IN (200, 300)'])

ent('Employee', 'org', 'Fab staff: operators, process / equipment engineers and maintenance technicians.',
 [('EmployeeID', ID, 'P', 'Surrogate key'),
  ('EmployeeNumber', V(20), 'A', 'HR badge number'),
  ('FabID', ID, '', 'Home fab'),
  ('LastName', V(40), '', 'Last name'),
  ('FirstName', V(40), '', 'First name'),
  ('JobRole', V(20), '', 'OPERATOR, PROCESS_ENG, EQUIP_ENG, TECHNICIAN, QUALITY_ENG'),
  ('Shift', V(10), 'N', 'A, B, C, D or DAY'),
  ('HireDate', DT, '', 'Hire date'),
  ('Status', V(10), '', 'ACTIVE or LEFT')],
 fks=[('FabID', 'Fab', 'FabID', 'employs', '1', '0..N', False)],
 checks=["JobRole IN ('OPERATOR','PROCESS_ENG','EQUIP_ENG','TECHNICIAN','QUALITY_ENG')",
         "Status IN ('ACTIVE','LEFT')"])

ent('Customer', 'org', 'A company that buys memory products (module makers, OEMs, cloud, automotive).',
 [('CustomerID', ID, 'P', 'Surrogate key'),
  ('CustomerCode', V(20), 'A', 'Business code'),
  ('CustomerName', V(80), '', 'Legal name'),
  ('Country', V(40), '', 'Country'),
  ('Segment', V(20), '', 'DATACENTER, MOBILE, PC, AUTOMOTIVE, CONSUMER'),
  ('QualityLevel', V(10), '', 'Required quality grade: STD or AUTO (automotive, stricter)')],
 checks=["Segment IN ('DATACENTER','MOBILE','PC','AUTOMOTIVE','CONSUMER')", "QualityLevel IN ('STD','AUTO')"])

# ---------------- Product & process ----------------
ent('Product', 'product', 'A chip product (device) made in the fab.',
 [('ProductID', ID, 'P', 'Surrogate key'),
  ('ProductCode', V(20), 'A', 'Device code, e.g. D1B-16G'),
  ('ProductName', V(60), '', 'Marketing name'),
  ('ProductFamily', V(10), '', 'DRAM or NAND'),
  ('TechnologyNode', V(10), '', 'Process node, e.g. 1-beta'),
  ('DieSizeMM2', 'NUMERIC(6,2)', '', 'Die area in mm2'),
  ('GrossDiePerWafer', ID, '', 'Die positions on one wafer')],
 checks=["ProductFamily IN ('DRAM','NAND')"])

ent('Route', 'product', 'The ordered list of process steps (flow) used to make a product. A product can have several route versions.',
 [('RouteID', ID, 'P', 'Surrogate key'),
  ('RouteCode', V(20), 'A', 'Route name'),
  ('RouteVersion', 'SMALLINT', 'A', 'Version number'),
  ('ProductID', ID, '', 'Product made by this route'),
  ('ProductName', V(60), 'R', 'Copy of the product name (redundant, removed in Part II)'),
  ('EffectiveFrom', DT, '', 'First day the version may be used'),
  ('EffectiveTo', DT, 'N', 'Last day (open = current)')],
 fks=[('ProductID', 'Product', 'ProductID', 'is made by', '1', '1..N', False)])

ent('Recipe', 'product', 'A versioned set of tool settings (time, temperature, gas flow, power) for one kind of step.',
 [('RecipeID', ID, 'P', 'Surrogate key'),
  ('RecipeName', V(40), 'A', 'Recipe name'),
  ('RecipeVersion', 'SMALLINT', 'A', 'Version number'),
  ('StepType', V(10), '', 'LITHO, ETCH, DEP, CMP, IMPLANT, CLEAN, METRO'),
  ('ApprovedBy', ID, 'N', 'Engineer who released the version'),
  ('ApprovedAt', TS, 'N', 'Release time'),
  ('Status', V(10), '', 'DRAFT, RELEASED, RETIRED')],
 fks=[('ApprovedBy', 'Employee', 'EmployeeID', 'approves', '0', '0..N', False)],
 checks=["StepType IN ('LITHO','ETCH','DEP','CMP','IMPLANT','CLEAN','METRO')",
         "Status IN ('DRAFT','RELEASED','RETIRED')"])

ent('RouteStep', 'product', 'One step of a route, in order. Weak entity identified by its route.',
 [('RouteID', ID, 'PF', 'Route'),
  ('StepSeq', 'SMALLINT', 'P', 'Order of the step within the route'),
  ('StepName', V(40), '', 'Step name, e.g. GATE_ETCH'),
  ('StepType', V(10), 'R', 'Kind of step (same as the default recipe StepType; removed in Part II)'),
  ('DefaultRecipeID', ID, '', 'Recipe normally used'),
  ('IsMonitored', 'BOOLEAN', '', 'TRUE if tool sensors are collected at this step (SECOM steps)')],
 fks=[('RouteID', 'Route', 'RouteID', 'consists of', '1', '1..N', True),
      ('DefaultRecipeID', 'Recipe', 'RecipeID', 'is the default for', '1', '0..N', False)])

# ---------------- Equipment ----------------
ent('EquipmentType', 'equip', 'A tool model, e.g. a specific etch platform.',
 [('EquipTypeCode', V(20), 'P', 'Tool model code'),
  ('Description', V(80), '', 'Description'),
  ('StepType', V(10), '', 'Kind of step the model performs'),
  ('VendorName', V(60), 'R', 'Tool vendor (repeated per model; moved to Vendor in Part II)'),
  ('VendorCountry', V(40), 'R', 'Vendor country (depends on vendor, not on the model; moved in Part II)'),
  ('VendorID', ID, 'L', 'Tool vendor (Part II)')],
 fks=[('VendorID', 'Vendor', 'VendorID', 'supplies', '1', '0..N', False, 2)])

ent('Equipment', 'equip', 'One physical process or test tool installed in a fab.',
 [('EquipmentID', ID, 'P', 'Surrogate key'),
  ('EquipmentCode', V(20), 'A', 'Tool ID painted on the tool, e.g. ETCH-03'),
  ('FabID', ID, '', 'Fab where the tool is installed'),
  ('EquipTypeCode', V(20), '', 'Tool model'),
  ('InstallDate', DT, '', 'Install date'),
  ('Status', V(10), '', 'PRODUCTIVE, STANDBY, DOWN, PM, RETIRED')],
 fks=[('FabID', 'Fab', 'FabID', 'houses', '1', '0..N', False),
      ('EquipTypeCode', 'EquipmentType', 'EquipTypeCode', 'is a model of', '1', '0..N', False)],
 checks=["Status IN ('PRODUCTIVE','STANDBY','DOWN','PM','RETIRED')"])

ent('Chamber', 'equip', 'A process chamber inside a cluster tool. Weak entity identified by its tool.',
 [('EquipmentID', ID, 'PF', 'Tool'),
  ('ChamberCode', V(4), 'P', 'Chamber letter, e.g. A, B, C, D'),
  ('Status', V(10), '', 'UP or DOWN'),
  ('LastPMDate', DT, 'N', 'Date of last preventive maintenance')],
 fks=[('EquipmentID', 'Equipment', 'EquipmentID', 'contains', '1', '1..N', True)],
 checks=["Status IN ('UP','DOWN')"])

ent('Sensor', 'equip', 'A signal recorded by a tool or chamber (temperature, pressure, RF power...). SECOM feature columns map to sensors.',
 [('SensorID', ID, 'P', 'Surrogate key'),
  ('EquipmentID', ID, 'A', 'Tool that records the signal'),
  ('ChamberCode', V(4), 'AD', "Chamber ('' = tool level)"),
  ('SensorName', V(40), 'A', 'Signal name'),
  ('Unit', V(10), 'N', 'Engineering unit'),
  ('SecomFeature', 'SMALLINT', 'N', 'Column number (1-590) in the SECOM data set')],
 fks=[('EquipmentID', 'Equipment', 'EquipmentID', 'records', '1', '0..N', False)])

ent('MaintenanceEvent', 'equip', 'Preventive (PM) or unscheduled repair work on a tool. The free-text technician log lives in the data lake.',
 [('MaintEventID', ID, 'P', 'Surrogate key'),
  ('EquipmentID', ID, '', 'Tool'),
  ('ChamberCode', V(4), 'N', 'Chamber, if the work was on one chamber'),
  ('EventType', V(12), '', 'PM, UNSCHEDULED, CALIBRATION'),
  ('StartTime', TS, '', 'Tool down time'),
  ('EndTime', TS, 'N', 'Tool back up time'),
  ('TechnicianID', ID, '', 'Technician'),
  ('TechnicianName', V(80), 'R', 'Technician name (copy of Employee; removed in Part II)'),
  ('Summary', V(200), 'N', 'One-line summary'),
  ('ExcursionID', ID, 'N', 'Excursion that triggered the repair, if any'),
  ('LogFilePath', V(200), 'R', 'File path of the repair note (replaced by a data-lake object in Part II)'),
  ('LogObjectID', BIG, 'NL', 'Technician log document in the data lake (Part II)')],
 fks=[('EquipmentID', 'Equipment', 'EquipmentID', 'is serviced by', '1', '0..N', False),
      ('TechnicianID', 'Employee', 'EmployeeID', 'performs', '1', '0..N', False),
      ('ExcursionID', 'Excursion', 'ExcursionID', 'triggers', '0', '0..N', False),
      ('LogObjectID', 'DataLakeObject', 'ObjectID', 'stores log of', '0', '0..N', False, 2)],
 checks=["EventType IN ('PM','UNSCHEDULED','CALIBRATION')", 'EndTime IS NULL OR EndTime >= StartTime'])

# ---------------- Production (WIP) ----------------
ent('WorkOrder', 'wip', 'A production order: a number of wafers of one product, usually for one customer.',
 [('WorkOrderID', ID, 'P', 'Surrogate key'),
  ('WorkOrderNumber', V(20), 'A', 'Order number'),
  ('CustomerID', ID, 'N', 'Customer (NULL = build for stock)'),
  ('ProductID', ID, '', 'Product'),
  ('WaferQty', ID, '', 'Wafers ordered'),
  ('DueDate', DT, '', 'Due date'),
  ('Priority', 'SMALLINT', '', '1 = hot lot ... 5 = normal')],
 fks=[('CustomerID', 'Customer', 'CustomerID', 'places', '0', '0..N', False),
      ('ProductID', 'Product', 'ProductID', 'is ordered in', '1', '0..N', False)],
 checks=['WaferQty > 0', 'Priority BETWEEN 1 AND 5'])

ent('Lot', 'wip', 'A group of up to 25 wafers that move through the fab together. One SECOM record = one lot.',
 [('LotID', ID, 'P', 'Surrogate key'),
  ('LotCode', V(20), 'A', 'Lot number printed on the carrier'),
  ('ProductID', ID, 'R', 'Product (determined by the route: RouteID -> ProductID; removed in Part II)'),
  ('ProductName', V(60), 'R', 'Copy of the product name (redundant, removed in Part II)'),
  ('RouteID', ID, '', 'Route version used (also gives the product)'),
  ('WorkOrderID', ID, 'N', 'Work order (NULL = engineering lot)'),
  ('FabID', ID, '', 'Fab'),
  ('ParentLotID', ID, 'N', 'Lot this lot was split from'),
  ('LotType', V(10), '', 'PROD, ENG, MONITOR'),
  ('StartTime', TS, '', 'Lot start'),
  ('WaferCount', 'SMALLINT', '', 'Wafers in the lot'),
  ('Status', V(10), '', 'WIP, HOLD, SHIPPED, SCRAPPED')],
 fks=[('ProductID', 'Product', 'ProductID', 'is built as', '1', '0..N', False),
      ('RouteID', 'Route', 'RouteID', 'is followed by', '1', '0..N', False),
      ('WorkOrderID', 'WorkOrder', 'WorkOrderID', 'is fulfilled by', '0', '0..N', False),
      ('FabID', 'Fab', 'FabID', 'runs', '1', '0..N', False),
      ('ParentLotID', 'Lot', 'LotID', 'is split into', '0', '0..N', False)],
 checks=["LotType IN ('PROD','ENG','MONITOR')", "Status IN ('WIP','HOLD','SHIPPED','SCRAPPED')",
         'WaferCount BETWEEN 1 AND 25', 'ParentLotID IS NULL OR ParentLotID <> LotID'])

ent('Wafer', 'wip', 'One silicon wafer, identified by its laser scribe ID.',
 [('WaferID', BIG, 'P', 'Surrogate key'),
  ('ScribeID', V(20), 'A', 'Laser-scribed wafer ID'),
  ('LotID', ID, '', 'Current lot'),
  ('SlotNo', 'SMALLINT', '', 'Slot in the carrier (1-25)'),
  ('Status', V(10), '', 'ACTIVE, SCRAPPED, SHIPPED')],
 fks=[('LotID', 'Lot', 'LotID', 'holds', '1', '1..N', False)],
 checks=['SlotNo BETWEEN 1 AND 25', "Status IN ('ACTIVE','SCRAPPED','SHIPPED')"])

ent('ProcessRun', 'wip', 'One pass of a lot through one route step on one tool/chamber with one recipe (track-in to track-out).',
 [('RunID', BIG, 'P', 'Surrogate key'),
  ('LotID', ID, 'A', 'Lot'),
  ('RouteID', ID, 'A', 'Route'),
  ('StepSeq', 'SMALLINT', 'A', 'Step'),
  ('PassNo', 'SMALLINT', 'A', '1 = first pass, 2+ = rework of the same step'),
  ('StepName', V(40), 'R', 'Copy of RouteStep.StepName (redundant, removed in Part II)'),
  ('EquipmentID', ID, '', 'Tool'),
  ('ChamberCode', V(4), 'N', 'Chamber used'),
  ('RecipeID', ID, '', 'Recipe version actually used'),
  ('OperatorID', ID, 'N', 'Operator who tracked the lot in'),
  ('TrackInTime', TS, '', 'Start'),
  ('TrackOutTime', TS, 'N', 'End')],
 fks=[('LotID', 'Lot', 'LotID', 'goes through', '1', '0..N', False),
      (('RouteID', 'StepSeq'), 'RouteStep', ('RouteID', 'StepSeq'), 'is executed as', '1', '0..N', False),
      ('EquipmentID', 'Equipment', 'EquipmentID', 'processes', '1', '0..N', False),
      (('EquipmentID', 'ChamberCode'), 'Chamber', ('EquipmentID', 'ChamberCode'), 'hosts', '0', '0..N', False),
      ('RecipeID', 'Recipe', 'RecipeID', 'is used in', '1', '0..N', False),
      ('OperatorID', 'Employee', 'EmployeeID', 'operates', '0', '0..N', False)],
 checks=['PassNo >= 1', 'TrackOutTime IS NULL OR TrackOutTime >= TrackInTime'],
 indexes=[('IX_ProcessRun_Equip_Time', ('EquipmentID', 'TrackInTime'))])

ent('SensorReading', 'wip', 'Summary value of one sensor during one process run (the 590 SECOM measurements). Missing values are simply not stored.',
 [('RunID', BIG, 'PF', 'Process run'),
  ('SensorID', ID, 'PF', 'Sensor'),
  ('Value', 'DOUBLE PRECISION', '', 'Summary statistic (mean) of the signal during the run')],
 fks=[('RunID', 'ProcessRun', 'RunID', 'records', '1', '0..N', True),
      ('SensorID', 'Sensor', 'SensorID', 'is measured in', '1', '0..N', True)],
 indexes=[('IX_SensorReading_Sensor', ('SensorID',))])

# ---------------- Quality ----------------
ent('LotTestResult', 'quality', 'In-line pass/fail test of a lot (the SECOM label: -1 = pass, 1 = fail) plus wafer-sort yield.',
 [('LotTestID', ID, 'P', 'Surrogate key'),
  ('LotID', ID, 'A', 'Lot'),
  ('TestTime', TS, 'A', 'Test time (SECOM time stamp)'),
  ('TestType', V(12), '', 'INLINE or WAFER_SORT'),
  ('PassFail', 'CHAR(4)', '', 'PASS or FAIL'),
  ('YieldPct', 'NUMERIC(5,2)', 'N', 'Good die / gross die x 100 (wafer sort only)'),
  ('TesterID', ID, 'N', 'Test tool')],
 fks=[('LotID', 'Lot', 'LotID', 'is tested by', '1', '0..N', False),
      ('TesterID', 'Equipment', 'EquipmentID', 'tests', '0', '0..N', False)],
 checks=["PassFail IN ('PASS','FAIL')", "TestType IN ('INLINE','WAFER_SORT')", 'YieldPct IS NULL OR YieldPct BETWEEN 0 AND 100'])

ent('DefectPattern', 'quality', 'Reference list of wafer-map failure patterns (the 9 WM-811K classes) and their usual root causes.',
 [('PatternCode', V(10), 'P', 'Center, Donut, Edge-Loc, Edge-Ring, Loc, Near-full, Random, Scratch, none'),
  ('Description', V(120), '', 'What the pattern looks like'),
  ('TypicalRootCause', V(120), 'N', 'Usual process cause, e.g. CMP pressure, wafer handling')])

ent('WaferMap', 'quality', 'Result of electrical wafer sort for one wafer: a die-level pass/fail map (image) and its failure pattern.',
 [('WaferMapID', BIG, 'P', 'Surrogate key'),
  ('WaferID', BIG, 'A', 'Wafer'),
  ('TestTime', TS, 'A', 'Sort time'),
  ('DieRows', 'SMALLINT', '', 'Map height in dies'),
  ('DieCols', 'SMALLINT', '', 'Map width in dies'),
  ('GoodDie', ID, '', 'Passing dies'),
  ('TotalDie', ID, '', 'Tested dies'),
  ('PatternCode', V(10), 'N', 'Failure pattern (NULL = not yet classified)'),
  ('PatternDescription', V(120), 'R', 'Copy of the pattern description (redundant, removed in Part II)'),
  ('LabelSource', V(10), 'N', 'MANUAL (engineer) or MODEL (classifier)'),
  ('LabelConfidence', 'NUMERIC(4,3)', 'N', 'Classifier confidence 0-1'),
  ('ImagePath', V(200), 'R', 'File path of the map image (replaced by a data-lake object in Part II)'),
  ('RawObjectID', BIG, 'NL', 'Raw die matrix (.npy) in the data lake (Part II)'),
  ('ImageObjectID', BIG, 'NL', 'Rendered map image (.png) in the data lake (Part II)')],
 fks=[('WaferID', 'Wafer', 'WaferID', 'is sorted into', '1', '0..N', False),
      ('PatternCode', 'DefectPattern', 'PatternCode', 'classifies', '0', '0..N', False),
      ('RawObjectID', 'DataLakeObject', 'ObjectID', 'stores matrix of', '0', '0..N', False, 2),
      ('ImageObjectID', 'DataLakeObject', 'ObjectID', 'stores image of', '0', '0..N', False, 2)],
 checks=['GoodDie <= TotalDie', "LabelSource IS NULL OR LabelSource IN ('MANUAL','MODEL')",
         'LabelConfidence IS NULL OR LabelConfidence BETWEEN 0 AND 1'])

ent('Excursion', 'quality', 'A yield excursion: an abnormal run of failing lots or wafers that engineers must investigate.',
 [('ExcursionID', ID, 'P', 'Surrogate key'),
  ('ExcursionCode', V(20), 'A', 'Case number'),
  ('DetectedAt', TS, '', 'Detection time'),
  ('DetectionRule', V(40), '', 'Rule that fired, e.g. 3 FAIL lots in 24 h'),
  ('Severity', V(8), '', 'LOW, MEDIUM, HIGH'),
  ('PatternCode', V(10), 'N', 'Dominant wafer-map pattern'),
  ('SuspectEquipmentID', ID, 'N', 'Tool suspected as root cause'),
  ('OwnerID', ID, 'N', 'Quality engineer in charge'),
  ('Status', V(10), '', 'OPEN, CONTAINED, CLOSED'),
  ('ClosedAt', TS, 'N', 'Close time')],
 fks=[('PatternCode', 'DefectPattern', 'PatternCode', 'characterizes', '0', '0..N', False),
      ('SuspectEquipmentID', 'Equipment', 'EquipmentID', 'is suspected in', '0', '0..N', False),
      ('OwnerID', 'Employee', 'EmployeeID', 'owns', '0', '0..N', False)],
 checks=["Severity IN ('LOW','MEDIUM','HIGH')", "Status IN ('OPEN','CONTAINED','CLOSED')"])

ent('ExcursionLot', 'quality', 'Lots affected by an excursion (an excursion hits many lots; a lot can be in several excursions).',
 [('ExcursionID', ID, 'PF', 'Excursion'),
  ('LotID', ID, 'PF', 'Affected lot'),
  ('Disposition', V(10), '', 'RELEASE, REWORK, SCRAP, HOLD')],
 fks=[('ExcursionID', 'Excursion', 'ExcursionID', 'affects', '1', '1..N', True),
      ('LotID', 'Lot', 'LotID', 'is affected by', '1', '0..N', True)],
 checks=["Disposition IN ('RELEASE','REWORK','SCRAP','HOLD')"])

# ---------------- Part II additions ----------------
ent('Vendor', 'lake', 'NORMALIZATION (3NF). Tool vendor, split out of EquipmentType to remove the transitive dependency EquipTypeCode -> VendorName -> VendorCountry.',
 [('VendorID', ID, 'P', 'Surrogate key'),
  ('VendorName', V(60), 'A', 'Vendor name'),
  ('Country', V(40), '', 'Vendor country')], stage=2)

ent('DataLakeObject', 'lake', 'HYBRID LINK. Catalog row for every file in the data lake (wafer-map images, technician logs, raw sensor files, external data). Structured tables point to it; it points to the file URI.',
 [('ObjectID', BIG, 'P', 'Surrogate key'),
  ('ObjectURI', V(300), 'A', 'gs://bucket/zone/... path of the file'),
  ('Zone', V(12), '', 'RAW, CURATED, CONSUMPTION'),
  ('DataDomain', V(20), '', 'WAFER_MAP, MAINT_LOG, SENSOR_RAW, EXTERNAL, FEATURES'),
  ('FileFormat', V(10), '', 'PNG, NPY, JSON, TXT, CSV'),
  ('SourceSystem', V(30), '', 'Producing system, e.g. PROBER, CMMS, FDC, UCI'),
  ('SizeBytes', BIG, '', 'File size'),
  ('Checksum', 'CHAR(40)', '', 'SHA-1 of the content (detects duplicates and changes)'),
  ('IngestedAt', TS, '', 'Load time'),
  ('SchemaVersion', V(10), 'N', 'Version of the file layout'),
  ('ContainsPII', 'BOOLEAN', '', 'TRUE if the file holds personal data (names in logs)'),
  ('RetentionClass', V(10), '', 'HOT (1y), WARM (5y), ARCHIVE (10y)'),
  ('DerivedFromObjectID', BIG, 'N', 'Source file this file was made from (lineage)')],
 fks=[('DerivedFromObjectID', 'DataLakeObject', 'ObjectID', 'is derived into', '0', '0..N', False, 2)],
 checks=["Zone IN ('RAW','CURATED','CONSUMPTION')", "RetentionClass IN ('HOT','WARM','ARCHIVE')"],
 stage=2)

ent('SensorSpec', 'lake', 'INSIGHT FEEDBACK. SPC limits of a sensor for a recipe, computed from lake history; lets the ODS flag out-of-control readings.',
 [('SensorID', ID, 'PF', 'Sensor'),
  ('RecipeID', ID, 'PF', 'Recipe'),
  ('LCL', 'DOUBLE PRECISION', '', 'Lower control limit (mean - 3 sigma)'),
  ('Target', 'DOUBLE PRECISION', '', 'Center line (mean)'),
  ('UCL', 'DOUBLE PRECISION', '', 'Upper control limit (mean + 3 sigma)'),
  ('ComputedFrom', DT, '', 'Start of the baseline window'),
  ('ComputedTo', DT, '', 'End of the baseline window')],
 fks=[('SensorID', 'Sensor', 'SensorID', 'is limited by', '1', '0..N', True, 2),
      ('RecipeID', 'Recipe', 'RecipeID', 'sets limits for', '1', '0..N', True, 2)],
 checks=['LCL <= Target AND Target <= UCL'], stage=2)

ent('MLModel', 'lake', 'INSIGHT FEEDBACK. A versioned analytics model trained on lake data (lot-fail predictor, wafer-map classifier).',
 [('ModelID', ID, 'P', 'Surrogate key'),
  ('ModelName', V(40), 'A', 'Name'),
  ('ModelVersion', V(10), 'A', 'Version'),
  ('Purpose', V(20), '', 'LOT_FAIL_RISK or MAP_PATTERN'),
  ('Algorithm', V(60), '', 'Algorithm'),
  ('TrainedAt', TS, '', 'Training time'),
  ('TrainingDataObjectID', BIG, '', 'Training data snapshot in the lake (lineage)'),
  ('MetricsJSON', 'TEXT', 'N', 'Validation metrics'),
  ('ApprovedBy', ID, 'N', 'Engineer who approved use in production (human in the loop)')],
 fks=[('TrainingDataObjectID', 'DataLakeObject', 'ObjectID', 'trains', '1', '0..N', False, 2),
      ('ApprovedBy', 'Employee', 'EmployeeID', 'approves', '0', '0..N', False, 2)],
 checks=["Purpose IN ('LOT_FAIL_RISK','MAP_PATTERN')"], stage=2)

ent('LotRiskScore', 'lake', 'INSIGHT FEEDBACK. Fail-risk score written back to the ODS for each lot by a model, so dispatch and hold rules can use it.',
 [('LotID', ID, 'PF', 'Lot'),
  ('ModelID', ID, 'PF', 'Model version'),
  ('ScoredAt', TS, '', 'Scoring time'),
  ('RiskScore', 'NUMERIC(5,4)', '', 'Probability of FAIL (0-1)'),
  ('TopSensors', V(200), 'N', 'Sensors that drove the score (explanation)'),
  ('ActionTaken', V(12), 'N', 'NONE, HOLD, EXTRA_METRO')],
 fks=[('LotID', 'Lot', 'LotID', 'is scored by', '1', '0..N', True, 2),
      ('ModelID', 'MLModel', 'ModelID', 'scores', '1', '0..N', True, 2)],
 checks=['RiskScore BETWEEN 0 AND 1'], stage=2)


def entities(stage):
    """Entities and columns that exist in a given stage (1 = conceptual, 2 = logical)."""
    out = []
    names_ok = {e['name'] for e in E if e['stage'] <= stage}
    for e in E:
        if e['stage'] > stage:
            continue
        cols = [c for c in e['cols'] if not (stage == 1 and 'L' in c[2]) and not (stage == 2 and 'R' in c[2])]
        names = {c[0] for c in cols}
        fks = [fk for fk in e['fks'] if fk[7] <= stage and fk[1] in names_ok
               and set(fk[0] if isinstance(fk[0], tuple) else (fk[0],)) <= names]
        out.append(dict(e, cols=cols, fks=fks))
    return out

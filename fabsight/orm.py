"""SQLAlchemy ORM mapping of the FabSight ODS (schema ods) - Part IV.   Author: Susan Lin, CSCI-GA.2433-001

The tables were created by SQL scripts (Parts II-IV), so the classes map existing tables; they do not create them.
PostgreSQL stores the unquoted names in lower case, so every column is given its lower-case name.
"""
import datetime as dt
from decimal import Decimal
from typing import Optional

from sqlalchemy import (BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text,
                        create_engine, Sequence)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from .config import DB_URL


class Base(DeclarativeBase):
    pass


def col(name, *args, **kw):
    """mapped_column with the lower-case column name PostgreSQL uses for unquoted identifiers"""
    return mapped_column(name.lower(), *args, **kw)


def fk(target):
    return ForeignKey('ods.' + target.lower())


S = {'schema': 'ods'}


# ---------------------------------------------------------------- organization, product
class Employee(Base):
    __tablename__ = 'employee'; __table_args__ = S
    EmployeeID: Mapped[int] = col('EmployeeID', Integer, primary_key=True)
    FirstName: Mapped[str] = col('FirstName', String(40))
    LastName: Mapped[str] = col('LastName', String(40))
    JobRole: Mapped[str] = col('JobRole', String(20))

    @property
    def name(self): return f'{self.FirstName} {self.LastName}'


class Customer(Base):
    __tablename__ = 'customer'; __table_args__ = S
    CustomerID: Mapped[int] = col('CustomerID', Integer, primary_key=True)
    CustomerCode: Mapped[str] = col('CustomerCode', String(20))
    CustomerName: Mapped[str] = col('CustomerName', String(80))
    Segment: Mapped[str] = col('Segment', String(20))
    QualityLevel: Mapped[str] = col('QualityLevel', String(10))


class Product(Base):
    __tablename__ = 'product'; __table_args__ = S
    ProductID: Mapped[int] = col('ProductID', Integer, primary_key=True)
    ProductCode: Mapped[str] = col('ProductCode', String(20))
    ProductName: Mapped[str] = col('ProductName', String(60))
    GrossDiePerWafer: Mapped[int] = col('GrossDiePerWafer', Integer)


class Route(Base):
    __tablename__ = 'route'; __table_args__ = S
    RouteID: Mapped[int] = col('RouteID', Integer, primary_key=True)
    RouteCode: Mapped[str] = col('RouteCode', String(20))
    ProductID: Mapped[int] = col('ProductID', fk('Product.ProductID'))
    EffectiveTo: Mapped[Optional[dt.date]] = col('EffectiveTo', Date)
    product: Mapped[Product] = relationship()


class Equipment(Base):
    __tablename__ = 'equipment'; __table_args__ = S
    EquipmentID: Mapped[int] = col('EquipmentID', Integer, primary_key=True)
    EquipmentCode: Mapped[str] = col('EquipmentCode', String(20))
    EquipTypeCode: Mapped[str] = col('EquipTypeCode', String(20))


# ---------------------------------------------------------------- orders and production
class Quote(Base):
    __tablename__ = 'quote'; __table_args__ = S
    QuoteID: Mapped[int] = col('QuoteID', Integer, Sequence('quote_seq', schema='ods'), primary_key=True)
    QuoteNumber: Mapped[str] = col('QuoteNumber', String(20))
    CustomerID: Mapped[int] = col('CustomerID', fk('Customer.CustomerID'))
    ProductID: Mapped[int] = col('ProductID', fk('Product.ProductID'))
    WaferQty: Mapped[int] = col('WaferQty', Integer)
    RequestedDueDate: Mapped[dt.date] = col('RequestedDueDate', Date)
    ProposedDueDate: Mapped[Optional[dt.date]] = col('ProposedDueDate', Date)
    ExpectedYieldPct: Mapped[Optional[Decimal]] = col('ExpectedYieldPct', Numeric(5, 2))
    RiskAdjustPct: Mapped[Optional[Decimal]] = col('RiskAdjustPct', Numeric(5, 2))
    PricePerWafer: Mapped[Optional[Decimal]] = col('PricePerWafer', Numeric(10, 2))
    Status: Mapped[str] = col('Status', String(10), default='REQUESTED')
    ApprovedBy: Mapped[Optional[int]] = col('ApprovedBy', fk('Employee.EmployeeID'))
    ValidUntil: Mapped[Optional[dt.date]] = col('ValidUntil', Date)
    CreatedAt: Mapped[dt.datetime] = col('CreatedAt', DateTime, default=dt.datetime.now)
    DecidedAt: Mapped[Optional[dt.datetime]] = col('DecidedAt', DateTime)
    customer: Mapped[Customer] = relationship()
    product: Mapped[Product] = relationship()
    work_order: Mapped[Optional['WorkOrder']] = relationship(back_populates='quote')


class WorkOrder(Base):
    __tablename__ = 'workorder'; __table_args__ = S
    WorkOrderID: Mapped[int] = col('WorkOrderID', Integer, Sequence('workorder_seq', schema='ods'), primary_key=True)
    WorkOrderNumber: Mapped[str] = col('WorkOrderNumber', String(20))
    CustomerID: Mapped[Optional[int]] = col('CustomerID', fk('Customer.CustomerID'))
    ProductID: Mapped[int] = col('ProductID', fk('Product.ProductID'))
    WaferQty: Mapped[int] = col('WaferQty', Integer)
    DueDate: Mapped[dt.date] = col('DueDate', Date)
    Priority: Mapped[int] = col('Priority', SmallInteger)
    QuoteID: Mapped[Optional[int]] = col('QuoteID', fk('Quote.QuoteID'))
    quote: Mapped[Optional[Quote]] = relationship(back_populates='work_order')
    customer: Mapped[Optional[Customer]] = relationship()
    lots: Mapped[list['Lot']] = relationship(back_populates='work_order')


class Lot(Base):
    __tablename__ = 'lot'; __table_args__ = S
    LotID: Mapped[int] = col('LotID', Integer, Sequence('lot_seq', schema='ods'), primary_key=True)
    LotCode: Mapped[str] = col('LotCode', String(20))
    RouteID: Mapped[int] = col('RouteID', fk('Route.RouteID'))
    WorkOrderID: Mapped[Optional[int]] = col('WorkOrderID', fk('WorkOrder.WorkOrderID'))
    FabID: Mapped[int] = col('FabID', Integer)
    ParentLotID: Mapped[Optional[int]] = col('ParentLotID', fk('Lot.LotID'))
    LotType: Mapped[str] = col('LotType', String(10))
    StartTime: Mapped[dt.datetime] = col('StartTime', DateTime)
    WaferCount: Mapped[int] = col('WaferCount', SmallInteger)
    Status: Mapped[str] = col('Status', String(10))
    route: Mapped[Route] = relationship()
    work_order: Mapped[Optional[WorkOrder]] = relationship(back_populates='lots')
    wafers: Mapped[list['Wafer']] = relationship(back_populates='lot')
    tests: Mapped[list['LotTestResult']] = relationship(back_populates='lot')
    risk_scores: Mapped[list['LotRiskScore']] = relationship(back_populates='lot')
    runs: Mapped[list['ProcessRun']] = relationship(back_populates='lot')


class Wafer(Base):
    __tablename__ = 'wafer'; __table_args__ = S
    WaferID: Mapped[int] = col('WaferID', BigInteger, Sequence('wafer_seq', schema='ods'), primary_key=True)
    ScribeID: Mapped[str] = col('ScribeID', String(20))
    LotID: Mapped[int] = col('LotID', fk('Lot.LotID'))
    SlotNo: Mapped[int] = col('SlotNo', SmallInteger)
    Status: Mapped[str] = col('Status', String(10))
    lot: Mapped[Lot] = relationship(back_populates='wafers')
    maps: Mapped[list['WaferMap']] = relationship(back_populates='wafer')


class ProcessRun(Base):
    __tablename__ = 'processrun'; __table_args__ = S
    RunID: Mapped[int] = col('RunID', BigInteger, Sequence('run_seq', schema='ods'), primary_key=True)
    LotID: Mapped[int] = col('LotID', fk('Lot.LotID'))
    RouteID: Mapped[int] = col('RouteID', Integer)
    StepSeq: Mapped[int] = col('StepSeq', SmallInteger)
    PassNo: Mapped[int] = col('PassNo', SmallInteger)
    EquipmentID: Mapped[int] = col('EquipmentID', fk('Equipment.EquipmentID'))
    ChamberCode: Mapped[Optional[str]] = col('ChamberCode', String(4))
    RecipeID: Mapped[int] = col('RecipeID', Integer)
    OperatorID: Mapped[Optional[int]] = col('OperatorID', Integer)
    TrackInTime: Mapped[dt.datetime] = col('TrackInTime', DateTime)
    TrackOutTime: Mapped[Optional[dt.datetime]] = col('TrackOutTime', DateTime)
    lot: Mapped[Lot] = relationship(back_populates='runs')
    equipment: Mapped[Equipment] = relationship()


class SensorReading(Base):
    __tablename__ = 'sensorreading'; __table_args__ = S
    RunID: Mapped[int] = col('RunID', BigInteger, primary_key=True)
    SensorID: Mapped[int] = col('SensorID', Integer, primary_key=True)
    Value: Mapped[float] = col('Value')


class LotTestResult(Base):
    __tablename__ = 'lottestresult'; __table_args__ = S
    LotTestID: Mapped[int] = col('LotTestID', Integer, Sequence('lottest_seq', schema='ods'), primary_key=True)
    LotID: Mapped[int] = col('LotID', fk('Lot.LotID'))
    TestTime: Mapped[dt.datetime] = col('TestTime', DateTime)
    TestType: Mapped[str] = col('TestType', String(12))
    PassFail: Mapped[str] = col('PassFail', String(4))
    YieldPct: Mapped[Optional[Decimal]] = col('YieldPct', Numeric(5, 2))
    TesterID: Mapped[Optional[int]] = col('TesterID', Integer)
    lot: Mapped[Lot] = relationship(back_populates='tests')


# ---------------------------------------------------------------- quality and maintenance (hybrid links to the lake)
class DefectPattern(Base):
    __tablename__ = 'defectpattern'; __table_args__ = S
    PatternCode: Mapped[str] = col('PatternCode', String(10), primary_key=True)
    Description: Mapped[str] = col('Description', String(120))
    TypicalRootCause: Mapped[Optional[str]] = col('TypicalRootCause', String(120))


class DataLakeObject(Base):
    __tablename__ = 'datalakeobject'; __table_args__ = S
    ObjectID: Mapped[int] = col('ObjectID', BigInteger, Sequence('lakeobject_seq', schema='ods'), primary_key=True)
    ObjectURI: Mapped[str] = col('ObjectURI', String(300))
    Zone: Mapped[str] = col('Zone', String(12))
    DataDomain: Mapped[str] = col('DataDomain', String(20))
    FileFormat: Mapped[str] = col('FileFormat', String(10))
    SourceSystem: Mapped[str] = col('SourceSystem', String(30))
    SizeBytes: Mapped[int] = col('SizeBytes', BigInteger)
    Checksum: Mapped[str] = col('Checksum', String(40))
    IngestedAt: Mapped[dt.datetime] = col('IngestedAt', DateTime, default=dt.datetime.now)
    SchemaVersion: Mapped[Optional[str]] = col('SchemaVersion', String(10), default='v1')
    ContainsPII: Mapped[bool] = col('ContainsPII', Boolean, default=False)
    RetentionClass: Mapped[str] = col('RetentionClass', String(10), default='WARM')
    DerivedFromObjectID: Mapped[Optional[int]] = col('DerivedFromObjectID', fk('DataLakeObject.ObjectID'))


class WaferMap(Base):
    __tablename__ = 'wafermap'; __table_args__ = S
    WaferMapID: Mapped[int] = col('WaferMapID', BigInteger, Sequence('wafermap_seq', schema='ods'), primary_key=True)
    WaferID: Mapped[int] = col('WaferID', fk('Wafer.WaferID'))
    TestTime: Mapped[dt.datetime] = col('TestTime', DateTime)
    DieRows: Mapped[int] = col('DieRows', SmallInteger)
    DieCols: Mapped[int] = col('DieCols', SmallInteger)
    GoodDie: Mapped[int] = col('GoodDie', Integer)
    TotalDie: Mapped[int] = col('TotalDie', Integer)
    PatternCode: Mapped[Optional[str]] = col('PatternCode', fk('DefectPattern.PatternCode'))
    LabelSource: Mapped[Optional[str]] = col('LabelSource', String(10))
    LabelConfidence: Mapped[Optional[Decimal]] = col('LabelConfidence', Numeric(4, 3))
    LabelModelID: Mapped[Optional[int]] = col('LabelModelID', fk('MLModel.ModelID'))
    ReviewedBy: Mapped[Optional[int]] = col('ReviewedBy', fk('Employee.EmployeeID'))
    ReviewedAt: Mapped[Optional[dt.datetime]] = col('ReviewedAt', DateTime)
    RawObjectID: Mapped[Optional[int]] = col('RawObjectID', fk('DataLakeObject.ObjectID'))
    ImageObjectID: Mapped[Optional[int]] = col('ImageObjectID', fk('DataLakeObject.ObjectID'))
    wafer: Mapped[Wafer] = relationship(back_populates='maps')
    raw: Mapped[Optional[DataLakeObject]] = relationship(foreign_keys=[RawObjectID])
    image: Mapped[Optional[DataLakeObject]] = relationship(foreign_keys=[ImageObjectID])
    pattern: Mapped[Optional[DefectPattern]] = relationship()


class MaintenanceEvent(Base):
    __tablename__ = 'maintenanceevent'; __table_args__ = S
    MaintEventID: Mapped[int] = col('MaintEventID', Integer, Sequence('maintevent_seq', schema='ods'), primary_key=True)
    EquipmentID: Mapped[int] = col('EquipmentID', fk('Equipment.EquipmentID'))
    ChamberCode: Mapped[Optional[str]] = col('ChamberCode', String(4))
    EventType: Mapped[str] = col('EventType', String(12))
    StartTime: Mapped[dt.datetime] = col('StartTime', DateTime)
    EndTime: Mapped[Optional[dt.datetime]] = col('EndTime', DateTime)
    TechnicianID: Mapped[int] = col('TechnicianID', fk('Employee.EmployeeID'))
    Summary: Mapped[Optional[str]] = col('Summary', String(200))
    ExcursionID: Mapped[Optional[int]] = col('ExcursionID', Integer)
    LogObjectID: Mapped[Optional[int]] = col('LogObjectID', fk('DataLakeObject.ObjectID'))
    SymptomTopic: Mapped[Optional[str]] = col('SymptomTopic', String(60))
    TopicModelID: Mapped[Optional[int]] = col('TopicModelID', fk('MLModel.ModelID'))
    equipment: Mapped[Equipment] = relationship()
    log: Mapped[Optional[DataLakeObject]] = relationship()


# ---------------------------------------------------------------- ML registry and insight feedback
class MLModel(Base):
    __tablename__ = 'mlmodel'; __table_args__ = S
    ModelID: Mapped[int] = col('ModelID', Integer, primary_key=True)
    ModelName: Mapped[str] = col('ModelName', String(40))
    ModelVersion: Mapped[str] = col('ModelVersion', String(10))
    Purpose: Mapped[str] = col('Purpose', String(20))
    Algorithm: Mapped[str] = col('Algorithm', String(60))
    TrainedAt: Mapped[dt.datetime] = col('TrainedAt', DateTime, default=dt.datetime.now)
    TrainingDataObjectID: Mapped[int] = col('TrainingDataObjectID', fk('DataLakeObject.ObjectID'))
    MetricsJSON: Mapped[Optional[str]] = col('MetricsJSON', Text)
    ApprovedBy: Mapped[Optional[int]] = col('ApprovedBy', fk('Employee.EmployeeID'))
    Status: Mapped[str] = col('Status', String(10), default='CANDIDATE')
    ParentModelID: Mapped[Optional[int]] = col('ParentModelID', fk('MLModel.ModelID'))
    ArtifactObjectID: Mapped[Optional[int]] = col('ArtifactObjectID', fk('DataLakeObject.ObjectID'))
    TrainReason: Mapped[Optional[str]] = col('TrainReason', String(120))
    PromotedAt: Mapped[Optional[dt.datetime]] = col('PromotedAt', DateTime)
    artifact: Mapped[Optional[DataLakeObject]] = relationship(foreign_keys=[ArtifactObjectID])
    training_data: Mapped[DataLakeObject] = relationship(foreign_keys=[TrainingDataObjectID])


class LotRiskScore(Base):
    __tablename__ = 'lotriskscore'; __table_args__ = S
    LotID: Mapped[int] = col('LotID', fk('Lot.LotID'), primary_key=True)
    ModelID: Mapped[int] = col('ModelID', fk('MLModel.ModelID'), primary_key=True)
    ScoredAt: Mapped[dt.datetime] = col('ScoredAt', DateTime)
    RiskScore: Mapped[Decimal] = col('RiskScore', Numeric(5, 4))
    TopSensors: Mapped[Optional[str]] = col('TopSensors', String(200))
    ActionTaken: Mapped[Optional[str]] = col('ActionTaken', String(12))
    ReviewDecision: Mapped[Optional[str]] = col('ReviewDecision', String(12))
    ReviewedBy: Mapped[Optional[int]] = col('ReviewedBy', fk('Employee.EmployeeID'))
    ReviewedAt: Mapped[Optional[dt.datetime]] = col('ReviewedAt', DateTime)
    lot: Mapped[Lot] = relationship(back_populates='risk_scores')
    model: Mapped[MLModel] = relationship()


# ---------------------------------------------------------------- pipeline log and audit trail (Part IV)
class PipelineRun(Base):
    __tablename__ = 'pipelinerun'; __table_args__ = S
    PipelineRunID: Mapped[int] = col('PipelineRunID', Integer, primary_key=True)
    StartedAt: Mapped[dt.datetime] = col('StartedAt', DateTime, default=dt.datetime.now)
    FinishedAt: Mapped[Optional[dt.datetime]] = col('FinishedAt', DateTime)
    TriggeredBy: Mapped[str] = col('TriggeredBy', String(20))
    FilesFound: Mapped[int] = col('FilesFound', Integer, default=0)
    FilesLoaded: Mapped[int] = col('FilesLoaded', Integer, default=0)
    FilesRejected: Mapped[int] = col('FilesRejected', Integer, default=0)
    MapsLabeled: Mapped[int] = col('MapsLabeled', Integer, default=0)
    LotsScored: Mapped[int] = col('LotsScored', Integer, default=0)
    NotesTagged: Mapped[int] = col('NotesTagged', Integer, default=0)
    ModelsTrained: Mapped[int] = col('ModelsTrained', Integer, default=0)
    Status: Mapped[str] = col('Status', String(10), default='RUNNING')
    events: Mapped[list['PipelineEvent']] = relationship(back_populates='run', order_by='PipelineEvent.EventID')


class PipelineEvent(Base):
    __tablename__ = 'pipelineevent'; __table_args__ = S
    EventID: Mapped[int] = col('EventID', Integer, primary_key=True)
    PipelineRunID: Mapped[int] = col('PipelineRunID', fk('PipelineRun.PipelineRunID'))
    At: Mapped[dt.datetime] = col('At', DateTime, default=dt.datetime.now)
    Level: Mapped[str] = col('Level', String(5))
    Step: Mapped[str] = col('Step', String(20))
    Message: Mapped[str] = col('Message', String(400))
    run: Mapped[PipelineRun] = relationship(back_populates='events')


class AuditLog(Base):
    __tablename__ = 'auditlog'; __table_args__ = S
    AuditID: Mapped[int] = col('AuditID', Integer, primary_key=True)
    At: Mapped[dt.datetime] = col('At', DateTime, default=dt.datetime.now)
    EmployeeID: Mapped[Optional[int]] = col('EmployeeID', fk('Employee.EmployeeID'))
    Action: Mapped[str] = col('Action', String(30))
    EntityType: Mapped[str] = col('EntityType', String(20))
    EntityID: Mapped[int] = col('EntityID', BigInteger)
    Detail: Mapped[Optional[str]] = col('Detail', String(300))
    employee: Mapped[Optional[Employee]] = relationship()


# ---------------------------------------------------------------- read-only materialized views (denormalized read models)
class LotReview(Base):
    """mv_lot_review: one row per lot with its latest risk score (refreshed by the pipeline)"""
    __tablename__ = 'mv_lot_review'; __table_args__ = S
    LotID: Mapped[int] = col('LotID', Integer, primary_key=True)
    LotCode: Mapped[str] = col('LotCode', String(20))
    ProductCode: Mapped[str] = col('ProductCode', String(20))
    TestTime: Mapped[dt.datetime] = col('TestTime', DateTime)
    InlineFail: Mapped[bool] = col('InlineFail', Boolean)
    SortYieldPct: Mapped[Optional[Decimal]] = col('SortYieldPct', Numeric(5, 2))
    PatternedWafers: Mapped[int] = col('PatternedWafers', BigInteger)
    ModelID: Mapped[Optional[int]] = col('ModelID', Integer)
    RiskScore: Mapped[Optional[Decimal]] = col('RiskScore', Numeric(5, 4))
    TopSensors: Mapped[Optional[str]] = col('TopSensors', String(200))
    ActionTaken: Mapped[Optional[str]] = col('ActionTaken', String(12))
    ReviewDecision: Mapped[Optional[str]] = col('ReviewDecision', String(12))


class WeeklyQuality(Base):
    __tablename__ = 'mv_weekly_quality'; __table_args__ = S
    WeekStart: Mapped[dt.date] = col('WeekStart', Date, primary_key=True)
    ProductCode: Mapped[str] = col('ProductCode', String(20), primary_key=True)
    Lots: Mapped[int] = col('Lots', BigInteger)
    FailLots: Mapped[int] = col('FailLots', BigInteger)
    FailPct: Mapped[Decimal] = col('FailPct', Numeric)
    AvgYield: Mapped[Optional[Decimal]] = col('AvgYield', Numeric)


# ---------------------------------------------------------------- engine / session
_engine = None


def engine(url=None):
    global _engine
    if _engine is None or url:
        _engine = create_engine(url or DB_URL, pool_size=5, pool_pre_ping=True)
    return _engine


def session():
    return sessionmaker(bind=engine(), expire_on_commit=False)()

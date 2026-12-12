"""Settings for the FabSight application and data pipeline.   Author: Susan Lin, CSCI-GA.2433-001"""
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
LAKE = os.environ.get('FABSIGHT_LAKE', os.path.join(ROOT, 'lake'))          # local mirror of the bucket
BUCKET = 'gs://fabsight-lake-susan'
LANDING = os.path.join(LAKE, 'landing')                                     # new files arrive here
QUARANTINE = os.path.join(LAKE, 'quarantine')                               # files that fail quality checks
# SQLAlchemy URL. Default: local PostgreSQL (Postgres.app) through its socket, database "fabsight".
# Cloud SQL example: postgresql+psycopg://user:password@10.0.0.5/fabsight
DB_URL = os.environ.get('FABSIGHT_DB_URL', 'postgresql+psycopg:///fabsight')

# Re-training rules (the pipeline checks them after every run)
RETRAIN_MIN_NEW_LABELS = 150     # Model A: engineer-confirmed wafer maps added since the active version
RETRAIN_MIN_NEW_NOTES = 15       # Model B: new repair notes since the active version
RETRAIN_MIN_NEW_LOTS = 200       # Model C: new tested lots since the active version
PROMOTE_MIN_GAIN = 0.01          # a retrained model replaces the active one only if its test metric is at least this much better
RISK_FLAG_SHARE = 0.10           # Model C flags the 10% most unusual lots (threshold set on its training lots)


def lake_path(uri):
    """gs://bucket/zone/... -> local file path"""
    return os.path.join(LAKE, uri.replace(BUCKET + '/', ''))


def lake_uri(rel):
    return f'{BUCKET}/{rel}'

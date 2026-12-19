"""Absolute repository paths shared by the API, training and maintenance commands."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
FRONTEND = ROOT / 'frontend'
ARTIFACTS = ROOT / 'artifacts'
CACHE = ARTIFACTS / 'cache'
MODELS = ARTIFACTS / 'models'
METRICS = ARTIFACTS / 'metrics'
JOBS = ARTIFACTS / 'jobs'
FILINGS = ARTIFACTS / 'filings'

for directory in (CACHE, MODELS, METRICS, JOBS, FILINGS):
    directory.mkdir(exist_ok=True, parents=True)

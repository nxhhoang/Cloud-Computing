"""Make the training package and lambdas/ingest importable for the contract tests."""

import pathlib
import sys

TRAINING_DIR = pathlib.Path(__file__).resolve().parents[1]
INGEST_DIR = TRAINING_DIR.parent / "lambdas" / "ingest"

for path in (str(TRAINING_DIR), str(INGEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

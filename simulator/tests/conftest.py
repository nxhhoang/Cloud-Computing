"""Add the simulator package and lambdas/ingest to sys.path."""

import pathlib
import sys

SIMULATOR_DIR = pathlib.Path(__file__).resolve().parents[1]
INGEST_DIR = SIMULATOR_DIR.parent / "lambdas" / "ingest"

for path in (str(SIMULATOR_DIR), str(INGEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

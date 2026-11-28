"""Add the parent directory (lambdas/retrain) to sys.path so `import handler` works."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))

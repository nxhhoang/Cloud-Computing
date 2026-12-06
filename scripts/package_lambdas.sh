#!/usr/bin/env bash
# Package the Lambda functions (or one specific function) for Terraform to zip.
# Result: lambdas/<fn>/.build/ containing handler.py + Linux-compatible dependencies.
# Terraform (iac/modules/lambda, archive_file) zips this directory at apply time.
#
# Usage:
#   ./scripts/package_lambdas.sh              # package all 3 functions
#   ./scripts/package_lambdas.sh ingest        # just one function
#
# Notes:
#   - pip downloads manylinux2014 wheels (Lambda runs Amazon Linux), so this
#     works on Windows too
#   - boto3 is excluded because the Lambda runtime already provides it (smaller zip)
#   - the resulting zip (~180MB unzipped, including sklearn + scipy + numpy) stays
#     within the 250MB Lambda limit

set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_VERSION="${PYTHON_VERSION:-3.12}"

if [ $# -eq 0 ]; then
  FUNCS=(ingest query)
else
  FUNCS=("$@")
fi

for fn in "${FUNCS[@]}"; do
  src="lambdas/$fn"
  build="$src/.build"
  [ -f "$src/handler.py" ] || { echo "ERROR: $src/handler.py not found"; exit 1; }

  echo "== Packaging $fn =="
  rm -rf "$build"
  mkdir -p "$build"
  cp "$src/handler.py" "$build/"

  if [ -f "$src/requirements.txt" ]; then
    # drop boto3 lines (bundled with the runtime) and comments/blank lines
    deps=$(grep -vE '^[[:space:]]*(boto3|#|$)' "$src/requirements.txt" || true)
    if [ -n "$deps" ]; then
      pip install $deps \
        -t "$build" \
        --platform manylinux2014_x86_64 \
        --implementation cp \
        --python-version "$PYTHON_VERSION" \
        --only-binary=:all: \
        --no-compile
    fi
  fi

# Drop bytecode caches shipped/created inside the package. Keep the
# libraries' own test modules: numpy imports numpy._core.tests at runtime,
# so deleting "tests" directories breaks the Lambda on cold start.
find "$build" -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
find "$build" -name '*.pyc' -delete 2>/dev/null || true

echo "OK: $build"
done

echo "Done. Next: make infra (Terraform will zip the .build directories)"

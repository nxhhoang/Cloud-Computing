#!/usr/bin/env bash
# Chay thu handler Lambda cuc bo voi event mau (khong can deploy).
# Cach dung: ./scripts/local_invoke.sh ingest tests/event_sample.json
set -euo pipefail
cd "$(dirname "$0")/.."

FUNC="${1:?Cach dung: local_invoke.sh <ingest|query|retrain> [event.json]}"
EVENT="${2:-}"

cd "lambdas/$FUNC"
if [ -n "$EVENT" ]; then
  python -c "import json,handler; print(json.dumps(handler.handler(json.load(open('$EVENT')), None)))"
else
  python -c "import json,handler; print(json.dumps(handler.handler({}, None)))"
fi

#!/usr/bin/env bash
# Invoke a Lambda handler locally with a sample event (no deployment needed).
# Usage: ./scripts/local_invoke.sh ingest tests/event_sample.json
set -euo pipefail
cd "$(dirname "$0")/.."

FUNC="${1:?Usage: local_invoke.sh <ingest|query|retrain> [event.json]}"
EVENT="${2:-}"

cd "lambdas/$FUNC"
if [ -n "$EVENT" ]; then
  python -c "import json,handler; print(json.dumps(handler.handler(json.load(open('$EVENT')), None)))"
else
  python -c "import json,handler; print(json.dumps(handler.handler({}, None)))"
fi

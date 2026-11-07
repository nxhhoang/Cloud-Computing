#!/usr/bin/env bash
# Sync dashboard tinh len S3 va in URL website (FR-09).
set -euo pipefail
cd "$(dirname "$0")/.."

# TODO: doc DASHBOARD_BUCKET tu .env
DASHBOARD_BUCKET="${DASHBOARD_BUCKET:-skab-dashboard-<suffix>}"

aws s3 sync dashboard/ "s3://$DASHBOARD_BUCKET" --delete
echo "Dashboard URL: http://$DASHBOARD_BUCKET.s3-website-<region>.amazonaws.com/"

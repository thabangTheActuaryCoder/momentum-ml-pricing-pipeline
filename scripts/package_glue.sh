#!/usr/bin/env bash
#
# Package the Glue Python Shell job for upload to S3.
#
# Usage:  bash scripts/package_glue.sh
# Output: dist/glue_job.zip  (upload to s3://momentum-group-pricing/scripts/)
#
# The zip contains:
#   glue_job.py   — the Glue entry point
#   pricing.py    — the shared pricing module
#
# Glue Python Shell jobs run a single .py file but can reference extra
# files via the --extra-py-files job parameter.  We upload pricing.py
# separately and point --extra-py-files at its S3 location.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
DIST_DIR="$PROJECT_DIR/dist"

echo "==> Packaging Glue job..."

rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"

# Copy the entry point
cp "$PROJECT_DIR/src/glue_job.py" "$DIST_DIR/glue_job.py"

# Copy the shared pricing module (referenced via --extra-py-files)
cp "$PROJECT_DIR/src/pricing.py" "$DIST_DIR/pricing.py"

echo "==> Package ready in $DIST_DIR/"
echo ""
echo "Upload to S3:"
echo "  aws s3 cp $DIST_DIR/glue_job.py s3://momentum-group-pricing/scripts/glue_job.py"
echo "  aws s3 cp $DIST_DIR/pricing.py  s3://momentum-group-pricing/scripts/pricing.py"
echo ""
echo "Then configure the Glue job:"
echo "  Script location:    s3://momentum-group-pricing/scripts/glue_job.py"
echo "  Extra Python files: s3://momentum-group-pricing/scripts/pricing.py"

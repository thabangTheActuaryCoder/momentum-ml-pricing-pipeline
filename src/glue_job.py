"""
AWS Glue Python Shell job for weekly batch pricing.

Triggered by Step Functions every Friday at 06:00 SAST.
Reads policies and rates from S3, prices each policy, writes results
back to S3 partitioned by run date, and reports errors.

Glue job parameters (passed via Step Functions):
    --BUCKET          S3 bucket name
    --POLICIES_KEY    Key for the policies CSV
    --RATES_KEY       Key for the rate table CSV
    --RUN_DATE        ISO date string (YYYY-MM-DD) for partitioning output
"""

import csv
import io
import json
import sys
from datetime import datetime

import boto3
from awsglue.utils import getResolvedOptions

# The pricing module is uploaded alongside this script in the Glue package
from pricing import (
    load_policies_from_string,
    load_rates_from_string,
    price_batch,
)

# ---------------------------------------------------------------------------
# Resolve job parameters
# ---------------------------------------------------------------------------

args = getResolvedOptions(sys.argv, [
    "BUCKET",
    "POLICIES_KEY",
    "RATES_KEY",
    "RUN_DATE",
])

BUCKET = args["BUCKET"]
POLICIES_KEY = args["POLICIES_KEY"]
RATES_KEY = args["RATES_KEY"]
RUN_DATE = args["RUN_DATE"]

s3 = boto3.client("s3")

# ---------------------------------------------------------------------------
# 1. Read inputs from S3
# ---------------------------------------------------------------------------

print(f"Reading policies from s3://{BUCKET}/{POLICIES_KEY}")
policies_csv = s3.get_object(Bucket=BUCKET, Key=POLICIES_KEY)["Body"].read().decode("utf-8")
policies = load_policies_from_string(policies_csv)
print(f"  Loaded {len(policies)} policies")

print(f"Reading rates from s3://{BUCKET}/{RATES_KEY}")
rates_csv = s3.get_object(Bucket=BUCKET, Key=RATES_KEY)["Body"].read().decode("utf-8")
rates = load_rates_from_string(rates_csv)
print(f"  Loaded {len(rates)} rate rows")

# ---------------------------------------------------------------------------
# 2. Price the batch
# ---------------------------------------------------------------------------

run_timestamp = datetime.utcnow().isoformat(timespec="seconds") + "Z"
results = price_batch(policies, rates, run_timestamp)

ok_results = [r for r in results if r.status == "OK"]
error_results = [r for r in results if r.status == "ERROR"]

print(f"  Priced: {len(ok_results)} OK, {len(error_results)} ERROR")

# ---------------------------------------------------------------------------
# 3. Write successful prices to S3  (the published report)
# ---------------------------------------------------------------------------

output_key = f"output/prices/run_date={RUN_DATE}/prices.csv"

header = [
    "policy_id", "group_name", "cover_amount", "rate_per_thousand",
    "annual_premium", "renewal_date", "rate_version", "priced_at", "status",
]
buf = io.StringIO()
writer = csv.DictWriter(buf, fieldnames=header, extrasaction="ignore")
writer.writeheader()
for r in ok_results:
    writer.writerow(r.to_dict())

s3.put_object(
    Bucket=BUCKET,
    Key=output_key,
    Body=buf.getvalue().encode("utf-8"),
    ContentType="text/csv",
)
print(f"  Wrote {len(ok_results)} prices to s3://{BUCKET}/{output_key}")

# ---------------------------------------------------------------------------
# 4. Write errors to a separate key (never mixed into the report)
# ---------------------------------------------------------------------------

if error_results:
    error_key = f"output/errors/run_date={RUN_DATE}/errors.json"
    error_payload = json.dumps(
        [r.to_dict() for r in error_results],
        indent=2,
    )
    s3.put_object(
        Bucket=BUCKET,
        Key=error_key,
        Body=error_payload.encode("utf-8"),
        ContentType="application/json",
    )
    print(f"  Wrote {len(error_results)} errors to s3://{BUCKET}/{error_key}")

# ---------------------------------------------------------------------------
# 5. Write a manifest for Step Functions to inspect
# ---------------------------------------------------------------------------

manifest = {
    "run_date": RUN_DATE,
    "run_timestamp": run_timestamp,
    "total_policies": len(results),
    "ok_count": len(ok_results),
    "error_count": len(error_results),
    "output_key": output_key,
    "error_policy_ids": [r.policy_id for r in error_results],
}
manifest_key = f"output/manifests/run_date={RUN_DATE}/manifest.json"
s3.put_object(
    Bucket=BUCKET,
    Key=manifest_key,
    Body=json.dumps(manifest, indent=2).encode("utf-8"),
    ContentType="application/json",
)
print(f"  Manifest at s3://{BUCKET}/{manifest_key}")

# ---------------------------------------------------------------------------
# 6. Signal outcome to Step Functions via stdout (Glue captures this)
# ---------------------------------------------------------------------------

# Step Functions reads the Glue job's output arguments.
# We write the manifest to a known key; the state machine reads it.
print(f"\nRUN_COMPLETE: {json.dumps(manifest)}")

if error_results:
    # Exit 0 so the Glue job itself succeeds.  Step Functions reads the
    # manifest and branches to the alert path based on error_count > 0.
    print("WARNING: Some policies had pricing errors (see errors key).")

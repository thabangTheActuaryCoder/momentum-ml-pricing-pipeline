"""
AWS Lambda handler for real-time broker quotes.

Reuses the same pricing.py module as the Glue batch job.
Receives a single policy via API Gateway, looks up the rate from S3,
and returns the priced result immediately.

Environment variables:
    BUCKET      S3 bucket name
    RATES_KEY   Key for the rate table CSV
"""

import json
import os
from datetime import date, datetime
from decimal import Decimal

import boto3

from pricing import (
    Policy,
    load_rates_from_string,
    price_policy,
)

s3 = boto3.client("s3")

# Cache the rate table in the Lambda execution environment so that
# repeated invocations within the same container do not re-read S3.
_cached_rates = None
_cache_timestamp = None
CACHE_TTL_SECONDS = 300  # 5 minutes


def _get_rates():
    """Load rates from S3 with a simple TTL cache."""
    global _cached_rates, _cache_timestamp
    now = datetime.utcnow()
    if (
        _cached_rates is not None
        and _cache_timestamp is not None
        and (now - _cache_timestamp).total_seconds() < CACHE_TTL_SECONDS
    ):
        return _cached_rates

    bucket = os.environ["BUCKET"]
    rates_key = os.environ["RATES_KEY"]
    csv_text = s3.get_object(Bucket=bucket, Key=rates_key)["Body"].read().decode("utf-8")
    _cached_rates = load_rates_from_string(csv_text)
    _cache_timestamp = now
    return _cached_rates


def handler(event, context):
    """
    API Gateway proxy integration handler.

    Expected JSON body:
    {
        "policy_id": "QUOTE-20250207-001",
        "group_name": "Ad-hoc Broker Quote",
        "province": "GP",
        "industry_code": "B05",
        "scheme_type": "employer",
        "cover_amount": 10000000,
        "lives_covered": 342,
        "renewal_date": "2025-02-07"
    }
    """
    try:
        body = json.loads(event.get("body", "{}"))

        policy = Policy(
            policy_id=body["policy_id"],
            group_name=body["group_name"],
            province=body.get("province", ""),
            industry_code=body["industry_code"],
            cover_amount=int(body["cover_amount"]),
            lives_covered=int(body.get("lives_covered", 0)),
            renewal_date=date.fromisoformat(body["renewal_date"]),
            scheme_type=body["scheme_type"],
        )

        rates = _get_rates()
        run_timestamp = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        result = price_policy(policy, rates, run_timestamp)

        return {
            "statusCode": 200 if result.status == "OK" else 422,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(result.to_dict()),
        }

    except (KeyError, ValueError, json.JSONDecodeError) as exc:
        return {
            "statusCode": 400,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": f"Bad request: {exc}"}),
        }
    except Exception as exc:
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": f"Internal error: {exc}"}),
        }

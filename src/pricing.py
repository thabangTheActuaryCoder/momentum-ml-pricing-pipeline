"""
Core pricing logic for group life insurance.

Premium formula (matches the Excel workbook):
    annual_premium = (cover_amount / 1000) * rate_per_thousand

The rate is looked up from an effective-dated rate table using the
policy's renewal date, industry code and scheme type.  This module
is used identically by:
  - pytest (local verification against Excel)
  - AWS Glue (weekly batch)
  - AWS Lambda (on-demand broker quotes)
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import os
from dataclasses import dataclass, asdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Domain objects
# ---------------------------------------------------------------------------

@dataclass
class Policy:
    policy_id: str
    group_name: str
    province: str
    industry_code: str
    cover_amount: int
    lives_covered: int
    renewal_date: date
    scheme_type: str


@dataclass
class Rate:
    industry_code: str
    scheme_type: str
    rate_per_thousand: Decimal
    effective_from: date
    effective_to: date
    version: str
    approved_by: str


@dataclass
class PricingResult:
    policy_id: str
    group_name: str
    cover_amount: int
    rate_per_thousand: Decimal
    annual_premium: Decimal
    renewal_date: date
    rate_version: str
    priced_at: str  # ISO timestamp
    status: str  # "OK" or "ERROR"
    error_message: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        # Convert types for JSON / CSV serialisation
        d["cover_amount"] = int(d["cover_amount"])
        d["rate_per_thousand"] = str(d["rate_per_thousand"])
        d["annual_premium"] = str(d["annual_premium"])
        d["renewal_date"] = str(d["renewal_date"])
        return d


# ---------------------------------------------------------------------------
# Rate lookup
# ---------------------------------------------------------------------------

class RateNotFoundError(Exception):
    """No approved rate covers this policy on its renewal date."""
    pass


def load_rates_from_csv(csv_path: str | Path) -> list[Rate]:
    """Read the effective-dated rate table from a local CSV file."""
    rates: list[Rate] = []
    with open(csv_path, newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            rates.append(Rate(
                industry_code=row["industry_code"].strip(),
                scheme_type=row["scheme_type"].strip(),
                rate_per_thousand=Decimal(row["rate_per_thousand"].strip()),
                effective_from=date.fromisoformat(row["effective_from"].strip()),
                effective_to=date.fromisoformat(row["effective_to"].strip()),
                version=row["version"].strip(),
                approved_by=row["approved_by"].strip(),
            ))
    return rates


def load_rates_from_string(csv_text: str) -> list[Rate]:
    """Read rates from a CSV string (used when fetching from S3)."""
    rates: list[Rate] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        rates.append(Rate(
            industry_code=row["industry_code"].strip(),
            scheme_type=row["scheme_type"].strip(),
            rate_per_thousand=Decimal(row["rate_per_thousand"].strip()),
            effective_from=date.fromisoformat(row["effective_from"].strip()),
            effective_to=date.fromisoformat(row["effective_to"].strip()),
            version=row["version"].strip(),
            approved_by=row["approved_by"].strip(),
        ))
    return rates


def lookup_rate(
    rates: list[Rate],
    industry_code: str,
    scheme_type: str,
    as_at: date,
) -> Rate:
    """
    Find the unique rate row whose effective window contains `as_at`.

    Raises RateNotFoundError if no row matches or if multiple rows overlap
    (the rate table must have non-overlapping windows per key).
    """
    matches = [
        r for r in rates
        if r.industry_code == industry_code
        and r.scheme_type == scheme_type
        and r.effective_from <= as_at <= r.effective_to
    ]
    if len(matches) == 0:
        raise RateNotFoundError(
            f"No approved rate for industry={industry_code}, "
            f"scheme={scheme_type} on {as_at}"
        )
    if len(matches) > 1:
        raise RateNotFoundError(
            f"Overlapping rates for industry={industry_code}, "
            f"scheme={scheme_type} on {as_at}: "
            f"{[m.version for m in matches]}"
        )
    return matches[0]


# ---------------------------------------------------------------------------
# Premium calculation
# ---------------------------------------------------------------------------

def calculate_premium(cover_amount: int, rate_per_thousand: Decimal) -> Decimal:
    """
    annual_premium = (cover_amount / 1000) * rate_per_thousand

    Uses banker's rounding to two decimal places (cents), matching
    the Excel ROUND(..., 2) convention.
    """
    raw = (Decimal(cover_amount) / Decimal(1000)) * rate_per_thousand
    return raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# End-to-end pricing
# ---------------------------------------------------------------------------

def price_policy(policy: Policy, rates: list[Rate], run_timestamp: str) -> PricingResult:
    """
    Price a single policy.  Returns a PricingResult with status "OK" or
    "ERROR".  Never raises — errors are captured so the batch can continue
    and report failures separately.
    """
    try:
        rate = lookup_rate(
            rates,
            policy.industry_code,
            policy.scheme_type,
            policy.renewal_date,
        )
        premium = calculate_premium(policy.cover_amount, rate.rate_per_thousand)
        return PricingResult(
            policy_id=policy.policy_id,
            group_name=policy.group_name,
            cover_amount=policy.cover_amount,
            rate_per_thousand=rate.rate_per_thousand,
            annual_premium=premium,
            renewal_date=policy.renewal_date,
            rate_version=rate.version,
            priced_at=run_timestamp,
            status="OK",
        )
    except RateNotFoundError as exc:
        return PricingResult(
            policy_id=policy.policy_id,
            group_name=policy.group_name,
            cover_amount=policy.cover_amount,
            rate_per_thousand=Decimal(0),
            annual_premium=Decimal(0),
            renewal_date=policy.renewal_date,
            rate_version="MISSING",
            priced_at=run_timestamp,
            status="ERROR",
            error_message=str(exc),
        )


def load_policies_from_csv(csv_path: str | Path) -> list[Policy]:
    """Read the policy file from a local CSV."""
    policies: list[Policy] = []
    with open(csv_path, newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            policies.append(Policy(
                policy_id=row["policy_id"].strip(),
                group_name=row["group_name"].strip(),
                province=row["province"].strip(),
                industry_code=row["industry_code"].strip(),
                cover_amount=int(row["cover_amount"].strip()),
                lives_covered=int(row["lives_covered"].strip()),
                renewal_date=date.fromisoformat(row["renewal_date"].strip()),
                scheme_type=row["scheme_type"].strip(),
            ))
    return policies


def load_policies_from_string(csv_text: str) -> list[Policy]:
    """Read policies from a CSV string (used when fetching from S3)."""
    policies: list[Policy] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        policies.append(Policy(
            policy_id=row["policy_id"].strip(),
            group_name=row["group_name"].strip(),
            province=row["province"].strip(),
            industry_code=row["industry_code"].strip(),
            cover_amount=int(row["cover_amount"].strip()),
            lives_covered=int(row["lives_covered"].strip()),
            renewal_date=date.fromisoformat(row["renewal_date"].strip()),
            scheme_type=row["scheme_type"].strip(),
        ))
    return policies


def price_batch(
    policies: list[Policy],
    rates: list[Rate],
    run_timestamp: str | None = None,
) -> list[PricingResult]:
    """Price every policy in the batch.  Returns all results (OK and ERROR)."""
    if run_timestamp is None:
        run_timestamp = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    return [price_policy(p, rates, run_timestamp) for p in policies]

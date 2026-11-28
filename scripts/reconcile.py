"""
Reconciliation script: compare Python pricing output against Excel.

Usage:
    python scripts/reconcile.py data/policies.csv data/rate_table.csv excel_output.csv

Reads the Excel team's exported CSV (columns: policy_id, annual_premium)
and compares it row-by-row against the Python pricing engine.  Reports
any mismatches for actuarial review.
"""

import csv
import sys
from decimal import Decimal
from pathlib import Path

# Add project root to path so we can import src.pricing
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pricing import (
    load_policies_from_csv,
    load_rates_from_csv,
    price_batch,
)


def main():
    if len(sys.argv) != 4:
        print("Usage: python scripts/reconcile.py <policies.csv> <rate_table.csv> <excel_output.csv>")
        sys.exit(1)

    policies_path, rates_path, excel_path = sys.argv[1], sys.argv[2], sys.argv[3]

    # Price with Python
    policies = load_policies_from_csv(policies_path)
    rates = load_rates_from_csv(rates_path)
    results = price_batch(policies, rates, "reconciliation-run")
    python_prices = {r.policy_id: r.annual_premium for r in results if r.status == "OK"}

    # Read Excel output
    excel_prices = {}
    with open(excel_path, newline="") as fh:
        for row in csv.DictReader(fh):
            pid = row["policy_id"].strip()
            premium = Decimal(row["annual_premium"].strip())
            excel_prices[pid] = premium

    # Compare
    all_ids = sorted(set(python_prices.keys()) | set(excel_prices.keys()))
    mismatches = 0

    print(f"{'Policy ID':<20} {'Python':>14} {'Excel':>14} {'Match':>7}")
    print("-" * 60)

    for pid in all_ids:
        py_val = python_prices.get(pid)
        xl_val = excel_prices.get(pid)

        if py_val is None:
            print(f"{pid:<20} {'ERROR':>14} {str(xl_val):>14} {'  NO':>7}")
            mismatches += 1
        elif xl_val is None:
            print(f"{pid:<20} {str(py_val):>14} {'MISSING':>14} {'  NO':>7}")
            mismatches += 1
        elif py_val != xl_val:
            print(f"{pid:<20} {str(py_val):>14} {str(xl_val):>14} {'  NO':>7}")
            mismatches += 1
        else:
            print(f"{pid:<20} {str(py_val):>14} {str(xl_val):>14} {'  YES':>7}")

    print("-" * 60)
    print(f"Total: {len(all_ids)} policies, {mismatches} mismatches")

    if mismatches > 0:
        print("\nACTION REQUIRED: Resolve mismatches before actuarial sign-off.")
        sys.exit(1)
    else:
        print("\nAll premiums match. Ready for actuarial sign-off.")
        sys.exit(0)


if __name__ == "__main__":
    main()

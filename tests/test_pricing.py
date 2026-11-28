"""
Tests that reproduce the Excel pricing workbook exactly.

Run:  pytest tests/ -v
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from src.pricing import (
    Policy,
    Rate,
    RateNotFoundError,
    calculate_premium,
    load_policies_from_csv,
    load_rates_from_csv,
    lookup_rate,
    price_batch,
    price_policy,
)

DATA = Path(__file__).resolve().parent.parent / "data"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def rates():
    return load_rates_from_csv(DATA / "rate_table.csv")


@pytest.fixture
def policies():
    return load_policies_from_csv(DATA / "policies.csv")


@pytest.fixture
def mining_policy():
    """GRP-2025-0012: R10 million cover, industry B05, employer scheme."""
    return Policy(
        policy_id="GRP-2025-0012",
        group_name="Limpopo Mining Cooperative",
        province="LP",
        industry_code="B05",
        cover_amount=10_000_000,
        lives_covered=342,
        renewal_date=date(2025, 2, 7),
        scheme_type="employer",
    )


# ---------------------------------------------------------------------------
# 1.  Reproduce the R24,000 Excel result
# ---------------------------------------------------------------------------

class TestExcelReproduction:
    """
    Excel formula:  =ROUND((C2/1000)*VLOOKUP(...), 2)
    For GRP-2025-0012:  =ROUND((10000000/1000)*2.40, 2) = 24000.00
    """

    def test_premium_formula(self):
        result = calculate_premium(10_000_000, Decimal("2.40"))
        assert result == Decimal("24000.00")

    def test_rate_lookup_before_change(self, rates):
        rate = lookup_rate(rates, "B05", "employer", date(2025, 2, 7))
        assert rate.rate_per_thousand == Decimal("2.40")
        assert rate.version == "v2024.1"

    def test_full_pricing_gives_24000(self, rates, mining_policy):
        result = price_policy(mining_policy, rates, "2025-01-31T06:00:00Z")
        assert result.status == "OK"
        assert result.annual_premium == Decimal("24000.00")
        assert result.rate_version == "v2024.1"


# ---------------------------------------------------------------------------
# 2.  Rate change takes effect on the renewal date
# ---------------------------------------------------------------------------

class TestRateChange:
    """
    B05 employer rate changes from R2.40 to R2.55 on 2025-07-01.
    A policy renewing on 2025-07-01 picks up the new rate.
    Expected premium: (10,000,000 / 1,000) * 2.55 = R25,500.00
    """

    def test_new_rate_on_effective_date(self, rates):
        rate = lookup_rate(rates, "B05", "employer", date(2025, 7, 1))
        assert rate.rate_per_thousand == Decimal("2.55")
        assert rate.version == "v2025.1"

    def test_old_rate_day_before(self, rates):
        rate = lookup_rate(rates, "B05", "employer", date(2025, 6, 30))
        assert rate.rate_per_thousand == Decimal("2.40")
        assert rate.version == "v2024.1"

    def test_premium_at_new_rate(self, rates):
        policy = Policy(
            policy_id="GRP-2025-0012",
            group_name="Limpopo Mining Cooperative",
            province="LP",
            industry_code="B05",
            cover_amount=10_000_000,
            lives_covered=342,
            renewal_date=date(2025, 7, 1),
            scheme_type="employer",
        )
        result = price_policy(policy, rates, "2025-06-27T06:00:00Z")
        assert result.status == "OK"
        assert result.annual_premium == Decimal("25500.00")
        assert result.rate_version == "v2025.1"


# ---------------------------------------------------------------------------
# 3.  Missing rate produces an error, not a crash
# ---------------------------------------------------------------------------

class TestMissingRate:

    def test_lookup_raises(self, rates):
        with pytest.raises(RateNotFoundError):
            lookup_rate(rates, "X99", "employer", date(2025, 2, 7))

    def test_price_policy_captures_error(self, rates):
        policy = Policy(
            policy_id="GRP-MISSING",
            group_name="Unknown Corp",
            province="GP",
            industry_code="X99",
            cover_amount=1_000_000,
            lives_covered=10,
            renewal_date=date(2025, 2, 7),
            scheme_type="employer",
        )
        result = price_policy(policy, rates, "2025-01-31T06:00:00Z")
        assert result.status == "ERROR"
        assert "X99" in result.error_message
        assert result.annual_premium == Decimal("0")


# ---------------------------------------------------------------------------
# 4.  Full batch prices all five sample policies
# ---------------------------------------------------------------------------

class TestBatchPricing:

    def test_all_five_policies_priced(self, rates, policies):
        results = price_batch(policies, rates, "2025-01-31T06:00:00Z")
        assert len(results) == 5
        assert all(r.status == "OK" for r in results)

    def test_known_premiums(self, rates, policies):
        """Verify each policy against hand-calculated values."""
        results = {r.policy_id: r for r in price_batch(policies, rates, "2025-01-31T06:00:00Z")}
        # (10,000,000 / 1000) * 2.40 = 24,000.00
        assert results["GRP-2025-0012"].annual_premium == Decimal("24000.00")
        # (5,000,000 / 1000) * 3.10 = 15,500.00
        assert results["GRP-2025-0045"].annual_premium == Decimal("15500.00")
        # (2,500,000 / 1000) * 1.80 = 4,500.00
        assert results["GRP-2025-0078"].annual_premium == Decimal("4500.00")
        # (15,000,000 / 1000) * 2.90 = 43,500.00
        assert results["GRP-2025-0091"].annual_premium == Decimal("43500.00")
        # (750,000 / 1000) * 2.20 = 1,650.00
        assert results["GRP-2025-0103"].annual_premium == Decimal("1650.00")


# ---------------------------------------------------------------------------
# 5.  Rounding edge case
# ---------------------------------------------------------------------------

class TestRounding:

    def test_fractional_premium_rounds_correctly(self):
        """(1,234,567 / 1000) * 2.40 = 2,962.9608 -> R2,962.96"""
        result = calculate_premium(1_234_567, Decimal("2.40"))
        assert result == Decimal("2962.96")

    def test_half_cent_rounds_up(self):
        """Banker's rounding: 0.005 -> 0.00 (even), 0.015 -> 0.02."""
        # 2500 / 1000 * 3.006 = 7.515 -> rounds to 7.52 (ROUND_HALF_UP)
        result = calculate_premium(2_500, Decimal("3.006"))
        assert result == Decimal("7.52")

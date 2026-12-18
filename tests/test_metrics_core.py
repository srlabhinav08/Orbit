import unittest
from datetime import date
from decimal import Decimal

from app.metrics.core import (
    FinancialObservation,
    current_ratio,
    growth_rate,
    margin,
    net_debt,
)


def obs(
    observation_id, metric_key, value, *, basis="consolidated",
    start=date(2025, 4, 1), end=date(2025, 6, 30), context="duration",
    unit="INR crore", status="reported", period_kind="quarter",
):
    return FinancialObservation(
        observation_id=observation_id, company_id="company-1", metric_key=metric_key,
        value=None if value is None else Decimal(str(value)), currency="INR", unit=unit,
        period_start=start, period_end=end, period_kind=period_kind,
        accounting_basis=basis, context=context, status=status,
    )


class MetricCoreTests(unittest.TestCase):
    def test_margin_is_calculated_and_has_provenance(self):
        result = margin(obs("profit-1", "operating_profit", 150), obs("revenue-1", "revenue", 1000), metric_key="operating_margin")
        self.assertEqual(result.value, Decimal("15.0"))
        self.assertEqual(result.status, "calculated")
        self.assertEqual(result.input_observation_ids, ("profit-1", "revenue-1"))

    def test_zero_denominator_is_not_meaningful(self):
        result = margin(obs("p", "profit", 10), obs("r", "revenue", 0), metric_key="margin")
        self.assertIsNone(result.value)
        self.assertEqual(result.status, "not_meaningful")

    def test_missing_is_not_zero(self):
        result = margin(obs("p", "profit", None, status="not_disclosed"), obs("r", "revenue", 100), metric_key="margin")
        self.assertIsNone(result.value)
        self.assertEqual(result.status, "unavailable")
        self.assertIn("not_disclosed", result.reason)

    def test_consolidated_and_standalone_cannot_be_mixed(self):
        result = margin(obs("p", "profit", 10), obs("r", "revenue", 100, basis="standalone"), metric_key="margin")
        self.assertEqual(result.status, "unavailable")
        self.assertIn("Cannot mix", result.reason)

    def test_different_periods_cannot_be_mixed_for_margin(self):
        result = margin(obs("p", "profit", 10), obs("r", "revenue", 100, start=date(2025, 1, 1)), metric_key="margin")
        self.assertEqual(result.status, "unavailable")
        self.assertIn("different reporting periods", result.reason)

    def test_growth_calculates_comparable_quarters(self):
        prior = obs("p0", "revenue", 100, start=date(2024, 4, 1), end=date(2024, 6, 30))
        current = obs("p1", "revenue", 125, start=date(2025, 4, 1), end=date(2025, 6, 30))
        result = growth_rate(current, prior, metric_key="revenue_growth")
        self.assertEqual(result.value, Decimal("25.00"))
        self.assertEqual(result.status, "calculated")

    def test_growth_rejects_negative_prior_period(self):
        prior = obs("p0", "revenue", -10, start=date(2024, 4, 1), end=date(2024, 6, 30))
        current = obs("p1", "revenue", 20, start=date(2025, 4, 1), end=date(2025, 6, 30))
        result = growth_rate(current, prior, metric_key="revenue_growth")
        self.assertEqual(result.status, "not_meaningful")

    def test_growth_rejects_different_period_kinds(self):
        prior = obs("p0", "revenue", 100, start=date(2024, 1, 1), end=date(2024, 12, 31), period_kind="annual")
        current = obs("p1", "revenue", 125, start=date(2025, 4, 1), end=date(2025, 6, 30), period_kind="quarter")
        result = growth_rate(current, prior, metric_key="revenue_growth")
        self.assertEqual(result.status, "unavailable")

    def test_net_debt_supports_net_cash(self):
        debt = obs("debt", "borrowings", 80, context="instant")
        cash = obs("cash", "cash_equivalents", 100, context="instant")
        result = net_debt(debt, cash)
        self.assertEqual(result.value, Decimal("-20"))
        self.assertEqual(result.status, "calculated")

    def test_current_ratio_requires_instant_observations(self):
        assets = obs("ca", "current_assets", 250, context="instant")
        liabilities = obs("cl", "current_liabilities", 100, context="instant")
        result = current_ratio(assets, liabilities)
        self.assertEqual(result.value, Decimal("2.5"))

    def test_currency_or_unit_mismatch_is_rejected(self):
        a = obs("a", "assets", 100, context="instant")
        b = obs("b", "liabilities", 20, context="instant", unit="INR lakh")
        result = current_ratio(a, b)
        self.assertEqual(result.status, "unavailable")
        self.assertIn("different currencies or units", result.reason)


if __name__ == "__main__":
    unittest.main()

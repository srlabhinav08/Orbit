import unittest
from datetime import date
from decimal import Decimal

from app.metrics.core import FinancialObservation
from app.metrics.additional import (
    cash_conversion,
    debt_to_equity,
    free_cash_flow,
    interest_coverage,
    return_on_average_balance,
)


def obs(
    oid, key, value, *, basis="consolidated", start=date(2025, 4, 1),
    end=date(2025, 6, 30), context="duration", unit="INR crore",
    status="reported",
):
    return FinancialObservation(
        observation_id=oid, company_id="company-1", metric_key=key,
        value=None if value is None else Decimal(str(value)), currency="INR",
        unit=unit, period_start=start, period_end=end, period_kind="quarter",
        accounting_basis=basis, context=context, status=status,
    )


class AdditionalMetricTests(unittest.TestCase):
    def test_free_cash_flow(self):
        result = free_cash_flow(obs("cfo", "operating_cash_flow", 180),
                                obs("capex", "capex_spend", 100))
        self.assertEqual(result.value, Decimal("80"))

    def test_negative_capex_must_be_normalised(self):
        result = free_cash_flow(obs("cfo", "operating_cash_flow", 180),
                                obs("capex", "capex_spend", -100))
        self.assertEqual(result.status, "unavailable")
        self.assertIn("positive spend", result.reason)

    def test_debt_to_equity(self):
        debt = obs("debt", "borrowings", 200, context="instant")
        equity = obs("equity", "total_equity", 400, context="instant")
        self.assertEqual(debt_to_equity(debt, equity).value, Decimal("0.5"))

    def test_negative_equity_makes_debt_equity_not_meaningful(self):
        result = debt_to_equity(obs("d", "borrowings", 100, context="instant"),
                                obs("e", "total_equity", -20, context="instant"))
        self.assertEqual(result.status, "not_meaningful")

    def test_cash_conversion(self):
        result = cash_conversion(obs("cfo", "operating_cash_flow", 120),
                                 obs("pat", "profit_after_tax", 100))
        self.assertEqual(result.value, Decimal("1.2"))

    def test_interest_coverage(self):
        result = interest_coverage(obs("ebit", "operating_profit", 150),
                                   obs("fc", "finance_costs", 30))
        self.assertEqual(result.value, Decimal("5"))

    def test_return_on_average_balance_uses_opening_and_closing(self):
        flow = obs("pat", "profit_after_tax", 30)
        opening = obs("equity-open", "equity", 100, start=None,
                      end=date(2025, 3, 31), context="instant")
        closing = obs("equity-close", "equity", 200, start=None,
                      end=date(2025, 6, 30), context="instant")
        result = return_on_average_balance(
            flow, opening, closing, metric_key="roe",
            formula_id="pat_over_average_equity",
        )
        self.assertEqual(result.value, Decimal("20"))

    def test_return_rejects_standalone_balance_with_consolidated_flow(self):
        flow = obs("pat", "profit_after_tax", 30)
        opening = obs("equity-open", "equity", 100, basis="standalone",
                      start=None, end=date(2025, 3, 31), context="instant")
        closing = obs("equity-close", "equity", 200, basis="standalone",
                      start=None, end=date(2025, 6, 30), context="instant")
        result = return_on_average_balance(
            flow, opening, closing, metric_key="roe",
            formula_id="pat_over_average_equity",
        )
        self.assertEqual(result.status, "unavailable")


if __name__ == "__main__":
    unittest.main()

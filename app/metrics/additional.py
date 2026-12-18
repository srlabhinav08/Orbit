"""Additional deterministic metrics built on ORBIT's provenance-aware observations."""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from .core import FinancialObservation, MetricResult, _compatible, _result


def free_cash_flow(
    operating_cash_flow: FinancialObservation,
    capex_spend: FinancialObservation,
) -> MetricResult:
    """FCF = operating cash flow - capital expenditure spend.

    capex_spend must be normalised as a positive amount spent. If a source
    reports capex as a negative investing cash-flow line, its adapter must
    preserve the raw value and separately map the positive spend amount.
    """
    inputs = (operating_cash_flow, capex_spend)
    problem = _compatible(inputs, "duration")
    if problem:
        return _result("free_cash_flow", None, operating_cash_flow.unit,
                       "operating_cash_flow_minus_capex_spend", inputs,
                       "unavailable", problem)
    assert operating_cash_flow.value is not None and capex_spend.value is not None
    if capex_spend.value < 0:
        return _result("free_cash_flow", None, operating_cash_flow.unit,
                       "operating_cash_flow_minus_capex_spend", inputs,
                       "unavailable",
                       "Capex input must be normalised to a positive spend; preserve the original reported sign separately.")
    return _result(
        "free_cash_flow",
        operating_cash_flow.value - capex_spend.value,
        operating_cash_flow.unit,
        "operating_cash_flow_minus_capex_spend",
        inputs,
    )


def debt_to_equity(
    borrowings: FinancialObservation,
    total_equity: FinancialObservation,
) -> MetricResult:
    """Borrowings / total equity, excluding leases unless explicitly mapped."""
    inputs = (borrowings, total_equity)
    problem = _compatible(inputs, "instant")
    if problem:
        return _result("debt_to_equity", None, "x", "borrowings_over_equity",
                       inputs, "unavailable", problem)
    assert borrowings.value is not None and total_equity.value is not None
    if total_equity.value <= 0:
        return _result("debt_to_equity", None, "x", "borrowings_over_equity",
                       inputs, "not_meaningful",
                       "Equity is zero or negative; the conventional debt/equity ratio is not meaningful.")
    return _result("debt_to_equity", borrowings.value / total_equity.value,
                   "x", "borrowings_over_equity", inputs)


def cash_conversion(
    operating_cash_flow: FinancialObservation,
    profit_after_tax: FinancialObservation,
) -> MetricResult:
    """Operating cash flow / profit after tax for the same reporting period."""
    inputs = (operating_cash_flow, profit_after_tax)
    problem = _compatible(inputs, "duration")
    if problem:
        return _result("cash_conversion", None, "x", "operating_cash_flow_over_pat",
                       inputs, "unavailable", problem)
    assert operating_cash_flow.value is not None and profit_after_tax.value is not None
    if profit_after_tax.value <= 0:
        return _result("cash_conversion", None, "x", "operating_cash_flow_over_pat",
                       inputs, "not_meaningful",
                       "Profit after tax is zero or negative; this cash-conversion ratio is not meaningful.")
    return _result("cash_conversion", operating_cash_flow.value / profit_after_tax.value,
                   "x", "operating_cash_flow_over_pat", inputs)


def interest_coverage(
    operating_profit: FinancialObservation,
    finance_costs: FinancialObservation,
) -> MetricResult:
    """Operating profit / finance costs for the same reporting period."""
    inputs = (operating_profit, finance_costs)
    problem = _compatible(inputs, "duration")
    if problem:
        return _result("interest_coverage", None, "x", "operating_profit_over_finance_costs",
                       inputs, "unavailable", problem)
    assert operating_profit.value is not None and finance_costs.value is not None
    if finance_costs.value <= 0:
        return _result("interest_coverage", None, "x", "operating_profit_over_finance_costs",
                       inputs, "not_meaningful",
                       "Finance costs are zero or negative; coverage cannot be expressed as a conventional ratio.")
    return _result("interest_coverage", operating_profit.value / finance_costs.value,
                   "x", "operating_profit_over_finance_costs", inputs)


def return_on_average_balance(
    numerator: FinancialObservation,
    opening_balance: FinancialObservation,
    closing_balance: FinancialObservation,
    *,
    metric_key: str,
    formula_id: str,
) -> MetricResult:
    """Return on average balance using duration flow / average opening-closing stock.

    The opening balance must be dated before the flow period starts; the closing
    balance must be dated exactly at the flow period end. Numerator and balances
    must share company, accounting basis, currency, and unit.
    """
    inputs = (numerator, opening_balance, closing_balance)
    problem = _compatible((numerator,), "duration")
    if problem:
        return _result(metric_key, None, "%", formula_id, inputs, "unavailable", problem)

    for balance in (opening_balance, closing_balance):
        if balance.context != "instant":
            return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                           "Opening and closing balances must be point-in-time observations.")
        if balance.status != "reported" or balance.value is None:
            return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                           f"Balance input {balance.metric_key} is unavailable ({balance.status}).")
        if balance.company_id != numerator.company_id:
            return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                           "Inputs belong to different companies.")
        if balance.accounting_basis != numerator.accounting_basis:
            return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                           "Cannot mix consolidated and standalone figures.")
        if balance.currency != numerator.currency or balance.unit != numerator.unit:
            return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                           "Inputs use different currencies or units; convert explicitly first.")

    assert numerator.period_start is not None
    if opening_balance.period_end >= numerator.period_start:
        return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                       "Opening balance must be dated before the flow period starts.")
    if closing_balance.period_end != numerator.period_end:
        return _result(metric_key, None, "%", formula_id, inputs, "unavailable",
                       "Closing balance date must match the flow period end.")
    assert numerator.value is not None
    assert opening_balance.value is not None and closing_balance.value is not None
    average = (opening_balance.value + closing_balance.value) / Decimal("2")
    if average <= 0:
        return _result(metric_key, None, "%", formula_id, inputs, "not_meaningful",
                       "Average balance is zero or negative.")
    return _result(metric_key, numerator.value / average * Decimal("100"),
                   "%", formula_id, inputs)

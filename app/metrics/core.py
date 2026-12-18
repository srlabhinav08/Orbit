"""Deterministic, provenance-aware financial metric primitives for ORBIT.

Provider adapters should map source facts into FinancialObservation first.
This module deliberately contains no data-provider or network-access code.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional

SUPPORTED_BASES = {"consolidated", "standalone"}
VALID_STATUSES = {"reported", "not_disclosed", "not_applicable", "not_yet_reported", "missing"}


@dataclass(frozen=True)
class FinancialObservation:
    observation_id: str
    company_id: str
    metric_key: str
    value: Optional[Decimal]
    currency: str
    unit: str
    period_start: Optional[date]
    period_end: date
    period_kind: str
    accounting_basis: str
    context: str  # "duration" for flows; "instant" for balance-sheet positions
    status: str = "reported"
    source_ref: Optional[str] = None

    def __post_init__(self) -> None:
        if self.accounting_basis not in SUPPORTED_BASES:
            raise ValueError("accounting_basis must be consolidated or standalone")
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Unsupported observation status: {self.status}")
        if self.context not in {"duration", "instant"}:
            raise ValueError("context must be duration or instant")
        if self.status == "reported" and self.value is None:
            raise ValueError("A reported observation must have a value")
        if self.value is not None and not isinstance(self.value, Decimal):
            object.__setattr__(self, "value", Decimal(str(self.value)))


@dataclass(frozen=True)
class MetricResult:
    metric_key: str
    value: Optional[Decimal]
    display_unit: str
    formula_id: str
    formula_version: str
    input_observation_ids: tuple[str, ...]
    status: str
    reason: Optional[str] = None


def _result(metric_key, value, display_unit, formula_id, inputs, status="calculated", reason=None):
    return MetricResult(
        metric_key=metric_key,
        value=value,
        display_unit=display_unit,
        formula_id=formula_id,
        formula_version="1.0",
        input_observation_ids=tuple(item.observation_id for item in inputs),
        status=status,
        reason=reason,
    )


def _compatible(
    observations: tuple[FinancialObservation, ...],
    expected_context: str,
    *,
    same_period: bool = True,
) -> Optional[str]:
    if not observations:
        return "No source observations supplied."
    first = observations[0]
    for item in observations:
        if item.company_id != first.company_id:
            return "Inputs belong to different companies."
        if item.accounting_basis != first.accounting_basis:
            return "Cannot mix consolidated and standalone figures."
        if item.currency != first.currency or item.unit != first.unit:
            return "Inputs use different currencies or units; convert explicitly first."
        if item.context != expected_context:
            return f"Expected {expected_context} observations."
        if item.status != "reported" or item.value is None:
            return f"Input {item.metric_key} is unavailable ({item.status})."

    if same_period:
        if any(item.period_end != first.period_end for item in observations):
            return "Inputs refer to different reporting dates."
        if expected_context == "duration" and any(
            item.period_start != first.period_start for item in observations
        ):
            return "Inputs cover different reporting periods."
    elif expected_context == "duration":
        if any(item.period_start is None for item in observations):
            return "Period start is required to compare duration-based observations."
        if any(item.period_kind != first.period_kind for item in observations):
            return "Cannot compare different period kinds."
        durations = [(item.period_end - item.period_start).days for item in observations]  # type: ignore[operator]
        if any(abs(duration - durations[0]) > 3 for duration in durations[1:]):
            return "The observations cover materially different period lengths."
        if observations[0].period_start == observations[1].period_start:
            return "Growth inputs must refer to different reporting periods."
    return None


def ratio(
    numerator: FinancialObservation,
    denominator: FinancialObservation,
    *,
    metric_key: str,
    formula_id: str,
    display_unit: str = "x",
    multiplier: Decimal = Decimal("1"),
    expected_context: str = "duration",
) -> MetricResult:
    inputs = (numerator, denominator)
    problem = _compatible(inputs, expected_context)
    if problem:
        return _result(metric_key, None, display_unit, formula_id, inputs, "unavailable", problem)
    assert numerator.value is not None and denominator.value is not None
    if denominator.value == 0:
        return _result(metric_key, None, display_unit, formula_id, inputs, "not_meaningful", "Denominator is zero.")
    try:
        value = (numerator.value / denominator.value) * multiplier
    except (InvalidOperation, ZeroDivisionError):
        return _result(metric_key, None, display_unit, formula_id, inputs, "not_meaningful", "The ratio could not be calculated.")
    return _result(metric_key, value, display_unit, formula_id, inputs)


def margin(profit: FinancialObservation, revenue: FinancialObservation, *, metric_key: str) -> MetricResult:
    return ratio(
        profit, revenue, metric_key=metric_key, formula_id="profit_over_revenue",
        display_unit="%", multiplier=Decimal("100"), expected_context="duration",
    )


def growth_rate(current: FinancialObservation, prior: FinancialObservation, *, metric_key: str) -> MetricResult:
    inputs = (current, prior)
    problem = _compatible(inputs, "duration", same_period=False)
    if problem:
        return _result(metric_key, None, "%", "current_over_prior_minus_one", inputs, "unavailable", problem)
    assert current.value is not None and prior.value is not None
    if prior.value <= 0:
        return _result(
            metric_key, None, "%", "current_over_prior_minus_one", inputs,
            "not_meaningful", "Prior-period value is zero or negative; percentage growth is not meaningful.",
        )
    value = ((current.value / prior.value) - Decimal("1")) * Decimal("100")
    return _result(metric_key, value, "%", "current_over_prior_minus_one", inputs)


def net_debt(
    borrowings: FinancialObservation,
    cash_equivalents: FinancialObservation,
    *,
    metric_key: str = "net_debt",
) -> MetricResult:
    inputs = (borrowings, cash_equivalents)
    problem = _compatible(inputs, "instant")
    if problem:
        return _result(metric_key, None, borrowings.unit, "borrowings_minus_cash", inputs, "unavailable", problem)
    assert borrowings.value is not None and cash_equivalents.value is not None
    return _result(metric_key, borrowings.value - cash_equivalents.value, borrowings.unit, "borrowings_minus_cash", inputs)


def current_ratio(current_assets: FinancialObservation, current_liabilities: FinancialObservation) -> MetricResult:
    return ratio(
        current_assets, current_liabilities, metric_key="current_ratio",
        formula_id="current_assets_over_current_liabilities", display_unit="x",
        expected_context="instant",
    )

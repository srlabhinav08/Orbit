"""Map normalized provider histories into ORBIT's deterministic metric layer.

The adapter is deliberately conservative: period labels are interpreted using
explicit provider metadata, and unsupported/ambiguous periods stay unavailable.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from .core import FinancialObservation, MetricResult, growth_rate, margin


def _parse_period(period: str, time_period: str) -> tuple[date, date, str] | None:
    match = re.fullmatch(r"([A-Za-z]{3})\s+(\d{4})", str(period).strip())
    if not match:
        return None
    try:
        month = list(calendar.month_abbr).index(match.group(1).title())
    except ValueError:
        return None
    year = int(match.group(2))
    end = date(year, month, calendar.monthrange(year, month)[1])
    if time_period == "yearly":
        # Treat provider fiscal-year labels as year-end labels.
        previous_end = date(year - 1, month, calendar.monthrange(year - 1, month)[1])
        return previous_end + timedelta(days=1), end, "annual"
    if time_period == "quarterly":
        start_month = month - 2
        start_year = year
        while start_month <= 0:
            start_month += 12
            start_year -= 1
        return date(start_year, start_month, 1), end, "quarter"
    return None


def _observation(*, company: dict[str, Any], bundle: dict[str, Any], metric_key: str,
                 period: str, value: Any, observation_id: str) -> FinancialObservation | None:
    parsed = _parse_period(period, str(bundle.get("time_period", "")))
    if parsed is None:
        return None
    start, end, period_kind = parsed
    try:
        numeric = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    unit_label = str(bundle.get("income", {}).get("data", {}).get("units_in", "crore")).lower()
    unit = "INR crore" if "crore" in unit_label or unit_label == "cr" else unit_label
    return FinancialObservation(
        observation_id=observation_id,
        company_id=str(company.get("isin") or company.get("symbol") or "unknown"),
        metric_key=metric_key,
        value=numeric,
        currency="INR",
        unit=unit,
        period_start=start,
        period_end=end,
        period_kind=period_kind,
        accounting_basis=str(bundle.get("statement_type", "consolidated")),
        context="duration",
        source_ref=str(bundle.get("provider", "provider")),
    )


def _series(items: list[dict[str, Any]], names: tuple[str, ...]) -> dict[str, Any]:
    for item in items or []:
        name = str(item.get("category") or item.get("particular") or "").lower().replace(" ", "_")
        if any(term in name for term in names):
            values = {}
            for point in item.get("history", []) or []:
                if point.get("period") is not None and point.get("value") is not None:
                    values[str(point["period"])] = point["value"]
            if values:
                return values
    return {}


def _serialise(result: MetricResult, period: str, label: str, plain_language: str,
               formula: str, inputs: dict[str, Any]) -> dict[str, Any]:
    value = None if result.value is None else str(result.value)
    shown = "Unavailable" if value is None else (
        f"{Decimal(value):.2f}%" if result.display_unit == "%"
        else f"{Decimal(value):.2f}×" if result.display_unit == "x"
        else f"{Decimal(value):.2f}"
    )
    return {
        "label": label,
        "value": shown,
        "context": period,
        "formula": formula,
        "explanation": plain_language,
        "calculation_status": result.status,
        "unavailable_reason": result.reason,
        "input_observation_ids": list(result.input_observation_ids),
        "input_values": inputs,
        "formula_id": result.formula_id,
        "formula_version": result.formula_version,
    }


def build_provider_metric_cards(company: dict[str, Any], bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a small set of source-linked metric cards using canonical formulas."""
    income = bundle.get("income", {}).get("data", {})
    items = income.get("income_statement", []) if isinstance(income, dict) else []
    revenue = _series(items, ("revenue",))
    operating_profit = _series(items, ("operating_profit", "operatingprofit"))
    net_profit = _series(items, ("net_profit", "netprofit"))
    periods = sorted(
        set(revenue) & set(operating_profit) & set(net_profit),
        key=lambda p: (_parse_period(p, bundle.get("time_period", "yearly")) or (date.min, date.min, ""))[1],
    )
    if not periods:
        return []

    latest = periods[-1]
    observations: dict[str, FinancialObservation] = {}
    for key, values in (("revenue", revenue), ("operating_profit", operating_profit), ("net_profit", net_profit)):
        item = _observation(
            company=company, bundle=bundle, metric_key=key, period=latest,
            value=values[latest], observation_id=f"{company.get('symbol')}:{key}:{latest}",
        )
        if item is None:
            return []
        observations[key] = item

    op_margin = margin(observations["operating_profit"], observations["revenue"], metric_key="operating_margin")
    net_margin = margin(observations["net_profit"], observations["revenue"], metric_key="net_profit_margin")
    cards = [
        _serialise(
            op_margin, latest, "Operating margin",
            "How much operating profit the business keeps from each ₹100 of revenue, before financing costs and tax.",
            "Operating profit ÷ revenue × 100",
            {"operating_profit": str(observations["operating_profit"].value),
             "revenue": str(observations["revenue"].value), "unit": observations["revenue"].unit},
        ),
        _serialise(
            net_margin, latest, "Net profit margin",
            "How much final profit remains from each ₹100 of revenue after expenses, financing costs and tax.",
            "Profit after tax ÷ revenue × 100",
            {"profit_after_tax": str(observations["net_profit"].value),
             "revenue": str(observations["revenue"].value), "unit": observations["revenue"].unit},
        ),
    ]

    latest_parsed = _parse_period(latest, bundle.get("time_period", "yearly"))
    if latest_parsed:
        latest_month = latest_parsed[1].month
        prior_label = f"{calendar.month_abbr[latest_month]} {latest_parsed[1].year - 1}"
        if prior_label in revenue:
            current_obs = _observation(
                company=company, bundle=bundle, metric_key="revenue", period=latest,
                value=revenue[latest], observation_id=f"{company.get('symbol')}:revenue:{latest}",
            )
            prior_obs = _observation(
                company=company, bundle=bundle, metric_key="revenue", period=prior_label,
                value=revenue[prior_label], observation_id=f"{company.get('symbol')}:revenue:{prior_label}",
            )
            if current_obs and prior_obs:
                growth = growth_rate(current_obs, prior_obs, metric_key="revenue_growth")
                cards.append(_serialise(
                    growth, latest, "Revenue growth (year over year)",
                    "How much revenue changed compared with the same reporting period one year earlier.",
                    "(Current-period revenue ÷ prior-year comparable revenue − 1) × 100",
                    {"current_revenue": str(current_obs.value),
                     "prior_comparable_revenue": str(prior_obs.value),
                     "unit": current_obs.unit, "comparison_period": prior_label},
                ))
    return cards

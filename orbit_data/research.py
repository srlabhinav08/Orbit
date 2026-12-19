"""Evidence-first stock research assembled from each tenant's stored datasets.

All arithmetic is deterministic and versionable. Missing data is unknown, never
converted to zero. The engine emits descriptive observations, not trade signals.
"""
from collections import defaultdict
from datetime import date, datetime, timezone
from statistics import median
from typing import Any

from .features import calculate_price_features
from .models import Dataset
from .storage import read_envelopes


PRIMARY_DATASETS = (
    Dataset.INSTRUMENTS,
    Dataset.MARKET_DAILY,
    Dataset.FINANCIALS,
    Dataset.OWNERSHIP,
    Dataset.EVENTS,
    Dataset.MACRO_CONTEXT,
)


def _records(envelopes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for envelope in envelopes:
        rows = envelope.get("records") or []
        if isinstance(rows, list):
            output.extend(row for row in rows if isinstance(row, dict))
    return output


def _float(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _latest(rows: list[dict], field: str) -> list[dict]:
    return sorted(
        (row for row in rows if row.get(field) is not None),
        key=lambda row: str(row[field]),
    )


def build_research_report(tenant_id: str, symbol: str) -> dict[str, Any]:
    symbol = symbol.strip().upper()
    if not symbol or len(symbol) > 40:
        raise ValueError("Provide a valid stock symbol.")

    data: dict[str, list[dict]] = {}
    for dataset in PRIMARY_DATASETS:
        data[dataset.value] = _records(
            read_envelopes(tenant_id, dataset.value, symbol if dataset != Dataset.MACRO_CONTEXT else None, 5000)
        )

    findings: list[dict[str, Any]] = []
    caveats: list[str] = []
    quality_flags: list[str] = []
    steps: list[dict[str, str]] = []

    instrument_matches = [
        row for row in data[Dataset.INSTRUMENTS.value]
        if str(row.get("symbol", "")).upper() == symbol
    ]
    instrument = instrument_matches[-1] if instrument_matches else {}
    sector = instrument.get("sector")
    company_name = instrument.get("company_name")
    steps.append({"step": "instrument_context", "status": "available" if instrument else "missing"})

    market = _latest(data[Dataset.MARKET_DAILY.value], "session_date")
    market = [row for row in market if str(row.get("symbol", symbol)).upper() == symbol]
    metrics = calculate_price_features(market) if market else {}
    if market:
        dates = [str(row.get("session_date")) for row in market]
        duplicate_dates = len(dates) - len(set(dates))
        if duplicate_dates:
            quality_flags.append(f"{duplicate_dates} duplicate daily session date(s) found.")
        invalid_ohlc = 0
        negative_volume = 0
        for row in market:
            high, low = _float(row.get("high")), _float(row.get("low"))
            open_price, close = _float(row.get("open")), _float(row.get("close"))
            if high is not None and low is not None and high < low:
                invalid_ohlc += 1
            elif high is not None and low is not None and any(
                value is not None and not (low <= value <= high)
                for value in (open_price, close)
            ):
                invalid_ohlc += 1
            volume = _float(row.get("volume"))
            if volume is not None and volume < 0:
                negative_volume += 1
        if invalid_ohlc:
            quality_flags.append(f"{invalid_ohlc} daily bar(s) failed the OHLC range check.")
        if negative_volume:
            quality_flags.append(f"{negative_volume} daily bar(s) contain negative volume.")
        latest_date = max(str(value) for value in dates)
        try:
            parsed_date = date.fromisoformat(latest_date[:10])
            age_days = (datetime.now(timezone.utc).date() - parsed_date).days
            if age_days > 10:
                quality_flags.append(f"Latest market observation is {age_days} calendar days old.")
        except ValueError:
            quality_flags.append("Market observation dates could not be parsed consistently.")
        for name, value in metrics.items():
            if value is not None:
                findings.append({
                    "id": f"price_{name}",
                    "area": "market",
                    "fact": name,
                    "value": round(float(value), 4),
                    "unit": "percent" if name.endswith("_pct") else "ratio_or_source_currency",
                    "basis": "daily market rows stored for this tenant",
                })
        steps.append({"step": "price_trend_and_quality", "status": "available"})
    else:
        quality_flags.append("No daily price history is stored for this symbol.")
        steps.append({"step": "price_trend_and_quality", "status": "missing"})
        caveats.append("No usable daily price history is available; price-derived metrics were not calculated.")

    financials = _latest(data[Dataset.FINANCIALS.value], "period_end")
    financials = [row for row in financials if str(row.get("symbol", symbol)).upper() == symbol]
    if financials:
        latest_financial = financials[-1]
        period_type = latest_financial.get("period_type")
        consolidated = latest_financial.get("consolidated")
        comparable = [
            row for row in financials
            if row.get("period_type") == period_type and row.get("consolidated") == consolidated
        ]
        for field, label in (
            ("revenue", "revenue"),
            ("operating_profit", "operating_profit"),
            ("net_profit", "net_profit"),
            ("total_debt", "total_debt"),
            ("operating_cash_flow", "operating_cash_flow"),
        ):
            value = _float(latest_financial.get(field))
            if value is not None:
                findings.append({
                    "id": f"financial_latest_{field}",
                    "area": "financials",
                    "fact": f"latest_{label}",
                    "value": value,
                    "unit": "source_reported_unit",
                    "basis": str(latest_financial.get("period_end")),
                })
        revenue = _float(latest_financial.get("revenue"))
        operating_profit = _float(latest_financial.get("operating_profit"))
        net_profit = _float(latest_financial.get("net_profit"))
        cash_flow = _float(latest_financial.get("operating_cash_flow"))
        if revenue not in (None, 0):
            if operating_profit is not None:
                findings.append({
                    "id": "financial_operating_margin",
                    "area": "financials",
                    "fact": "operating_margin_pct",
                    "value": round(operating_profit / revenue * 100, 4),
                    "unit": "percent",
                    "basis": str(latest_financial.get("period_end")),
                })
            if net_profit is not None:
                findings.append({
                    "id": "financial_net_margin",
                    "area": "financials",
                    "fact": "net_margin_pct",
                    "value": round(net_profit / revenue * 100, 4),
                    "unit": "percent",
                    "basis": str(latest_financial.get("period_end")),
                })
        if net_profit not in (None, 0) and cash_flow is not None:
            findings.append({
                "id": "financial_cash_conversion",
                "area": "financials",
                "fact": "operating_cash_flow_to_net_profit_pct",
                "value": round(cash_flow / net_profit * 100, 4),
                "unit": "percent",
                "basis": str(latest_financial.get("period_end")),
            })
        if len(comparable) >= 2:
            previous = comparable[-2]
            for field in ("revenue", "operating_profit", "net_profit", "total_debt", "operating_cash_flow"):
                old, new = _float(previous.get(field)), _float(latest_financial.get(field))
                if old not in (None, 0) and new is not None:
                    findings.append({
                        "id": f"financial_change_{field}",
                        "area": "financials",
                        "fact": f"{field}_change_between_comparable_periods_pct",
                        "value": round((new / old - 1) * 100, 4),
                        "unit": "percent",
                        "basis": f"{previous.get('period_end')} to {latest_financial.get('period_end')}",
                    })
        else:
            caveats.append("Only one comparable financial period is available; period-over-period changes were not calculated.")
        steps.append({"step": "financial_quality_and_trends", "status": "available"})
    else:
        caveats.append("No financial statement records are available.")
        steps.append({"step": "financial_quality_and_trends", "status": "missing"})

    ownership = _latest(data[Dataset.OWNERSHIP.value], "quarter_end")
    ownership = [row for row in ownership if str(row.get("symbol", symbol)).upper() == symbol]
    if len(ownership) >= 2:
        previous, latest = ownership[-2], ownership[-1]
        for field in ("promoter_pct", "fpi_pct", "dii_pct", "public_pct", "pledged_promoter_pct"):
            old, new = _float(previous.get(field)), _float(latest.get(field))
            if old is not None and new is not None:
                findings.append({
                    "id": f"ownership_{field}_change",
                    "area": "ownership",
                    "fact": f"{field}_change",
                    "value": round(new - old, 4),
                    "unit": "percentage_points",
                    "basis": f"{previous.get('quarter_end')} to {latest.get('quarter_end')}",
                })
        steps.append({"step": "ownership_change", "status": "available"})
    else:
        caveats.append("Fewer than two ownership snapshots are available; ownership changes cannot be measured.")
        steps.append({"step": "ownership_change", "status": "insufficient_data"})

    events = data[Dataset.EVENTS.value]
    if events:
        findings.append({
            "id": "event_stored_count",
            "area": "events",
            "fact": "stored_corporate_event_count",
            "value": len(events),
            "unit": "records",
            "basis": "events currently stored for this tenant",
        })
    else:
        caveats.append("No corporate event records are available.")
    steps.append({"step": "corporate_events", "status": "available" if events else "missing"})

    macro = data[Dataset.MACRO_CONTEXT.value]
    macro_groups: dict[str, list[dict]] = defaultdict(list)
    for row in macro:
        if row.get("indicator_code") and row.get("value") is not None:
            macro_groups[str(row["indicator_code"])].append(row)
    for code, rows in macro_groups.items():
        rows.sort(key=lambda row: int(row.get("year", 0)))
        newest = rows[-1]
        findings.append({
            "id": f"macro_{code}_latest",
            "area": "macro_context",
            "fact": newest.get("indicator") or code,
            "value": _float(newest.get("value")),
            "unit": newest.get("unit") or "as_defined_by_source_indicator",
            "basis": f"India, observation year {newest.get('year')}",
        })
        if len(rows) >= 2:
            prior = rows[-2]
            findings.append({
                "id": f"macro_{code}_change",
                "area": "macro_context",
                "fact": f"{newest.get('indicator') or code} change from prior observation",
                "value": round(float(newest["value"]) - float(prior["value"]), 4),
                "unit": "indicator_units",
                "basis": f"{prior.get('year')} to {newest.get('year')}",
            })
    steps.append({"step": "india_macro_context", "status": "available" if macro_groups else "missing"})
    if not macro_groups:
        caveats.append("No India macroeconomic context is stored yet; acquire the macro_context dataset.")

    peer_count = 0
    if sector and metrics.get("return_3m_pct") is not None:
        all_instruments = _records(read_envelopes(tenant_id, Dataset.INSTRUMENTS.value, None, 5000))
        peer_symbols = {
            str(row.get("symbol", "")).upper()
            for row in all_instruments
            if row.get("sector") and str(row.get("sector")).casefold() == str(sector).casefold()
            and str(row.get("symbol", "")).upper() not in ("", symbol)
        }
        if peer_symbols:
            all_market = _records(read_envelopes(tenant_id, Dataset.MARKET_DAILY.value, None, 5000))
            grouped: dict[str, list[dict]] = defaultdict(list)
            for row in all_market:
                peer_symbol = str(row.get("symbol", "")).upper()
                if peer_symbol in peer_symbols:
                    grouped[peer_symbol].append(row)
            peer_returns = []
            for peer_symbol, rows in grouped.items():
                peer_metric = calculate_price_features(_latest(rows, "session_date"))
                if peer_metric.get("return_3m_pct") is not None:
                    peer_returns.append(float(peer_metric["return_3m_pct"]))
            peer_count = len(peer_returns)
            if peer_count >= 5:
                peer_median = median(peer_returns)
                findings.append({
                    "id": "sector_peer_median_3m_return",
                    "area": "sector_comparison",
                    "fact": "same_sector_peer_median_3m_return_pct",
                    "value": round(peer_median, 4),
                    "unit": "percent",
                    "basis": f"{peer_count} tenant-stored peer histories in sector {sector}",
                })
                findings.append({
                    "id": "sector_relative_3m_return",
                    "area": "sector_comparison",
                    "fact": "company_3m_return_minus_peer_median_percentage_points",
                    "value": round(float(metrics["return_3m_pct"]) - peer_median, 4),
                    "unit": "percentage_points",
                    "basis": f"same-sector median across {peer_count} peer histories",
                })
            else:
                caveats.append(f"Only {peer_count} same-sector peer histories are available; no peer-relative statistic was produced.")
        else:
            caveats.append("Sector peer analysis requires a tenant-stored company directory with sector classifications.")
    else:
        caveats.append("Sector peer analysis requires a sector label and sufficient daily price history.")
    steps.append({"step": "sector_peer_benchmark", "status": "available" if peer_count >= 5 else "insufficient_data"})

    coverage = {dataset.value: len(data[dataset.value]) for dataset in PRIMARY_DATASETS}
    families_available = sum(count > 0 for count in coverage.values())
    return {
        "symbol": symbol,
        "company_name": company_name,
        "sector": sector,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "coverage": coverage,
        "coverage_families_available": families_available,
        "coverage_families_total": len(PRIMARY_DATASETS),
        "quality_flags": quality_flags,
        "analysis_steps": steps,
        "findings": findings,
        "caveats": caveats,
        "interpretation": (
            "Descriptive research based only on records stored for the authenticated tenant. "
            "Country macro data is context, not company-specific evidence. Missing datasets are unknown, not zero."
        ),
        "recommendation": None,
        "investment_signal": None,
    }

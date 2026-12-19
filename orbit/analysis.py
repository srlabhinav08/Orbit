"""Evidence-first descriptive analysis over ORBIT's stored records."""
from collections import defaultdict
from datetime import date, datetime, timezone
import math
from statistics import mean, median, stdev

from .db import get_records


def _num(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _return_pct(values, periods):
    if len(values) <= periods or values[-periods - 1] in (None, 0):
        return None
    return (values[-1] / values[-periods - 1] - 1) * 100


def _technical_metrics(rows):
    ordered = sorted(rows, key=lambda row: str(row.get("session_date", "")))
    close = [_num(row.get("adj_close")) or _num(row.get("close")) for row in ordered]
    volume = [_num(row.get("volume")) for row in ordered]
    valid_close = [value for value in close if value is not None and value > 0]
    metrics = {
        "return_1m_pct": _return_pct(valid_close, 21),
        "return_3m_pct": _return_pct(valid_close, 63),
        "return_6m_pct": _return_pct(valid_close, 126),
        "return_1y_pct": _return_pct(valid_close, 252),
    }
    for window in (20, 60):
        if len(valid_close) >= window + 1:
            sample = valid_close[-(window + 1):]
            returns = [sample[i] / sample[i - 1] - 1 for i in range(1, len(sample))]
            metrics[f"volatility_{window}d_annual_pct"] = (
                stdev(returns) * math.sqrt(252) * 100 if len(returns) > 1 else None
            )
        else:
            metrics[f"volatility_{window}d_annual_pct"] = None

    for window in (20, 50, 200):
        average = mean(valid_close[-window:]) if len(valid_close) >= window else None
        metrics[f"sma_{window}"] = average
        metrics[f"price_vs_sma_{window}_pct"] = (
            (valid_close[-1] / average - 1) * 100 if average and valid_close else None
        )

    if len(valid_close) >= 15:
        changes = [valid_close[i] - valid_close[i - 1] for i in range(len(valid_close) - 14, len(valid_close))]
        gains = [max(change, 0) for change in changes]
        losses = [max(-change, 0) for change in changes]
        avg_gain, avg_loss = mean(gains), mean(losses)
        metrics["rsi_14"] = 100.0 if avg_loss == 0 else 100 - (100 / (1 + avg_gain / avg_loss))
    else:
        metrics["rsi_14"] = None

    last_year = valid_close[-252:]
    peak, drawdowns = 0.0, []
    for value in last_year:
        peak = max(peak, value)
        if peak:
            drawdowns.append((value / peak - 1) * 100)
    metrics["max_drawdown_1y_pct"] = min(drawdowns) if len(valid_close) >= 252 else None
    metrics["high_52w"] = max(last_year) if len(valid_close) >= 252 else None
    metrics["low_52w"] = min(last_year) if len(valid_close) >= 252 else None

    valid_volumes = [value for value in volume if value is not None and value >= 0]
    if len(volume) >= 21 and all(value is not None for value in volume[-21:]):
        baseline = mean(volume[-21:-1])
        metrics["volume_vs_20d_avg"] = volume[-1] / baseline if baseline else None
    else:
        metrics["volume_vs_20d_avg"] = None

    delivery = [_num(row.get("delivery_pct")) for row in ordered]
    delivery = [value for value in delivery if value is not None and 0 <= value <= 100]
    metrics["latest_delivery_pct"] = delivery[-1] if delivery else None
    metrics["average_delivery_pct_20d"] = mean(delivery[-20:]) if delivery else None
    metrics["latest_volume"] = volume[-1] if volume and volume[-1] is not None and volume[-1] >= 0 else None
    metrics["latest_close"] = _num(ordered[-1].get("close")) if ordered else None
    metrics["latest_adj_close"] = _num(ordered[-1].get("adj_close")) if ordered else None

    price_dates = {
        str(row.get("session_date")): (_num(row.get("adj_close")) or _num(row.get("close")))
        for row in ordered
        if row.get("session_date") and (_num(row.get("adj_close")) or _num(row.get("close")))
    }
    return metrics, price_dates


def _relative_return(stock_prices, benchmark_prices, periods=63):
    common = sorted(set(stock_prices) & set(benchmark_prices))
    if len(common) <= periods:
        return None, len(common)
    start, end = common[-periods - 1], common[-1]
    stock_start, stock_end = stock_prices[start], stock_prices[end]
    bench_start, bench_end = benchmark_prices[start], benchmark_prices[end]
    if not stock_start or not bench_start:
        return None, len(common)
    stock_return = (stock_end / stock_start - 1) * 100
    bench_return = (bench_end / bench_start - 1) * 100
    return stock_return - bench_return, len(common)


def _latest_payload(dataset, symbol, source=None):
    rows = get_records(dataset, symbol, limit=10, source=source)
    return rows[0]["payload"] if rows else None


def analyse(symbol):
    symbol = symbol.strip().upper()
    stored = get_records("market_daily", symbol, limit=15000, source="ORBIT_CONSENSUS")
    series_source = "ORBIT_CONSENSUS"
    if not stored:
        # Imported CSVs live under their own source name, never in consensus.
        # Fall back to the best available imported/provider series so imported
        # data actually shows up in research instead of looking lost.
        candidates = [item for item in get_records("market_daily", symbol, limit=30000)
                      if item["quality_status"] in ("cross_verified", "partial_verification",
                                                     "single_source", "imported_unverified", "unchecked")]
        by_source = {}
        for item in candidates:
            by_source.setdefault(item["source"], []).append(item)
        if by_source:
            series_source, stored = max(by_source.items(), key=lambda pair: len(pair[1]))
    rows = [dict(item["payload"], quality_status=item["quality_status"],
                 quality_flags=item["quality_flags"]) for item in stored]
    rows.sort(key=lambda item: str(item.get("session_date", "")))
    metrics, stock_prices = _technical_metrics(rows)

    benchmark_rows = get_records("index_daily", "NIFTY_50", limit=5000)
    benchmark_prices = {}
    for item in benchmark_rows:
        payload = item["payload"]
        obs = str(payload.get("session_date") or item.get("observation_date") or "")
        value = _num(payload.get("adj_close")) or _num(payload.get("close"))
        if obs and value:
            benchmark_prices[obs] = value
    relative_3m, common_benchmark_sessions = _relative_return(stock_prices, benchmark_prices)
    metrics["relative_3m_vs_nifty50_pp"] = relative_3m

    findings = [
        {"metric": key, "value": round(value, 4) if isinstance(value, (int, float)) else value,
         "unit": ("percent" if key.endswith("_pct") or key.endswith("_pp") else
                  "index_points" if key.startswith("rsi") else
                  "shares" if key == "latest_volume" else
                  "price_or_ratio"),
         "basis": "daily company history; adjusted close used where supplied"}
        for key, value in metrics.items() if value is not None
    ]

    financial_rows = get_records("financials", symbol, limit=200)
    periods = [item["payload"] for item in financial_rows]
    periods.sort(key=lambda item: str(item.get("period_end", "")))
    financial_findings = []
    latest_financial = periods[-1] if periods else None
    previous_year = None
    if latest_financial:
        revenue = _num(latest_financial.get("revenue"))
        operating = _num(latest_financial.get("operating_profit"))
        net = _num(latest_financial.get("net_profit"))
        debt = _num(latest_financial.get("total_debt"))
        cashflow = _num(latest_financial.get("operating_cash_flow"))
        period_end = latest_financial.get("period_end")
        if revenue not in (None, 0):
            if operating is not None:
                financial_findings.append({"metric": "operating_margin_pct",
                    "value": round(operating / revenue * 100, 4), "basis": period_end})
            if net is not None:
                financial_findings.append({"metric": "net_margin_pct",
                    "value": round(net / revenue * 100, 4), "basis": period_end})
        if net not in (None, 0) and cashflow is not None:
            financial_findings.append({"metric": "operating_cashflow_to_net_profit",
                "value": round(cashflow / net, 4), "basis": period_end})
        if revenue not in (None, 0) and debt is not None:
            financial_findings.append({"metric": "debt_to_revenue",
                "value": round(debt / revenue, 4), "basis": period_end})
        if period_end:
            previous_year = next((item for item in reversed(periods[:-1])
                if str(item.get("period_end", ""))[:4] < str(period_end)[:4]
                and str(item.get("period_end", ""))[5:7] == str(period_end)[5:7]), None)
        if previous_year:
            old_revenue = _num(previous_year.get("revenue"))
            if old_revenue not in (None, 0) and revenue is not None:
                financial_findings.append({"metric": "revenue_change_yoy_pct",
                    "value": round((revenue / old_revenue - 1) * 100, 4),
                    "basis": str(previous_year.get("period_end")) + " to " + str(period_end)})
    findings.extend(financial_findings)

    ownership_rows = get_records("ownership", symbol, limit=50)
    ownership = [item["payload"] for item in ownership_rows]
    ownership.sort(key=lambda item: str(item.get("quarter_end") or item.get("period_end") or ""))
    ownership_latest = ownership[-1] if ownership else None
    ownership_changes = {}
    if len(ownership) >= 2:
        previous, latest = ownership[-2], ownership[-1]
        for field in ("promoter_pct", "fpi_pct", "dii_pct", "public_pct", "pledged_promoter_pct"):
            old_value, new_value = _num(previous.get(field)), _num(latest.get(field))
            if old_value is not None and new_value is not None:
                ownership_changes[field] = round(new_value - old_value, 4)

    all_prices = get_records("market_daily", symbol, limit=30000)
    verification = defaultdict(int)
    provider_coverage = defaultdict(int)
    for item in all_prices:
        if item["source"] != "ORBIT_CONSENSUS":
            verification[item["quality_status"]] += 1
            provider_coverage[item["source"]] += 1

    quality_flags = []
    if verification.get("conflict"):
        quality_flags.append(str(verification["conflict"]) + " provider rows are involved in close conflicts and were excluded from consensus.")
    if verification.get("partial_verification"):
        quality_flags.append(str(verification["partial_verification"]) + " provider rows had price agreement but a volume mismatch.")
    if verification.get("single_source"):
        quality_flags.append(str(verification["single_source"]) + " provider rows are single-source and not cross-verified.")
    if verification.get("invalid"):
        quality_flags.append(str(verification["invalid"]) + " invalid price rows were quarantined.")
    if series_source != "ORBIT_CONSENSUS":
        quality_flags.append("Showing imported/single-source series from '" + str(series_source) +
                             "' — not cross-verified consensus. Imported data is labelled, never silently merged.")
    if not rows:
        quality_flags.append("No reconciled daily price history is stored yet.")

    latest_date = rows[-1].get("session_date") if rows else None
    if latest_date:
        try:
            age = (date.today() - date.fromisoformat(str(latest_date)[:10])).days
            if age > 7:
                quality_flags.append("Latest daily price observation is " + str(age) + " calendar days old.")
        except ValueError:
            quality_flags.append("Latest price date could not be parsed.")

    events = get_records("events", symbol, limit=200)
    event_payloads = [item["payload"] for item in events]
    event_payloads.sort(key=lambda item: str(item.get("event_date") or ""), reverse=True)
    instruments = get_records("instruments", symbol, limit=10)
    instrument = next((item["payload"] for item in instruments
                       if item["payload"].get("company_name") or item["payload"].get("sector")),
                      instruments[0]["payload"] if instruments else {"symbol": symbol})

    flows = _latest_payload("institutional_flows", "INDIA", "indian_market_archive:fii_dii_cash")
    derivatives = _latest_payload("derivatives_positioning", "INDIA", "indian_market_archive:fii_derivatives")
    foreign_flows = _latest_payload("foreign_flows", "INDIA", "indian_market_archive:fpi_monthly")
    bond_yield = _latest_payload("macro_daily", "INDIA", "indian_market_archive:bond_yield")
    forex = _latest_payload("macro_daily", "INDIA", "indian_market_archive:forex")
    cpi = _latest_payload("macro_inflation", "INDIA", "indian_market_archive:cpi")
    policy = _latest_payload("macro_policy", "INDIA", "indian_market_archive:rbi_policy")
    world_bank_rows = get_records("macro_context", "INDIA", limit=5000)
    world_bank_by_indicator = {}
    for item in world_bank_rows:
        payload = item["payload"]
        code = str(payload.get("indicator_code") or payload.get("indicator") or "")
        year = int(payload.get("year") or 0)
        previous = world_bank_by_indicator.get(code)
        if code and (previous is None or year > int(previous.get("year") or 0)):
            world_bank_by_indicator[code] = payload
    world_bank_latest = list(world_bank_by_indicator.values())

    sector = instrument.get("sector")
    sector_peer_returns = []
    sector_peer_count = 0
    if sector:
        all_instruments = get_records("instruments", limit=50000)
        peer_symbols = set()
        for item in all_instruments:
            peer = item["payload"]
            peer_symbol = str(peer.get("symbol") or item.get("symbol") or "").upper()
            peer_sector = str(peer.get("sector") or "").casefold()
            if peer_symbol and peer_symbol != symbol and peer_sector == str(sector).casefold():
                peer_symbols.add(peer_symbol)
        if peer_symbols:
            all_market = get_records("market_daily", limit=50000, source="ORBIT_CONSENSUS")
            grouped_peers = defaultdict(list)
            for item in all_market:
                peer_symbol = str(item.get("symbol") or "").upper()
                if peer_symbol in peer_symbols:
                    grouped_peers[peer_symbol].append(item["payload"])
            for peer_symbol, peer_rows in grouped_peers.items():
                peer_metrics, _ = _technical_metrics(peer_rows)
                peer_return = peer_metrics.get("return_3m_pct")
                if peer_return is not None:
                    sector_peer_returns.append(float(peer_return))
        sector_peer_count = len(sector_peer_returns)
    sector_comparison = {
        "sector": sector,
        "peer_histories_available": sector_peer_count,
        "peer_median_3m_pct": round(median(sector_peer_returns), 4) if sector_peer_count >= 5 else None,
        "company_relative_3m_percentage_points": (
            round(float(metrics["return_3m_pct"]) - median(sector_peer_returns), 4)
            if sector_peer_count >= 5 and metrics.get("return_3m_pct") is not None else None
        ),
        "minimum_peer_histories_required": 5,
    }
    if sector_comparison["peer_median_3m_pct"] is not None:
        findings.append({
            "metric": "sector_peer_median_3m_pct",
            "value": sector_comparison["peer_median_3m_pct"],
            "unit": "percent",
            "basis": str(sector_peer_count) + " stored same-sector company histories",
        })
        findings.append({
            "metric": "relative_3m_vs_sector_median_pp",
            "value": sector_comparison["company_relative_3m_percentage_points"],
            "unit": "percentage_points",
            "basis": str(sector_peer_count) + " stored same-sector company histories",
        })

    recent_prices = [
        {"date": item.get("session_date"), "close": item.get("close"),
         "adjusted_close": item.get("adj_close"), "volume": item.get("volume"),
         "quality": item.get("quality_status")}
        for item in rows[-252:]
    ]
    source_as_of = {
        "market_daily": latest_date,
        "financials": latest_financial.get("period_end") if latest_financial else None,
        "ownership": (ownership_latest.get("quarter_end") or ownership_latest.get("period_end"))
                     if ownership_latest else None,
        "corporate_events": max((str(item.get("event_date") or "") for item in event_payloads), default=None),
        "nifty50_benchmark_sessions": common_benchmark_sessions,
        "institutional_flows": (flows or {}).get("Date"),
        "derivatives_positioning": (derivatives or {}).get("Date"),
        "foreign_flows": (str((foreign_flows or {}).get("Year")) + "-" + str((foreign_flows or {}).get("Month"))
                          if foreign_flows else None),
        "bond_yield": (bond_yield or {}).get("Date"),
        "forex": (forex or {}).get("Date"),
        "cpi": (cpi or {}).get("Date"),
        "rbi_policy": (policy or {}).get("Date"),
    }

    return {
        "symbol": symbol, "generated_at": datetime.now(timezone.utc).isoformat(),
        "company": instrument,
        "last_session": latest_date, "market_rows": len(rows), "series_source": series_source,
        "verification_counts": dict(verification),
        "provider_coverage": dict(provider_coverage),
        "metrics": metrics, "findings": findings,
        "quality_flags": quality_flags,
        "financial_periods": len(periods), "latest_financial_period": latest_financial,
        "financial_findings": financial_findings,
        "ownership_periods": len(ownership), "latest_ownership": ownership_latest,
        "ownership_changes_percentage_points": ownership_changes,
        "corporate_events": len(event_payloads), "recent_events": event_payloads[:12],
        "market_context": {
            "institutional_flows": flows,
            "derivatives_positioning": derivatives,
            "foreign_flows": foreign_flows,
            "india_10y_bond_yield": bond_yield,
            "forex": forex,
            "cpi": cpi,
            "rbi_policy": policy,
            "world_bank_observations": len(world_bank_rows),
            "world_bank_latest_by_indicator": world_bank_latest,
        },
        "sector_comparison": sector_comparison,
        "source_as_of": source_as_of,
        "price_history": recent_prices,
        "analysis_scope": "Descriptive research only. No forecasts, buy/sell signals or trade execution.",
    }

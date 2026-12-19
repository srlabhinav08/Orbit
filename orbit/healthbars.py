"""Three plain-English health bars, each 0-100 and benchmarked twice:
against the industry average (same-sector peers you have data for) and
against the company's own history. Serious substance, simple words:

1. STOCK HEALTH BAR    — profitability + leverage + cash backing, blended.
2. BANKRUPTCY-RISK BAR — distress risk (HIGH bar = HIGHER risk, read carefully).
                         Built from leverage, interest-bearing debt load and
                         cash-conversion weakness. It is a transparent scorecard,
                         NOT Altman's Z-score (that needs market cap + retained
                         earnings + EBIT + working capital, which we do not
                         reliably have) — and never a prediction of default.
3. CASH-FLOW BAR       — is reported profit backed by real cash, consistently?

Every component shows its raw value, formula, and the two benchmarks.
Missing inputs are stated, never invented; bars degrade gracefully with
an explicit "based on N of M checks" note.
"""
import math
from statistics import mean, median

from .analysis import _num
from .db import get_records

BANDS = [(80, "Strong"), (65, "Healthy"), (50, "Watch"), (35, "Weak"), (0, "Distressed")]


def _band(score):
    for lo, label in BANDS:
        if score >= lo:
            return label
    return "Distressed"


def _clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


def _financial_periods(symbol):
    rows = [i["payload"] for i in get_records("financials", symbol, limit=200)]
    rows.sort(key=lambda r: str(r.get("period_end") or ""))
    return rows


def _sector_of(symbol):
    inst = get_records("instruments", symbol, limit=10)
    for item in inst:
        sector = item["payload"].get("sector")
        if sector:
            return str(sector)
    return None


def _peer_symbols(symbol, sector):
    if not sector:
        return []
    peers = set()
    for item in get_records("instruments", limit=50000):
        p = item["payload"]
        ps = str(p.get("symbol") or item.get("symbol") or "").upper()
        if ps and ps != symbol and str(p.get("sector") or "").casefold() == sector.casefold():
            peers.add(ps)
    return sorted(peers)


def _latest_ratios(periods):
    """Latest-period ratios from the stored statements (None-safe)."""
    if not periods:
        return {}
    latest = periods[-1]
    rev = _num(latest.get("revenue"))
    op = _num(latest.get("operating_profit"))
    net = _num(latest.get("net_profit"))
    debt = _num(latest.get("total_debt"))
    ocf = _num(latest.get("operating_cash_flow"))
    out = {"period_end": latest.get("period_end")}
    if rev:
        if op is not None:
            out["operating_margin_pct"] = op / rev * 100
        if net is not None:
            out["net_margin_pct"] = net / rev * 100
        if debt is not None:
            out["debt_to_revenue"] = debt / rev
    if net and ocf is not None:
        out["ocf_to_net_profit"] = ocf / net
    return out


def _ratio_history(periods, key):
    vals = []
    for p in periods:
        r = _latest_ratios([p])
        v = r.get(key)
        if isinstance(v, (int, float)) and math.isfinite(v):
            vals.append((str(p.get("period_end") or ""), v))
    return vals


def _benchmarks(symbol, periods, ratio_key, fmt="{:.2f}"):
    """Industry median (same-sector peers with data) + own-history median."""
    sector = _sector_of(symbol)
    peer_vals = []
    for peer in _peer_symbols(symbol, sector):
        pr = _latest_ratios(_financial_periods(peer))
        if isinstance(pr.get(ratio_key), (int, float)):
            peer_vals.append(pr[ratio_key])
    industry = median(peer_vals) if len(peer_vals) >= 2 else None
    own = [v for _, v in _ratio_history(periods, ratio_key)]
    own_median = median(own) if own else None
    return {
        "industry_average": (round(industry, 4) if industry is not None else None),
        "industry_peers_used": len(peer_vals),
        "own_history_median": (round(own_median, 4) if own_median is not None else None),
        "own_periods_used": len(own),
        "_fmt": fmt,
    }


def _component(name, label, value, formula, score, benchmarks, higher_is_better=True):
    return {
        "key": name, "label": label,
        "value": (round(value, 4) if isinstance(value, (int, float)) else value),
        "formula": formula,
        "score_0_100": (round(score, 1) if score is not None else None),
        "higher_is_better": higher_is_better,
        "industry_average": benchmarks.get("industry_average"),
        "industry_peers_used": benchmarks.get("industry_peers_used", 0),
        "own_history_median": benchmarks.get("own_history_median"),
        "own_periods_used": benchmarks.get("own_periods_used", 0),
    }


def _score_margin(value, good, bad):
    """Map a margin % onto 0-100 between bad and good anchor points."""
    if value is None:
        return None
    if good == bad:
        return 50.0
    t = (value - bad) / (good - bad)
    return _clamp(t * 100)


def _score_debt(value):
    """Debt/revenue: 0 -> 100 (safe), >=3 -> 0 (very levered)."""
    if value is None:
        return None
    return _clamp(100 - (value / 3.0) * 100)


def _score_ocf_ratio(value):
    """OCF/net profit: >=1.0 -> 100 (fully cash-backed), 0 -> 0, negative -> 0."""
    if value is None:
        return None
    return _clamp(value * 100)


def health_bars(symbol):
    symbol = symbol.strip().upper()
    periods = _financial_periods(symbol)
    if not periods:
        return {
            "symbol": symbol, "available": False,
            "message": ("No financial statements stored for " + symbol + " yet, so health bars cannot be "
                        "calculated honestly. Fetch data (Step 1) or import statements / a Screener export (Step 5). "
                        "ORBIT never invents missing numbers."),
        }
    latest = _latest_ratios(periods)
    sector = _sector_of(symbol)

    # ---------- 1) STOCK HEALTH BAR ----------
    health_components = []
    opm_score = _score_margin(latest.get("operating_margin_pct"), good=25.0, bad=-5.0)
    health_components.append(_component(
        "operating_margin_pct", "Operating margin — profit kept from every ₹100 of sales",
        latest.get("operating_margin_pct"), "operating profit ÷ revenue × 100",
        opm_score, _benchmarks(symbol, periods, "operating_margin_pct"), True))
    nm_score = _score_margin(latest.get("net_margin_pct"), good=20.0, bad=-5.0)
    health_components.append(_component(
        "net_margin_pct", "Net margin — final profit kept from every ₹100 of sales",
        latest.get("net_margin_pct"), "net profit ÷ revenue × 100",
        nm_score, _benchmarks(symbol, periods, "net_margin_pct"), True))
    debt_score = _score_debt(latest.get("debt_to_revenue"))
    health_components.append(_component(
        "debt_to_revenue", "Debt load — years of sales needed to repay total debt",
        latest.get("debt_to_revenue"), "total debt ÷ revenue",
        debt_score, _benchmarks(symbol, periods, "debt_to_revenue"), False))
    ocf_conv_score = _score_ocf_ratio(latest.get("ocf_to_net_profit"))
    health_components.append(_component(
        "ocf_to_net_profit", "Cash backing — is profit real cash?",
        latest.get("ocf_to_net_profit"), "operating cash flow ÷ net profit",
        ocf_conv_score, _benchmarks(symbol, periods, "ocf_to_net_profit"), True))
    scored = [c for c in health_components if c["score_0_100"] is not None]
    health_score = round(mean([c["score_0_100"] for c in scored]), 1) if scored else None

    # ---------- 2) BANKRUPTCY-RISK BAR (higher = riskier) ----------
    risk_components = []
    # Leverage risk: inverse of debt score
    lev_risk = (100 - debt_score) if debt_score is not None else None
    risk_components.append(_component(
        "leverage_risk", "Leverage risk — how much debt the business carries",
        latest.get("debt_to_revenue"), "risk = 100 − safety score; safety falls as debt ÷ revenue rises toward 3",
        lev_risk, _benchmarks(symbol, periods, "debt_to_revenue"), False))
    # Profitability risk: thin/negative net margin
    prof_risk = (100 - nm_score) if nm_score is not None else None
    risk_components.append(_component(
        "profitability_risk", "Profitability risk — thin or negative margins leave no cushion",
        latest.get("net_margin_pct"), "risk = 100 − margin score; score falls as net margin approaches −5%",
        prof_risk, _benchmarks(symbol, periods, "net_margin_pct"), False))
    # Cash-conversion risk: profits not turning into cash
    cash_risk = (100 - ocf_conv_score) if ocf_conv_score is not None else None
    risk_components.append(_component(
        "cash_conversion_risk", "Cash-conversion risk — profit that never becomes cash",
        latest.get("ocf_to_net_profit"), "risk = 100 − cash-backing score (OCF ÷ net profit)",
        cash_risk, _benchmarks(symbol, periods, "ocf_to_net_profit"), False))
    risk_scored = [c for c in risk_components if c["score_0_100"] is not None]
    risk_score = round(mean([c["score_0_100"] for c in risk_scored]), 1) if risk_scored else None

    # ---------- 3) CASH-FLOW BAR ----------
    cf_components = []
    cf_components.append(_component(
        "ocf_to_net_profit", "Cash backing of profit (latest period)",
        latest.get("ocf_to_net_profit"), "operating cash flow ÷ net profit; ≥1.0 means profit is fully cash-backed",
        ocf_conv_score, _benchmarks(symbol, periods, "ocf_to_net_profit"), True))
    ocf_history = _ratio_history(periods, "ocf_to_net_profit")
    consist_vals = [v for _, v in ocf_history]
    consistency = None
    if len(consist_vals) >= 2:
        positive_share = sum(1 for v in consist_vals if v > 0) / len(consist_vals)
        consistency = round(positive_share * 100, 1)
    cf_components.append(_component(
        "ocf_consistency", "Consistency — share of periods with positive operating cash conversion",
        (round(mean(consist_vals), 4) if consist_vals else None),
        "count of periods with OCF ÷ net profit > 0 ÷ total periods with data",
        consistency, _benchmarks(symbol, periods, "ocf_to_net_profit"), True))
    cf_scored = [c for c in cf_components if c["score_0_100"] is not None]
    cf_score = round(mean([c["score_0_100"] for c in cf_scored]), 1) if cf_scored else None

    cash_growth = None
    if len(periods) >= 2:
        old, new = _num(periods[-2].get("operating_cash_flow")), _num(periods[-1].get("operating_cash_flow"))
        if old:
            cash_growth = round((new / old - 1) * 100, 4)

    return {
        "symbol": symbol, "available": True,
        "sector": sector,
        "latest_period": latest.get("period_end"),
        "periods_used": len(periods),
        "bars": [
            {
                "key": "stock_health", "title": "Stock health bar",
                "subtitle": "How solid is the business right now? (100 = strongest)",
                "score_0_100": health_score,
                "band": _band(health_score) if health_score is not None else "Unknown",
                "direction_note": "Higher is healthier.",
                "components": health_components,
                "checks_available": f"{len(scored)} of {len(health_components)} checks had data",
                "plain_english": _health_sentence(symbol, health_score, latest),
            },
            {
                "key": "bankruptcy_risk", "title": "Bankruptcy-risk bar — READ CAREFULLY",
                "subtitle": "Distress risk scorecard (100 = HIGHEST risk). The opposite direction to the other bars.",
                "score_0_100": risk_score,
                "band": ("Severe distress signals" if risk_score is not None and risk_score >= 80 else
                         "High risk" if risk_score is not None and risk_score >= 65 else
                         "Elevated risk" if risk_score is not None and risk_score >= 50 else
                         "Moderate risk" if risk_score is not None and risk_score >= 35 else
                         "Low distress signals" if risk_score is not None else "Unknown"),
                "direction_note": "HIGHER bar = HIGHER risk. Do not read this like the health bar.",
                "components": risk_components,
                "checks_available": f"{len(risk_scored)} of {len(risk_components)} risk checks had data",
                "plain_english": _risk_sentence(symbol, risk_score, latest),
                "limits": ("Transparent scorecard built from leverage, margin cushion and cash conversion — "
                           "NOT Altman's Z-score (that needs market value, retained earnings, EBIT and working "
                           "capital, which ORBIT does not reliably hold) and NOT a prediction that this company "
                           "will default. Vendor statement data can be revised; verify against filings."),
            },
            {
                "key": "cash_flow", "title": "Cash-flow bar",
                "subtitle": "Is the profit real cash, period after period? (100 = fully cash-backed, consistently)",
                "score_0_100": cf_score,
                "band": _band(cf_score) if cf_score is not None else "Unknown",
                "direction_note": "Higher is stronger cash backing.",
                "components": cf_components,
                "checks_available": f"{len(cf_scored)} of {len(cf_components)} cash checks had data",
                "cashflow_growth_pct_vs_prior_period": cash_growth,
                "plain_english": _cash_sentence(symbol, cf_score, latest, cash_growth),
            },
        ],
        "method": ("Each bar averages 0–100 component scores. Every component shows its raw value, the exact "
                   "formula, the same-sector industry median (from peers whose statements you have stored — "
                   "labelled with how many peers were used), and this company's own-history median. Where a "
                   "benchmark does not exist yet, ORBIT says so instead of inventing one. Statement values are "
                   "vendor/user-supplied aggregates: check important numbers against company filings."),
    }


def _health_sentence(symbol, score, latest):
    if score is None:
        return f"No usable statement ratios for {symbol} yet — the health bar stays unknown rather than guessed."
    parts = []
    if latest.get("operating_margin_pct") is not None:
        parts.append(f"operating margin {latest['operating_margin_pct']:.1f}%")
    if latest.get("debt_to_revenue") is not None:
        parts.append(f"debt equal to {latest['debt_to_revenue']:.2f}× a year's sales")
    if latest.get("ocf_to_net_profit") is not None:
        parts.append(f"cash backing {latest['ocf_to_net_profit']:.2f}× profit")
    detail = ("; ".join(parts) + ".") if parts else ""
    return (f"{symbol}'s stock health is {_band(score).lower()} ({score:.0f}/100). {detail} "
            "Compare each component below with its industry average and its own history before concluding anything.")


def _risk_sentence(symbol, score, latest):
    if score is None:
        return f"Not enough data to score distress risk for {symbol} — unknown, not zero-risk."
    label = ("severe distress signals are present" if score >= 80 else
             "distress risk looks high" if score >= 65 else
             "distress risk is elevated" if score >= 50 else
             "distress risk looks moderate" if score >= 35 else
             "distress signals look low")
    return (f"For {symbol}, the bankruptcy-risk bar reads {score:.0f}/100 — {label}. "
            "Remember: on THIS bar, higher is worse. It summarises leverage, margin cushion and cash "
            "conversion from stored statements; it cannot see upcoming defaults, fraud, or refinancing walls.")


def _cash_sentence(symbol, score, latest, growth):
    if score is None:
        return f"No cash-flow data stored for {symbol} yet — this bar stays unknown."
    backing = latest.get("ocf_to_net_profit")
    txt = f"{symbol}'s cash-flow bar is {_band(score).lower()} ({score:.0f}/100)"
    if backing is not None:
        txt += (f": latest operating cash flow was {backing:.2f}× net profit" +
                (" — profit more than backed by cash." if backing >= 1 else
                 " — profit is only partly backed by cash; check receivables and working capital." if backing > 0 else
                 " — cash conversion is negative; reported profit is not turning into operating cash."))
    if growth is not None:
        txt += f" Operating cash flow changed by {growth:.1f}% versus the prior stored period."
    return txt

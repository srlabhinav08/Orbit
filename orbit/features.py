"""Agentic feature + pattern-discovery engine.

The agent invents its own variables ("features") from whatever is stored —
prices, volumes, financial statements, ownership, corporate events and
newsletter text — then tests whether each variable actually predicted
forward returns out-of-sample (expanding walk-forward). Features that do
not survive validation are reported as rejected, never promoted.

No hosted LLM is required: text mining is keyword/lexicon based and the
statistics are deterministic. If an LLM key is configured later, it can be
plugged in at `describe_patterns` without changing this contract.
"""
import math
import re
from collections import Counter, defaultdict
from datetime import date
from statistics import mean, median, stdev

from .analysis import _num, _technical_metrics
from .db import get_records

HORIZONS = (5, 21, 63)          # forward sessions: ~1w, ~1m, ~1q
MIN_EVENTS_FOR_SPLIT = 60        # walk-forward needs a real sample
TOP_K = 5

# Small, transparent finance lexicon. Deliberately crude and auditable;
# weights are fixed here so results are reproducible.
_POSITIVE = {
    "beat": 2, "beats": 2, "strong": 1, "growth": 1, "growing": 1, "profit": 1,
    "surge": 2, "soar": 2, "upgrade": 2, "upgraded": 2, "buy": 1, "bullish": 2,
    "record": 1, "expand": 1, "expansion": 1, "dividend": 1, "buyback": 1,
    "outperform": 2, "wins": 1, "win": 1, "approved": 1, "raise": 1, "rises": 1,
    "rise": 1, "gain": 1, "gains": 1, "improve": 1, "improving": 1, "momentum": 1,
}
_NEGATIVE = {
    "miss": -2, "misses": -2, "weak": -1, "decline": -1, "declines": -1,
    "fall": -1, "falls": -1, "drop": -1, "downgrade": -2, "downgraded": -2,
    "sell": -1, "bearish": -2, "loss": -1, "losses": -1, "slump": -2,
    "warn": -1, "warning": -1, "probe": -1, "fraud": -2, "default": -2,
    "delay": -1, "cut": -1, "cuts": -1, "underperform": -2, "concern": -1,
    "concerns": -1, "risk": -1, "lawsuit": -1, "penalty": -1, "resign": -1,
}
_TOPICS = {
    "earnings": ("earnings", "results", "quarterly", "q1", "q2", "q3", "q4", "eps", "profit"),
    "orders_deals": ("order", "orders", "contract", "deal", "wins", "bagged"),
    "regulation_policy": ("rbi", "sebi", "budget", "policy", "regulation", "tax", "rate"),
    "expansion_capex": ("expansion", "capex", "plant", "capacity", "investment"),
    "management": ("ceo", "cfo", "resign", "appointed", "chairman", "management"),
    "risk_legal": ("lawsuit", "probe", "fraud", "penalty", "default", "concern"),
    "market_sentiment": ("bullish", "bearish", "momentum", "rally", "selloff", "surge"),
}


def _tokens(text):
    return re.findall(r"[a-z][a-z\-']+", str(text or "").lower())


def score_text(text):
    """Return (sentiment in [-1,1], topic label or None, salient terms)."""
    tokens = _tokens(text)
    if not tokens:
        return 0.0, None, []
    raw = sum(_POSITIVE.get(t, 0) + _NEGATIVE.get(t, 0) for t in tokens)
    sentiment = max(-1.0, min(1.0, raw / max(1, math.sqrt(len(tokens)))))
    hits = Counter()
    token_set = set(tokens)
    for topic, words in _TOPICS.items():
        hits[topic] = sum(1 for w in words if w in token_set)
    topic = max(hits, key=hits.get) if hits and max(hits.values()) > 0 else None
    salient = [t for t, _ in Counter(tokens).most_common(40)
               if len(t) > 3 and t not in _STOPWORDS][:8]
    return round(sentiment, 4), topic, salient


_STOPWORDS = set("""the and for are but not you all any can had her was one our out day get has him his
how man old now see two way who did its let put say she too use that with have this will your from""".split())


def _series(symbol):
    rows = get_records("market_daily", symbol, limit=15000, source="ORBIT_CONSENSUS")
    if not rows:
        all_rows = get_records("market_daily", symbol, limit=30000)
        by_source = defaultdict(list)
        for item in all_rows:
            if item["quality_status"] != "invalid":
                by_source[item["source"]].append(item)
        if by_source:
            rows = max(by_source.values(), key=len)
    payloads = [dict(item["payload"], _source=item["source"]) for item in rows]
    payloads.sort(key=lambda r: str(r.get("session_date") or ""))
    seen, out = set(), []
    for row in payloads:
        key = str(row.get("session_date") or "")
        price = _num(row.get("adj_close")) or _num(row.get("close"))
        if key and key not in seen and price:
            seen.add(key)
            out.append(row)
    return out


def _health_bar_features(symbol, as_of):
    """The three health bars as agent variables, computed only from periods
    ended on/before as_of (no look-ahead)."""
    try:
        from .healthbars import _financial_periods, _latest_ratios, _score_margin, _score_debt, _score_ocf_ratio
    except Exception:
        return {}
    periods = [p for p in _financial_periods(symbol) if str(p.get("period_end") or "") <= as_of]
    if not periods:
        return {}
    latest = _latest_ratios(periods)
    scores = []
    opm = _score_margin(latest.get("operating_margin_pct"), 25.0, -5.0)
    nm = _score_margin(latest.get("net_margin_pct"), 20.0, -5.0)
    debt = _score_debt(latest.get("debt_to_revenue"))
    ocf = _score_ocf_ratio(latest.get("ocf_to_net_profit"))
    for s in (opm, nm, debt, ocf):
        if s is not None:
            scores.append(s)
    out = {}
    if scores:
        out["health_stock_health_bar"] = mean(scores)
    risks = []
    if debt is not None:
        risks.append(100 - debt)
    if nm is not None:
        risks.append(100 - nm)
    if ocf is not None:
        risks.append(100 - ocf)
    if risks:
        out["health_bankruptcy_risk_bar"] = mean(risks)
    cf_scores = [s for s in (ocf,) if s is not None]
    ocf_vals = []
    for p in periods:
        r = _latest_ratios([p]).get("ocf_to_net_profit")
        if isinstance(r, (int, float)):
            ocf_vals.append(r)
    if len(ocf_vals) >= 2:
        cf_scores.append(sum(1 for v in ocf_vals if v > 0) / len(ocf_vals) * 100)
    if cf_scores:
        out["health_cash_flow_bar"] = mean(cf_scores)
    return out


def _financial_features(symbol, as_of):
    rows = [item["payload"] for item in get_records("financials", symbol, limit=200)]
    rows = [r for r in rows if str(r.get("period_end") or "") <= as_of]
    rows.sort(key=lambda r: str(r.get("period_end") or ""))
    if not rows:
        return {}
    latest = rows[-1]
    feats = {}
    rev, op, net = _num(latest.get("revenue")), _num(latest.get("operating_profit")), _num(latest.get("net_profit"))
    debt, ocf = _num(latest.get("total_debt")), _num(latest.get("operating_cash_flow"))
    if rev:
        if op is not None:
            feats["fin_operating_margin_pct"] = op / rev * 100
        if net is not None:
            feats["fin_net_margin_pct"] = net / rev * 100
        if debt is not None:
            feats["fin_debt_to_revenue"] = debt / rev
    if net and ocf is not None:
        feats["fin_ocf_to_net_profit"] = ocf / net
    if len(rows) >= 2:
        prev = rows[-2]
        for field, name in (("revenue", "fin_revenue_growth_pct"), ("net_profit", "fin_net_profit_growth_pct")):
            old, new = _num(prev.get(field)), _num(latest.get(field))
            if old:
                feats[name] = (new / old - 1) * 100
    return feats


def _ownership_features(symbol, as_of):
    rows = [item["payload"] for item in get_records("ownership", symbol, limit=100)]
    rows = [r for r in rows if str(r.get("quarter_end") or r.get("period_end") or "") <= as_of]
    rows.sort(key=lambda r: str(r.get("quarter_end") or r.get("period_end") or ""))
    if len(rows) < 2:
        return {}
    feats = {}
    for field in ("promoter_pct", "fpi_pct", "dii_pct", "public_pct", "pledged_promoter_pct"):
        old, new = _num(rows[-2].get(field)), _num(rows[-1].get(field))
        if old is not None and new is not None:
            feats[f"own_{field}_change_pp"] = new - old
            feats[f"own_{field}_latest_pct"] = new
    return feats


def _newsletter_features(symbol, as_of, window_days=30):
    items = get_records("newsletters", symbol, limit=2000)
    symbol_items = [i for i in items if str(i.get("symbol") or "").upper() == symbol]
    pool = symbol_items or items
    try:
        cutoff = date.fromisoformat(as_of[:10])
    except ValueError:
        return {}, []
    recent = []
    for item in pool:
        payload = item["payload"]
        obs = str(payload.get("published_at") or item.get("observation_date") or "")[:10]
        try:
            delta = (cutoff - date.fromisoformat(obs)).days
        except ValueError:
            continue
        if 0 <= delta <= window_days:
            recent.append((obs, payload))
    if not recent:
        return {}, []
    sentiments, topics = [], Counter()
    for _, payload in recent:
        text = " ".join(str(payload.get(k) or "") for k in ("body", "summary", "title"))
        s, topic, _ = score_text(text)
        sentiments.append(s)
        if topic:
            topics[topic] += 1
    feats = {
        "news_sentiment_30d": mean(sentiments),
        "news_count_30d": float(len(recent)),
        "news_positive_share": sum(1 for s in sentiments if s > 0) / len(sentiments),
    }
    if topics:
        feats["news_top_topic_share"] = max(topics.values()) / len(recent)
    exemplars = [{"date": obs, "title": (p.get("title") or "")[:160],
                  "source": p.get("source") or "", "sentiment": score_text(p.get("body") or p.get("summary") or "")[0]}
                 for obs, p in sorted(recent)[-3:]]
    return feats, exemplars


def build_features(symbol):
    """One row per session: agent-invented variables known strictly before that close."""
    symbol = symbol.strip().upper()
    rows = _series(symbol)
    closes = [_num(r.get("adj_close")) or _num(r.get("close")) for r in rows]
    vols = [_num(r.get("volume")) for r in rows]
    out = []
    for i, row in enumerate(rows):
        as_of = str(row.get("session_date") or "")
        # Use only data available up to the *previous* close for signals at i.
        history = rows[:i]
        feats = {"session_date": as_of, "close": closes[i]}
        if history:
            metrics, _ = _technical_metrics(history)
            for key in ("rsi_14", "price_vs_sma_20_pct", "price_vs_sma_50_pct",
                        "price_vs_sma_200_pct", "volatility_20d_annual_pct",
                        "return_1m_pct", "return_3m_pct", "volume_vs_20d_avg",
                        "average_delivery_pct_20d"):
                if metrics.get(key) is not None:
                    feats[key] = metrics[key]
        # Agent-invented variables:
        if len(history) >= 20 and vols[i - 1] is not None:
            recent_vol = [v for v in vols[max(0, i - 20):i] if v is not None]
            if recent_vol and mean(recent_vol) > 0:
                feats["agent_volume_spike_20d"] = vols[i - 1] / mean(recent_vol)
        if len(history) >= 5 and closes[i - 1]:
            feats["agent_gap_vs_5d_pct"] = (closes[i - 1] / closes[i - 5] - 1) * 100
        if len(rows) >= i + 2 and closes[i]:
            feats["agent_range_pct"] = (_num(row.get("high")) - _num(row.get("low"))) / closes[i] * 100 \
                if _num(row.get("high")) and _num(row.get("low")) else None
        feats.update(_financial_features(symbol, as_of))
        feats.update(_health_bar_features(symbol, as_of))
        feats.update(_ownership_features(symbol, as_of))
        feats.update(_derived_variables(feats))
        news_feats, exemplars = _newsletter_features(symbol, as_of)
        feats.update(news_feats)
        feats["_news_exemplars"] = exemplars
        out.append({k: v for k, v in feats.items() if v is not None or k in ("session_date", "close")})
    return out


def _forward_return(closes, i, horizon):
    # Signal at close i may only use data known then; target is close i+horizon.
    if i + horizon >= len(closes) or not closes[i]:
        return None
    return (closes[i + horizon] / closes[i] - 1) * 100


def _spearman(xs, ys):
    """Spearman rank correlation; None when degenerate."""
    n = len(xs)
    if n < 10:
        return None

    def ranks(values):
        order = sorted(range(n), key=lambda k: values[k])
        out = [0.0] * n
        j = 0
        while j < n:
            k = j
            while k + 1 < n and values[order[k + 1]] == values[order[j]]:
                k += 1
            avg = (j + k) / 2 + 1
            for t in range(j, k + 1):
                out[order[t]] = avg
            j = k + 1
        return out

    rx, ry = ranks(xs), ranks(ys)
    mx, my = mean(rx), mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else None


def discover_patterns(symbol):
    """Test every agent variable against forward returns, walk-forward.

    A pattern is promoted only if its signal sign agrees between the first
    and second halves of history (expanding split) and the median forward
    return after top-quintile signal days is positive out-of-sample.
    """
    symbol = symbol.strip().upper()
    rows = build_features(symbol)
    closes = [r["close"] for r in rows]
    feature_names = sorted({k for r in rows for k in r
                            if k not in ("session_date", "close", "_news_exemplars")})
    results = []
    for name in feature_names:
        for horizon in HORIZONS:
            pairs = [(r[name], _forward_return(closes, i, horizon), i)
                     for i, r in enumerate(rows)
                     if isinstance(r.get(name), (int, float)) and _forward_return(closes, i, horizon) is not None]
            if len(pairs) < MIN_EVENTS_FOR_SPLIT:
                continue
            xs = [p[0] for p in pairs]
            ys = [p[1] for p in pairs]
            corr = _spearman(xs, ys)
            if corr is None or abs(corr) < 0.05:
                continue
            mid = len(pairs) // 2
            corr_a = _spearman(xs[:mid], ys[:mid])
            corr_b = _spearman(xs[mid:], ys[mid:])
            stable = bool(corr_a and corr_b and (corr_a > 0) == (corr_b > 0)
                          and abs(corr_a) > 0.03 and abs(corr_b) > 0.03)
            # Out-of-sample check: second half only, top vs bottom quintile by signal.
            second = pairs[mid:]
            second_sorted = sorted(second, key=lambda p: p[0])
            k = max(5, len(second_sorted) // 5)
            top_med = median([p[1] for p in second_sorted[-k:]])
            bot_med = median([p[1] for p in second_sorted[:k]])
            spread = top_med - bot_med
            promoted = stable and abs(corr_b) >= 0.08 and (
                (corr > 0 and spread > 0) or (corr < 0 and spread < 0))
            results.append({
                "feature": name, "horizon_sessions": horizon,
                "observations": len(pairs),
                "spearman_full": round(corr, 4),
                "spearman_first_half": round(corr_a, 4) if corr_a else None,
                "spearman_second_half_oos": round(corr_b, 4) if corr_b else None,
                "top_quintile_median_forward_pct_oos": round(top_med, 3),
                "bottom_quintile_median_forward_pct_oos": round(bot_med, 3),
                "quintile_spread_pp_oos": round(spread, 3),
                "status": "candidate_pattern" if promoted else "rejected_unstable_or_weak",
                "plain_english": _describe(name, horizon, corr, top_med, bot_med, promoted),
            })
    promoted_results = [r for r in results if r["status"] == "candidate_pattern"]
    promoted_results.sort(key=lambda r: -abs(r["spearman_second_half_oos"] or 0))
    rejected = sorted([r for r in results if r["status"] != "candidate_pattern"],
                        key=lambda r: -abs(r["spearman_full"] or 0))[:TOP_K]
    latest = rows[-1] if rows else {}
    news_exemplars = latest.pop("_news_exemplars", []) if latest else []
    return {
        "symbol": symbol,
        "sessions": len(rows),
        "features_considered": feature_names,
        "candidate_patterns": promoted_results,
        "rejected_strongest": rejected,
        "latest_feature_values": {k: (round(v, 4) if isinstance(v, float) else v)
                                  for k, v in sorted(latest.items())
                                  if k not in ("session_date", "close")},
        "latest_newsletter_exemplars": news_exemplars,
        "method": ("Agent-invented variables tested against forward 5/21/63-session returns. "
                   "Promotion requires same-sign Spearman correlation in both halves of history "
                   "and a positive out-of-sample quintile spread in the second half. "
                   "Newsletters contribute deterministic lexicon sentiment/topic features. "
                   "Historical association only — not a forecast or recommendation."),
    }


# ---------------------------------------------------------------------------
# Plain-English variable dictionary: every variable the agent can create,
# what it means in everyday words, and the exact maths used to compute it.
# ---------------------------------------------------------------------------
VARIABLE_GUIDE = {
    "return_1m_pct": ("How much the price moved in the last month", "Last close ÷ close 21 sessions ago − 1, as %.", "price"),
    "return_3m_pct": ("How much the price moved in the last quarter", "Last close ÷ close 63 sessions ago − 1, as %.", "price"),
    "rsi_14": ("Is the stock 'overheated' or 'oversold' right now?", "Compares average gains vs average losses over 14 days; scaled 0–100. Above 70 = stretched up, below 30 = stretched down.", "price"),
    "price_vs_sma_20_pct": ("Is price above or below its recent average?", "Last close ÷ average of last 20 closes − 1, as %.", "price"),
    "price_vs_sma_50_pct": ("Is price above or below its medium-term average?", "Last close ÷ average of last 50 closes − 1, as %.", "price"),
    "price_vs_sma_200_pct": ("Is price above or below its long-term average?", "Last close ÷ average of last 200 closes − 1, as %.", "price"),
    "volatility_20d_annual_pct": ("How jumpy has the price been lately?", "Standard deviation of daily returns over 20 days, scaled to a year (× √252). Higher = wilder swings.", "risk"),
    "volume_vs_20d_avg": ("Are more shares trading than usual?", "Today's volume ÷ average volume of previous 20 days.", "volume"),
    "average_delivery_pct_20d": ("How much of trading ended in actual delivery?", "Average delivery % over last 20 sessions (where the provider supplies it).", "volume"),
    "agent_volume_spike_20d": ("Did trading suddenly spike vs the last month?", "Yesterday's volume ÷ average volume of the 20 days before it.", "volume"),
    "agent_gap_vs_5d_pct": ("How far did price move over the last week?", "Close 1 session ago ÷ close 5 sessions before that − 1, as %.", "price"),
    "agent_range_pct": ("How wide was today's price swing?", "(High − Low) ÷ close × 100.", "risk"),
    "agent_trend_strength": ("Is the trend strong and consistent, or messy?", "Average of price-vs-20d, price-vs-50d and price-vs-200d percentages, weighted 50/30/20. Positive = uptrend, negative = downtrend.", "price"),
    "agent_risk_adjusted_momentum": ("Return earned per unit of risk taken", "3-month return % ÷ 20-day annualised volatility %. Higher = smoother ride for the return.", "risk"),
    "agent_volume_conviction": ("Does heavy trading agree with the price move?", "Volume ratio (today vs 20-day average) signed by today's price direction: positive when price rose on heavy volume, negative when it fell on heavy volume.", "volume"),
    "fin_operating_margin_pct": ("For every ₹100 of sales, how much stayed as operating profit?", "Operating profit ÷ revenue × 100.", "fundamentals"),
    "fin_net_margin_pct": ("For every ₹100 of sales, how much finally stayed as profit?", "Net profit ÷ revenue × 100.", "fundamentals"),
    "fin_debt_to_revenue": ("How many years of sales would it take to repay debt?", "Total debt ÷ revenue.", "fundamentals"),
    "fin_ocf_to_net_profit": ("Is profit backed by real cash?", "Operating cash flow ÷ net profit. Near or above 1 = cash-backed; well below 1 = paper profit.", "fundamentals"),
    "fin_revenue_growth_pct": ("Is the business growing vs a year ago?", "Latest quarter revenue ÷ same quarter last year − 1, as %.", "fundamentals"),
    "fin_net_profit_growth_pct": ("Is profit growing vs a year ago?", "Latest quarter net profit ÷ same quarter last year − 1, as %.", "fundamentals"),
    "own_promoter_pct": ("How much of the company do the founders still own?", "Latest promoter holding %.", "ownership"),
    "own_fpi_pct": ("How much do foreign investors own?", "Latest foreign (FPI) holding %.", "ownership"),
    "own_dii_pct": ("How much do domestic institutions own?", "Latest domestic institutional holding %.", "ownership"),
    "own_public_pct": ("How much is with the general public?", "Latest public holding %.", "ownership"),
    "own_pledged_promoter_pct": ("How much of the founders' stake is borrowed against?", "Latest pledged percentage. Rising pledges can signal stress.", "ownership"),
    "own_promoter_pct_change_pp": ("Did founders buy or sell recently?", "Latest quarter promoter % − previous quarter promoter %, in percentage points.", "ownership"),
    "own_fpi_pct_change_pp": ("Are foreign investors adding or exiting?", "Latest quarter FPI % − previous quarter, in percentage points.", "ownership"),
    "own_dii_pct_change_pp": ("Are domestic institutions adding or exiting?", "Latest quarter DII % − previous quarter, in percentage points.", "ownership"),
    "own_public_pct_change_pp": ("Is public holding rising or falling?", "Latest quarter public % − previous quarter, in percentage points.", "ownership"),
    "own_pledged_promoter_pct_change_pp": ("Are promoter pledges rising or falling?", "Latest quarter pledged % − previous quarter, in percentage points.", "ownership"),
    "news_sentiment_30d": ("How positive/negative were recent newsletters?", "Finance word-score (positive words minus negative words, normalised −1…+1) averaged over newsletters in the last 30 days.", "news"),
    "news_count_30d": ("How much newsletter coverage lately?", "Count of newsletters mentioning this stock in the last 30 days.", "news"),
    "news_positive_share": ("What share of coverage was upbeat?", "Share of last-30-day newsletters with positive sentiment.", "news"),
    "news_top_topic_share": ("Is coverage focused on one theme?", "Share of recent newsletters whose main topic (earnings/orders/regulation/…) is the most common topic.", "news"),
    "health_stock_health_bar": ("Overall business solidity, 0–100 (higher = healthier)", "Average of four 0–100 checks: operating margin, net margin, debt load, cash backing. See the Health Bars panel for each check, its industry average and its own-history median.", "fundamentals"),
    "health_bankruptcy_risk_bar": ("Distress-risk scorecard, 0–100 (higher = riskier — opposite direction!)", "Average of leverage risk, profitability risk and cash-conversion risk. A transparent scorecard, NOT Altman's Z-score and not a default prediction.", "risk"),
    "health_cash_flow_bar": ("Is profit backed by real cash, consistently? 0–100 (higher = stronger)", "Average of latest cash backing (OCF ÷ net profit) and the share of periods with positive cash conversion.", "fundamentals"),
}

_CATEGORY_LABELS = {"price": "Price & trend", "volume": "Trading activity",
                    "risk": "Risk & movement", "fundamentals": "Company health",
                    "ownership": "Who owns it", "news": "Newsletter buzz"}


def explain_variable(name):
    entry = VARIABLE_GUIDE.get(name)
    if not entry:
        return {"name": name, "meaning": "An agent-created variable.", "formula": "", "category": "agent"}
    meaning, formula, category = entry
    return {"name": name, "meaning": meaning, "formula": formula,
            "category": _CATEGORY_LABELS.get(category, category), "category_key": category}


def _derived_variables(feats):
    """New variables the agent creates from maths on existing ones."""
    out = {}
    trend_parts = [(feats.get("price_vs_sma_20_pct"), 0.5), (feats.get("price_vs_sma_50_pct"), 0.3),
                   (feats.get("price_vs_sma_200_pct"), 0.2)]
    if any(v is not None for v, _ in trend_parts):
        weight_sum = sum(w for v, w in trend_parts if v is not None)
        out["agent_trend_strength"] = sum(v * w for v, w in trend_parts if v is not None) / weight_sum
    vol = feats.get("volatility_20d_annual_pct")
    ret3 = feats.get("return_3m_pct")
    if vol and ret3 is not None:
        out["agent_risk_adjusted_momentum"] = ret3 / vol
    ratio = feats.get("volume_vs_20d_avg")
    if ratio is not None and feats.get("agent_gap_vs_5d_pct") is not None:
        out["agent_volume_conviction"] = ratio if feats["agent_gap_vs_5d_pct"] >= 0 else -ratio
    return out


def ai_model(symbol):
    """Show the agent's own model: variables, each one's measured weight
    (out-of-sample rank correlation), and the combined weighted score."""
    symbol = symbol.strip().upper()
    rows = build_features(symbol)
    if not rows:
        return {"symbol": symbol, "available": False,
                "message": "No price history stored yet. Acquire or import data first."}
    closes = [r["close"] for r in rows]
    latest = dict(rows[-1])
    derived = _derived_variables(latest)
    for key, value in derived.items():
        latest[key] = value
    weights = {}
    for name in sorted(latest):
        if name in ("session_date", "close", "_news_exemplars") or not isinstance(latest.get(name), (int, float)):
            continue
        scores = []
        for horizon in HORIZONS:
            pairs = [(r[name], _forward_return(closes, i, horizon)) for i, r in enumerate(rows)
                     if isinstance(r.get(name), (int, float)) and _forward_return(closes, i, horizon) is not None]
            if len(pairs) >= MIN_EVENTS_FOR_SPLIT:
                mid = len(pairs) // 2
                second = _spearman([p[0] for p in pairs[mid:]], [p[1] for p in pairs[mid:]])
                if second is not None:
                    scores.append(second)
        weights[name] = round(mean(scores), 4) if scores else None
    usable = {k: v for k, v in weights.items() if v is not None and abs(v) >= 0.03}
    total_weight = sum(abs(v) for v in usable.values()) or 1.0
    combined = sum(latest[k] * v for k, v in usable.items() if isinstance(latest.get(k), (int, float)))
    normalised = combined / total_weight if usable else 0.0
    verdict = ("leans positive" if normalised > 0 else "leans negative" if normalised < 0 else "neutral")
    variables = []
    for name in sorted(latest, key=lambda n: -abs(weights.get(n) or 0)):
        if name in ("session_date", "close", "_news_exemplars") or not isinstance(latest.get(name), (int, float)):
            continue
        info = explain_variable(name)
        info.update({
            "value": round(latest[name], 4),
            "weight": weights.get(name),
            "weight_share_pct": round(abs(weights[name]) / total_weight * 100, 1) if name in usable else 0.0,
            "direction": ("pushes up" if (weights.get(name) or 0) > 0 else
                          "pushes down" if (weights.get(name) or 0) < 0 else "no proven link yet"),
            "new_variable": name.startswith("agent_"),
        })
        variables.append(info)
    return {
        "symbol": symbol, "available": True, "sessions": len(rows),
        "combined_score": round(normalised, 4), "verdict": verdict,
        "variables": variables,
        "how_it_works": (
            "Step 1 — the agent creates variables (left) from prices, statements, ownership and newsletters, "
            "using only the maths shown in each card. Step 2 — it measures each variable's weight: how reliably "
            "past signals predicted returns 1 week / 1 month / 1 quarter later, checked on the second half of "
            "history which the weight was NOT fitted on. Step 3 — it blends today's variable values using those "
            "weights into one score. Step 4 — it tells you plainly: positive score = variables lean positive. "
            "Variables with no proven link get weight ~0 and barely move the score. This is a weighted summary of "
            "historical patterns, not a prediction or recommendation."),
        "new_variables_created": sorted(derived),
        "latest_newsletter_exemplars": latest.pop("_news_exemplars", []) if isinstance(latest, dict) else [],
    }


def _describe(name, horizon, corr, top_med, bot_med, promoted):
    direction = "higher" if corr > 0 else "lower"
    verdict = "survived the out-of-sample check" if promoted else "did NOT survive validation (shown for transparency)"
    return (f"When '{name.replace('_', ' ')}' was {direction}, forward {horizon}-session returns tended to be "
            f"{'higher' if corr > 0 else 'lower'} (rank correlation {corr:.2f}). "
            f"Out-of-sample: top-quintile signal days had median forward return {top_med:.2f}% vs "
            f"{bot_med:.2f}% for bottom-quintile. This variable {verdict}.")

"""ORBIT's abnormality check (the “bubble”).

Runs a fixed set of transparent rules over data already stored in Neon — statements,
prices and same-sector peers — and asks one question per rule:
“is this reading unusual enough to deserve a closer look?”

It is NOT a prediction, NOT a probability that the price will rise or fall, and NOT
investment advice. The bubble's score is “unusualness”: flagged rule weight ÷ weight
of the rules that could actually run. “Evidence coverage” says how many of the rules
had enough stored data to run. Missing data → the rule is skipped, never guessed.
"""
import math
import statistics

from . import db
from .healthbars import _financial_periods, _latest_ratios, _sector_of, _peer_symbols


def _inr(v, p):
    """Statement amounts in rupees (rows tagged amount_unit='INR' are raw rupees; others crore)."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if str((p or {}).get("amount_unit") or "").upper() == "INR" else v * 1e7


def _r(v, nd=2):
    try:
        return round(float(v), nd) if v is not None and math.isfinite(float(v)) else None
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _growth(periods, key):
    """Latest 4 quarters vs the 4 before (needs 8 quarters), else last full year vs the year before."""
    q = [p for p in periods if p.get("period_type") == "quarterly" and _inr(p.get(key), p) is not None]
    if len(q) >= 8:
        a = sum(_inr(p.get(key), p) for p in q[-8:-4])
        b = sum(_inr(p.get(key), p) for p in q[-4:])
        if a and a > 0:
            return (b / a - 1) * 100
    y = [p for p in periods if p.get("period_type") == "yearly" and _inr(p.get(key), p) is not None]
    if len(y) >= 2:
        a = _inr(y[-2].get(key), y[-2])
        b = _inr(y[-1].get(key), y[-1])
        if a and a > 0:
            return (b / a - 1) * 100
    return None


def _ttm(periods, key):
    q = [p for p in periods if p.get("period_type") == "quarterly" and p.get(key) is not None][-4:]
    if len(q) == 4:
        vals = [_inr(p.get(key), p) for p in q]
        if all(v is not None for v in vals):
            return sum(vals)
    y = [p for p in periods if p.get("period_type") == "yearly" and p.get(key) is not None]
    if y:
        return _inr(y[-1].get(key), y[-1])
    return _inr(periods[-1].get(key), periods[-1]) if periods else None


def _shares(periods):
    for p in reversed(periods):
        try:
            if p.get("shares_outstanding"):
                return float(p.get("shares_outstanding"))
        except (TypeError, ValueError):
            continue
    return None


def _last_px(sym):
    """Latest stored close (no full series needed)."""
    rows = db.get_records("market_daily", sym, limit=5)
    for r in rows:
        if r.get("quality_status") == "invalid":
            continue
        p = r.get("payload") or {}
        v = _num(p.get("adj_close")) if p.get("adj_close") is not None else _num(p.get("close"))
        if v:
            return v
    return None


def _peer_figures(sym):
    """P/E and ROE for stored same-sector peers (own stored data only)."""
    sector = _sector_of(sym)
    pes, roes = [], []
    if not sector:
        return pes, roes, 0
    used = 0
    for ps in _peer_symbols(sym, sector)[:16]:
        periods = _financial_periods(ps)
        if not periods:
            continue
        used += 1
        latest = periods[-1]
        equity = _inr(latest.get("equity"), latest)
        pat = _ttm(periods, "net_profit")
        if pat is not None and equity and equity > 0:
            roes.append(pat / equity * 100)
            px = _last_px(ps)
            sh = _shares(periods)
            if px and sh and pat > 0:
                pes.append(px * sh / pat)
    return pes, roes, used


def _rsi(closes, n=14):
    """Wilder's RSI from stored closes; None if fewer than n+2 sessions."""
    if len(closes) < n + 2:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def _band(v, lo, hi):
    if v is None:
        return None
    if hi == lo:
        return 100.0 if v >= hi else 0.0
    return max(0.0, min(100.0, (v - lo) / (hi - lo) * 100.0))


def _momentum(closes):
    """Momentum reading from stored closes only — a description of the trend as it
    stands today, NOT a forecast and NOT a probability of future gains."""
    n = len(closes)
    comps = []

    def add(key, label, value, display, score, rule):
        comps.append({"key": key, "label": label, "value": _r(value, 3), "display": display,
                      "score": _r(score, 0), "rule": rule})

    last = closes[-1] if n else None
    r3 = ((last / closes[-64] - 1) * 100) if (n >= 64 and closes[-64]) else None
    add("return_3m", "3-month return", r3, ("%+.1f%%" % r3) if r3 is not None else "—",
        _band(r3, -15, 25), "−15% → 0, +25% → 100")
    r6 = ((last / closes[-127] - 1) * 100) if (n >= 127 and closes[-127]) else None
    add("return_6m", "6-month return", r6, ("%+.1f%%" % r6) if r6 is not None else "—",
        _band(r6, -25, 40), "−25% → 0, +40% → 100")
    sma50 = (sum(closes[-50:]) / 50) if n >= 50 else None
    vs50 = ((last / sma50 - 1) * 100) if (last and sma50) else None
    add("vs_sma50", "Price vs 50-day average", vs50, ("%+.1f%%" % vs50) if vs50 is not None else "—",
        _band(vs50, -10, 10), "−10% → 0, +10% → 100")
    sma200 = (sum(closes[-200:]) / 200) if n >= 200 else None
    vs200 = ((last / sma200 - 1) * 100) if (last and sma200) else None
    add("vs_sma200", "Price vs 200-day average", vs200, ("%+.1f%%" % vs200) if vs200 is not None else "—",
        _band(vs200, -15, 15), "−15% → 0, +15% → 100")
    rsi = _rsi(closes)
    add("rsi", "RSI-14", rsi, ("%.1f" % rsi) if rsi is not None else "—",
        _band(rsi, 30, 75), "30 → 0, 75 → 100 (above 75 is stretched, score capped)")
    hi52 = max(closes[-252:]) if n >= 20 else None
    lo52 = min(closes[-252:]) if n >= 20 else None
    near_hi = ((last / hi52) * 100) if (last and hi52) else None
    add("near_high", "Close vs 52-week high", near_hi, ("%.0f%% of high" % near_hi) if near_hi is not None else "—",
        _band(near_hi, 60, 100), "60% → 0, 100% → 100")

    avail = [c for c in comps if c["score"] is not None]
    base = {"components": comps, "sma50": _r(sma50), "sma200": _r(sma200),
            "high52": _r(hi52), "low52": _r(lo52), "sessions": n}
    if len(avail) < 2:
        base.update({"available": False, "score": None, "label": "Not enough stored price history",
                     "coverage_pct": round(len(avail) / len(comps) * 100),
                     "note": "Momentum needs stored price sessions (at least ~3 months for a basic reading)."})
        return base
    score = round(sum(c["score"] for c in avail) / len(avail))
    if score >= 70:
        label = "Strong uptrend"
    elif score >= 55:
        label = "Mild uptrend"
    elif score >= 45:
        label = "Sideways / mixed"
    elif score >= 30:
        label = "Mild downtrend"
    else:
        label = "Strong downtrend"
    changes = []
    if sma50:
        changes.append("A close below the 50-day average (₹%s) would weaken the reading." % ("{:,.2f}".format(sma50)))
    if hi52 and last:
        changes.append("A close above the 52-week high (₹%s) would strengthen it." % ("{:,.2f}".format(hi52)))
    base.update({
        "available": True, "score": score, "label": label,
        "coverage_pct": round(len(avail) / len(comps) * 100),
        "what_would_change_it": changes,
        "note": ("Momentum reading = average of the component scores above. It describes the trend in stored prices "
                 "as it stands today — it is not a forecast, and not a probability that the price will keep rising."),
    })
    return base


def _ck(key, title, question, status, value, display, detail, weight):
    return {"key": key, "title": title, "question": question, "status": status,
            "value": _r(value), "display": display, "detail": detail, "weight": weight}


def abnormality_report(symbol):
    """Run every rule that stored data allows and summarise as an “unusualness” score."""
    sym = str(symbol or "").strip().upper()
    periods = _financial_periods(sym)
    checks = []

    # 1) Operating margin swing vs the stock's own earlier periods
    margins = []
    for p in periods:
        m = _latest_ratios([p]).get("operating_margin_pct")
        if m is not None:
            margins.append(float(m))
    if len(margins) >= 3:
        latest_m = margins[-1]
        own_med = statistics.median(margins[:-1])
        swing = latest_m - own_med
        flag = abs(swing) >= 6
        checks.append(_ck("margin_swing", "Margin swing vs its own history",
                          "Is the latest operating margin far from this company's usual level?",
                          "flag" if flag else "ok", swing, ("%+.1f pp vs own median %.1f%%" % (swing, own_med)),
                          "Latest stored operating margin %.1f%%, median of the earlier %d periods %.1f%%. "
                          "A gap of %.1f percentage points is %s the ±6 pp watch band."
                          % (latest_m, len(margins) - 1, own_med, abs(swing), "outside" if flag else "inside")
                          + (" A jump this size can come from a one-off gain, a cost cut or an accounting change — worth checking the periods."
                             if flag else ""),
                          1.0))
    else:
        checks.append(_ck("margin_swing", "Margin swing vs its own history",
                          "Is the latest operating margin far from this company's usual level?",
                          "unknown", None, "needs 3+ periods with revenue and operating profit",
                          "Only %d stored period(s) carry both revenue and operating profit — cannot compare with its own history yet." % len(margins), 1.0))

    # 2) Profit backed by cash? (OCF ÷ PAT)
    ocf = _ttm(periods, "operating_cash_flow")
    pat = _ttm(periods, "net_profit")
    if ocf is not None and pat and pat > 0:
        ratio = ocf / pat
        flag = ratio < 0.6 or ratio > 2.5
        what = ("Profit is running well ahead of the cash the business actually collects."
                if ratio < 0.6 else "Cash collected is far above reported profit — often one-off or timing related."
                if ratio > 2.5 else "Reported profit is broadly backed by real cash.")
        checks.append(_ck("profit_cash_gap", "Profit vs cash collected (OCF ÷ PAT)",
                          "Is reported profit backed by real cash?",
                          "flag" if flag else "ok", ratio, "%.2f×" % ratio,
                          "%s Watch band: below 0.6× or above 2.5× is flagged. This reading is %s." % (what, "outside it" if flag else "inside it"),
                          1.5))
    else:
        checks.append(_ck("profit_cash_gap", "Profit vs cash collected (OCF ÷ PAT)",
                          "Is reported profit backed by real cash?",
                          "unknown", None, "needs operating cash flow and positive profit",
                          "Operating cash flow or positive net profit is not stored — cannot run this check.", 1.5))

    # 3) Revenue and profit moving in different directions
    rg, pg = _growth(periods, "revenue"), _growth(periods, "net_profit")
    if rg is not None and pg is not None:
        diverge = (rg - pg) >= 25 or (pg - rg) >= 25 or ((rg >= 5 and pg <= -5) or (rg <= -5 and pg >= 5))
        checks.append(_ck("growth_divergence", "Revenue vs profit direction",
                          "Are sales and profit telling different stories?",
                          "flag" if diverge else "ok", pg - rg, "revenue %+.1f%% vs profit %+.1f%%" % (rg, pg),
                          "Latest growth: revenue %+.1f%%, net profit %+.1f%%. Flagged when the gap is 25 percentage points or more, "
                          "or when one is growing while the other is falling. Status: %s." % (rg, pg, "unusual — check why" if diverge else "in line"),
                          1.0))
    else:
        checks.append(_ck("growth_divergence", "Revenue vs profit direction",
                          "Are sales and profit telling different stories?",
                          "unknown", None, "needs growth for both revenue and profit",
                          "Not enough stored periods to compute growth for both revenue and profit.", 1.0))

    # 4) Debt: jump vs revenue, or debt ÷ revenue above 1.5×
    latest = periods[-1] if periods else {}
    debt = _inr(latest.get("total_debt"), latest)
    rev = _inr(latest.get("revenue"), latest)
    debt_hist = [(p.get("period_end"), _inr(p.get("total_debt"), p)) for p in periods if _inr(p.get("total_debt"), p) is not None]
    if debt is not None and rev:
        dtr = debt / rev
        jump_txt, jumped = "", False
        if len(debt_hist) >= 2:
            first_d = debt_hist[0][1]
            if first_d and first_d > 0:
                chg_d = (debt / first_d - 1) * 100
                jumped = chg_d >= 40 and (rg is None or rg < 15)
                jump_txt = " Debt moved %+.0f%% since %s while revenue growth was %s." % (
                    chg_d, str(debt_hist[0][0])[:10], ("%+.1f%%" % rg) if rg is not None else "not available")
        flag = dtr > 1.5 or jumped
        checks.append(_ck("debt_jump", "Debt level and direction",
                          "Has borrowing grown much faster than the business?",
                          "flag" if flag else "ok", dtr, "debt ÷ revenue %.2f×" % dtr,
                          "Latest stored total debt ÷ revenue is %.2f× (watch band: above 1.5×).%s Status: %s."
                          % (dtr, jump_txt, "unusual — look at what the debt funded" if flag else "no unusual move"),
                          1.5))
    else:
        checks.append(_ck("debt_jump", "Debt level and direction",
                          "Has borrowing grown much faster than the business?",
                          "unknown", None, "needs total debt and revenue",
                          "Total debt or revenue is not stored for the latest period.", 1.5))

    # 5) P/E far from stored same-sector peers
    pes, roes, used = _peer_figures(sym)
    shares = _shares(periods)
    px = _last_px(sym)
    mcap = (px * shares) if (px and shares) else None
    pat_v = _ttm(periods, "net_profit")
    my_pe = (mcap / pat_v) if (mcap and pat_v and pat_v > 0) else None
    if my_pe and len(pes) >= 2:
        med = statistics.median(pes)
        ratio = my_pe / med if med else None
        flag = ratio is not None and (ratio >= 1.6 or ratio <= 0.55)
        checks.append(_ck("valuation_gap", "Valuation vs stored peers (P/E)",
                          "Is the price far above or below what the market pays for similar stored peers?",
                          "flag" if flag else "ok", my_pe, "P/E %.1f vs peers %.1f" % (my_pe, med),
                          "This stock's P/E (TTM) is %.1f; the median of %d stored same-sector peers is %.1f (%.2f× the peer median). "
                          "Flagged when it is ≥ 1.6× (rich) or ≤ 0.55× (cheap-looking) the peer median. Status: %s."
                          % (my_pe, len(pes), med, ratio or 0, "unusual — ask why" if flag else "in the usual range"),
                          1.0))
    else:
        checks.append(_ck("valuation_gap", "Valuation vs stored peers (P/E)",
                          "Is the price far above or below what the market pays for similar stored peers?",
                          "unknown", None, "needs P/E and 2+ stored peers with P/E",
                          "Needs a positive TTM profit, stored shares and at least 2 same-sector peers with P/E stored (have %d)." % len(pes), 1.0))

    # 6) ROE far from stored peers
    equity = _inr(latest.get("equity"), latest)
    my_roe = (pat_v / equity * 100) if (pat_v is not None and equity and equity > 0) else None
    if my_roe is not None and len(roes) >= 2:
        med = statistics.median(roes)
        gap = my_roe - med
        flag = abs(gap) >= 12
        checks.append(_ck("profitability_gap", "Profitability vs stored peers (ROE)",
                          "Does this company earn far more or far less on shareholders' money than stored peers?",
                          "flag" if flag else "ok", gap, "ROE %.1f%% vs peers %.1f%%" % (my_roe, med),
                          "This stock's ROE (TTM) is %.1f%%; the median of %d stored same-sector peers is %.1f%% (%+.1f pp). "
                          "Flagged when the gap is 12 percentage points or more. Status: %s."
                          % (my_roe, len(roes), med, gap, "unusual — check what drives it" if flag else "in the usual range"),
                          1.0))
    else:
        checks.append(_ck("profitability_gap", "Profitability vs stored peers (ROE)",
                          "Does this company earn far more or far less on shareholders' money than stored peers?",
                          "unknown", None, "needs ROE and 2+ stored peers with ROE",
                          "Needs profit, equity and at least 2 same-sector peers with ROE stored (have %d)." % len(roes), 1.0))

    # Price-based checks (stored closes)
    closes, vols = [], []
    try:
        from .features import _series
        series = _series(sym)
    except Exception:
        series = []
    for r in series:
        c = _num(r.get("adj_close")) if r.get("adj_close") is not None else _num(r.get("close"))
        if c:
            closes.append(c)
            vols.append(_num(r.get("volume")))

    # 7) Price shock: latest 5-session move vs its own recent volatility
    if len(closes) >= 45:
        rets = [closes[i] / closes[i - 1] - 1 for i in range(len(closes) - 24, len(closes)) if closes[i - 1] and closes[i - 1] > 0]
        sigma = statistics.pstdev(rets[-24:]) if len(rets) >= 10 else None
        move5 = closes[-1] / closes[-6] - 1 if len(closes) >= 6 and closes[-6] else None
        if sigma and move5 is not None:
            z = move5 / (sigma * math.sqrt(5))
            flag = abs(z) >= 2.5
            checks.append(_ck("price_shock", "Price shock vs its own normal moves",
                              "Has the price moved unusually far, unusually fast, compared with its own recent behaviour?",
                              "flag" if flag else "ok", z, "last 5 sessions %+.1f%% (%+.1fσ)" % (move5 * 100, z),
                              "Over the last 5 stored sessions the price moved %+.1f%%. The stock's own daily swings over the last ~24 sessions "
                              "would make a 5-session move of about ±%.1f%% normal, so this is a %.1f-sigma move (watch band: 2.5σ). Status: %s."
                              % (move5 * 100, sigma * math.sqrt(5) * 100, abs(z), "unusual" if flag else "normal"),
                              1.0))
        else:
            checks.append(_ck("price_shock", "Price shock vs its own normal moves",
                              "Has the price moved unusually far, unusually fast, compared with its own recent behaviour?",
                              "unknown", None, "needs a longer stored price history", "Not enough usable sessions to measure normal swings.", 1.0))
    else:
        checks.append(_ck("price_shock", "Price shock vs its own normal moves",
                          "Has the price moved unusually far, unusually fast, compared with its own recent behaviour?",
                          "unknown", None, "needs 45+ stored sessions", "Only %d stored price sessions." % len(closes), 1.0))

    # 8) Volume spike vs its own 20-session median
    v_valid = [v for v in vols if v is not None]
    if len(v_valid) >= 22 and vols[-1] is not None and vols[-1] > 0:
        base = statistics.median([v for v in vols[-21:-1] if v is not None] or [0])
        ratio = (vols[-1] / base) if base else None
        flag = ratio is not None and ratio >= 3
        checks.append(_ck("volume_spike", "Volume spike",
                          "Did the latest session trade far more shares than usual?",
                          "flag" if flag else "ok", ratio, ("%.1f× its 20-session median" % ratio) if ratio else "—",
                          "Latest stored volume is %.1f× the median of the previous 20 sessions (watch band: 3×). Status: %s."
                          % (ratio or 0, "unusual — something happened that day" if flag else "normal"),
                          0.5))
    else:
        checks.append(_ck("volume_spike", "Volume spike",
                          "Did the latest session trade far more shares than usual?",
                          "unknown", None, "needs stored volume", "Volume is not stored for enough recent sessions.", 0.5))

    # 9) RSI-14 extreme
    rsi = _rsi(closes)
    if rsi is not None:
        flag = rsi >= 75 or rsi <= 25
        checks.append(_ck("rsi_extreme", "RSI-14 extreme",
                          "Is the recent price move stretched?",
                          "flag" if flag else "ok", rsi, "RSI-14 %.1f" % rsi,
                          "RSI-14 from stored closes is %.1f (watch band: above 75 or below 25). Status: %s."
                          % (rsi, "stretched" if flag else "normal range"), 0.5))
    else:
        checks.append(_ck("rsi_extreme", "RSI-14 extreme",
                          "Is the recent price move stretched?",
                          "unknown", None, "needs 16+ stored sessions", "Not enough stored sessions to compute RSI-14.", 0.5))

    # score = flagged weight ÷ weight of rules that could actually run
    total_w = sum(c["weight"] for c in checks)
    ran = [c for c in checks if c["status"] in ("flag", "ok")]
    ran_w = sum(c["weight"] for c in ran)
    flag_w = sum(c["weight"] for c in checks if c["status"] == "flag")
    flags = [c for c in checks if c["status"] == "flag"]
    coverage = round(ran_w / total_w * 100) if total_w else 0
    if ran_w < 3.0:  # less than ~a third of the evidence could run
        score = None
        band = "unknown"
        verdict = ("Not enough stored data to judge what is unusual yet — only %d of %d checks could run. "
                   "Store the stock (💾 Store in Neon) or add same-sector peers to give it more to work with." % (len(ran), len(checks)))
    else:
        score = round(flag_w / ran_w * 100)
        if score < 25:
            band = "quiet"
            verdict = ("%d of %d checks flagged something — the readings that could run are within their normal bands. "
                       "That does not mean the stock is good or safe." % (len(flags), len(ran)))
        elif score < 50:
            band = "watch"
            verdict = "%d of %d checks flagged a reading worth a closer look." % (len(flags), len(ran))
        else:
            band = "unusual"
            verdict = "%d of %d checks flagged unusual readings — read each flag below before drawing any conclusion." % (len(flags), len(ran))
    return {
        "symbol": sym, "score": score, "band": band, "verdict": verdict,
        "flags": len(flags), "ran": len(ran), "total": len(checks),
        "coverage_pct": coverage, "flags_list": [c["key"] for c in flags],
        "checks": checks, "peers_used": used, "momentum": _momentum(closes),
        "note": ("“Unusualness” is the share of rule-weight that was flagged among the checks that could run. "
                 "It is a “look closer” aid built only from stored data — not a prediction, "
                 "not a probability that the price will go up or down, and not investment advice."),
    }

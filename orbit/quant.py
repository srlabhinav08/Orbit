"""Block 6 · Quant lab — built on two libraries from the awesome-quant list.

  * empyrical-reloaded   (awesome-quant → Risk Analysis)
        annual volatility, Sharpe, Sortino, max drawdown, historical VaR-95
  * backtesting          (awesome-quant → Trading & backtesting)
        rule backtests with next-bar execution and commissions

Everything is computed from the closes already stored in Neon. If a library is not
installed (or fails), a small built-in fallback does the same arithmetic with plain
Python and the response says so in "engine". Nothing is estimated, nothing is advice.
"""
import math

RISK_MIN_SESSIONS = 40
_BENCHMARKS = ("NIFTY", "NIFTY50", "NIFTY 50", "^NSEI", "NIFTYBEES")


def _num(v):
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _r(v, nd=2):
    x = _num(v)
    return round(x, nd) if x is not None else None


def _series(symbol):
    """[(date, close)] oldest first, from stored prices only."""
    try:
        from .features import _series as _fs
        rows = _fs(symbol)
    except Exception:
        rows = []
    out = []
    for r in rows:
        v = r.get("adj_close") if r.get("adj_close") is not None else r.get("close")
        v = _num(v)
        d = str(r.get("session_date") or "")
        if v and v > 0 and d:
            out.append((d, v))
    out.sort(key=lambda t: t[0])
    return out


def _drawdown_dates(closes, dates):
    """Peak date and trough date of the deepest peak-to-trough fall."""
    peak, peak_d, worst, worst_peak_d, worst_trough_d = closes[0], dates[0], 0.0, dates[0], dates[0]
    for c, d in zip(closes, dates):
        if c > peak:
            peak, peak_d = c, d
        dd = c / peak - 1.0 if peak else 0.0
        if dd < worst:
            worst, worst_peak_d, worst_trough_d = dd, peak_d, d
    return worst_peak_d if worst < 0 else None, worst_trough_d if worst < 0 else None


def _empyrical():
    try:
        import empyrical as ep  # empyrical-reloaded
        return ep
    except Exception:
        return None


def risk_stats(symbol):
    """Risk card for one stored stock. Uses empyrical-reloaded when available."""
    sym = str(symbol or "").strip().upper()
    s = _series(sym)
    out = {"symbol": sym, "available": False, "engine": None, "metrics": {}, "note": None,
           "sessions": len(s), "algo": _ALGO_RISK}
    if len(s) < RISK_MIN_SESSIONS:
        out["note"] = ("Risk stats need at least %d stored sessions (have %d). Store the stock first — "
                       "nothing is estimated." % (RISK_MIN_SESSIONS, len(s)))
        return out
    dates = [d for d, _ in s]
    closes = [c for _, c in s]
    rets = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes)) if closes[i - 1] > 0]
    n = len(rets)
    if n < RISK_MIN_SESSIONS - 1:
        out["note"] = "Not enough usable returns yet."
        return out

    ep = _empyrical()
    engine = "empyrical-reloaded" if ep else "built-in fallback"
    try:
        if ep:
            import numpy as np
            r = np.asarray(rets, dtype=float)
            ann_vol = float(ep.annual_volatility(r, period=252)) * 100.0
            sharpe = float(ep.sharpe_ratio(r, risk_free=0.0, period=252))
            sortino = float(ep.sortino_ratio(r, required_return=0.0, period=252))
            mdd = float(ep.max_drawdown(r)) * 100.0
            var95 = float(ep.value_at_risk(np.asarray(closes, dtype=float), cutoff=0.05))  # not used below
        else:
            raise RuntimeError("use fallback")
    except Exception:
        engine = "built-in fallback"
        ep = None
        mean = sum(rets) / n
        sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / max(1, n - 1))
        ann_vol = sd * math.sqrt(252) * 100.0
        sharpe = (mean / sd * math.sqrt(252)) if sd else None
        downs = [x for x in rets if x < 0]
        dsd = math.sqrt(sum(x * x for x in downs) / max(1, n - 1)) if downs else 0.0
        sortino = (mean / dsd * math.sqrt(252)) if dsd else None
        mdd = None

    # Simple, library-independent figures (also fill anything the library left out)
    mean = sum(rets) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / max(1, n - 1)) if n > 1 else None
    if mdd is None:
        peak = closes[0]
        worst = 0.0
        for c in closes:
            peak = max(peak, c)
            worst = min(worst, c / peak - 1.0)
        mdd = worst * 100.0
    sorted_rets = sorted(rets)
    k = max(0, int(math.floor(0.05 * (n - 1))))
    var95_pct = sorted_rets[k] * 100.0  # 5th percentile daily return (negative = loss)
    peak_date, trough_date = _drawdown_dates(closes, dates)
    years = len(closes) / 252.0
    cagr = ((closes[-1] / closes[0]) ** (1.0 / years) - 1.0) * 100.0 if (years > 0 and closes[0] > 0) else None
    total = (closes[-1] / closes[0] - 1.0) * 100.0 if closes[0] > 0 else None
    pos_share = sum(1 for x in rets if x > 0) / n * 100.0

    # Beta against NIFTY — only if a benchmark series is actually stored
    beta, beta_note = None, None
    bench = None
    try:
        from . import db as _db
        for cand in _BENCHMARKS:
            if _db.get_records("market_daily", cand, limit=1):
                bs = _series(cand)
                if len(bs) >= RISK_MIN_SESSIONS:
                    bench = (cand, dict(bs))
                    break
    except Exception:
        bench = None
    if bench:
        bname, bmap = bench
        pairs = []
        for i in range(1, len(closes)):
            d = dates[i]
            if d in bmap and dates[i - 1] in bmap and closes[i - 1] > 0 and bmap[dates[i - 1]] > 0:
                pairs.append((closes[i] / closes[i - 1] - 1.0, None))
        # aligned benchmark returns by date
        aligned = []
        prev_b = None
        b_dates = sorted(bmap)
        bret = {}
        for i in range(1, len(b_dates)):
            if bmap[b_dates[i - 1]] > 0:
                bret[b_dates[i]] = bmap[b_dates[i]] / bmap[b_dates[i - 1]] - 1.0
        xs, ys = [], []
        for i in range(1, len(closes)):
            d = dates[i]
            if d in bret and closes[i - 1] > 0:
                xs.append(bret[d])
                ys.append(closes[i] / closes[i - 1] - 1.0)
        if len(xs) >= 20:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            varx = sum((x - mx) ** 2 for x in xs)
            if varx > 0:
                beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / varx
        if beta is None:
            beta_note = "Benchmark %s is stored but too few dates line up with %s." % (bname, sym)
    else:
        beta_note = "Beta needs NIFTY (or another index you store as a symbol) in Neon — it is not stored yet, so it is left blank."

    out.update({
        "available": True, "engine": engine,
        "period": {"from": dates[0], "to": dates[-1], "sessions": len(closes)},
        "metrics": {
            "total_return_pct": _r(total), "cagr_pct": _r(cagr),
            "annual_volatility_pct": _r(ann_vol), "sharpe": _r(sharpe), "sortino": _r(sortino),
            "max_drawdown_pct": _r(mdd), "drawdown_peak_date": peak_date, "drawdown_trough_date": trough_date,
            "var95_daily_pct": _r(var95_pct),
            "best_day_pct": _r(max(rets) * 100.0), "worst_day_pct": _r(min(rets) * 100.0),
            "positive_days_pct": _r(pos_share), "beta": _r(beta), "beta_benchmark": bench[0] if bench else None,
        },
        "beta_note": beta_note,
        "note": ("Computed from %d stored closes (%s → %s). Sharpe and Sortino assume a 0%% risk-free rate and 252 sessions a year. "
                 "VaR-95 = the 5th-percentile daily move in stored history (not a guarantee of the worst case). "
                 "These are historical statistics, not a forecast or a recommendation." % (len(closes), dates[0], dates[-1])),
    })
    return out


# ---------------------------------------------------------------------------
# Strategy backtest (backtesting.py when available, else a built-in vector engine)
# ---------------------------------------------------------------------------

RULES = {
    "sma_cross": "Hold while the fast moving average is above the slow one (default 20 vs 50), else stay in cash",
    "sma": "Hold while the close is above its moving average, else stay in cash",
    "buyhold": "Buy on the first stored session and hold to the end",
}


def _frame(symbol):
    """OHLCV frame from stored prices (falls back to close for missing OHL) + closes list."""
    try:
        from .features import _series as _fs
        rows = _fs(symbol)
    except Exception:
        rows = []
    data = []
    for r in rows:
        d = str(r.get("session_date") or "")
        c = _num(r.get("adj_close")) if r.get("adj_close") is not None else _num(r.get("close"))
        if not d or not c or c <= 0:
            continue
        o = _num(r.get("open")) or c
        h = _num(r.get("high")) or max(o, c)
        lo_ = _num(r.get("low")) or min(o, c)
        v = _num(r.get("volume")) or 1.0
        data.append((d, o, max(h, o, c), min(lo_, o, c), c, v))
    data.sort(key=lambda t: t[0])
    seen, clean = set(), []
    for row in data:
        if row[0] in seen:
            continue
        seen.add(row[0])
        clean.append(row)
    return clean


def _sma(vals, n):
    out, s = [None] * len(vals), 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def _builtin_backtest(closes, dates, rule, fast, slow, cost):
    """Plain-Python fallback: signal from closes up to day t-1, applied to day t's return."""
    n = len(closes)
    pos = [0] * n
    if rule == "sma_cross":
        sma_f, sma_s = _sma(closes, fast), _sma(closes, slow)
        for i in range(1, n):
            if sma_f[i - 1] is not None and sma_s[i - 1] is not None:
                pos[i] = 1 if sma_f[i - 1] > sma_s[i - 1] else 0
    elif rule == "sma":
        sma_f = _sma(closes, fast)
        for i in range(1, n):
            if sma_f[i - 1] is not None:
                pos[i] = 1 if closes[i - 1] > sma_f[i - 1] else 0
    else:
        pos = [1] * n
    eq = [1.0]
    trades, wins, entry_eq = 0, 0, None
    for i in range(1, n):
        r = closes[i] / closes[i - 1] - 1.0
        c = cost if pos[i] != pos[i - 1] else 0.0
        step = pos[i] * r - c
        eq.append(eq[-1] * (1.0 + step))
        if pos[i] == 1 and pos[i - 1] == 0:
            trades += 1
            entry_eq = eq[-2]
        if pos[i] == 0 and pos[i - 1] == 1 and entry_eq:
            if eq[-1] > entry_eq:
                wins += 1
    if pos and pos[-1] == 1 and entry_eq and eq[-1] > entry_eq:
        wins += 1
    peak, mdd = 1.0, 0.0
    for x in eq:
        peak = max(peak, x)
        mdd = min(mdd, x / peak - 1.0)
    rets = [eq[i] / eq[i - 1] - 1.0 for i in range(1, len(eq)) if eq[i - 1] > 0]
    mean = sum(rets) / len(rets) if rets else 0.0
    sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / max(1, len(rets) - 1)) if len(rets) > 1 else 0.0
    years = n / 252.0
    cagr = (eq[-1] ** (1.0 / years) - 1.0) * 100.0 if years > 0 and eq[-1] > 0 else None
    curve = [(dates[i], round(eq[i] * 100000.0, 2)) for i in range(0, n, max(1, n // 80))]
    return {
        "final_equity": eq[-1] * 100000.0, "equity_curve": curve,
        "return_pct": (eq[-1] - 1.0) * 100.0, "cagr_pct": cagr,
        "sharpe": (mean / sd * math.sqrt(252)) if sd else None,
        "max_drawdown_pct": mdd * 100.0,
        "trades": trades, "win_rate_pct": (wins / trades * 100.0) if trades else None,
    }


def backtest(symbol, rule="sma_cross", fast=20, slow=50, cost_bps=10.0):
    """Backtest one transparent rule on stored history; always next to buy & hold."""
    sym = str(symbol or "").strip().upper()
    rule = (rule or "sma_cross").strip().lower()
    if rule not in RULES:
        rule = "sma_cross"
    try:
        fast = int(min(120, max(2, int(fast))))
    except (TypeError, ValueError):
        fast = 20
    try:
        slow = int(min(250, max(fast + 1, int(slow))))
    except (TypeError, ValueError):
        slow = max(50, fast + 1)
    try:
        cost_bps = float(min(100.0, max(0.0, float(cost_bps))))
    except (TypeError, ValueError):
        cost_bps = 10.0
    cost = cost_bps / 10000.0

    rows = _frame(sym)
    out = {"symbol": sym, "available": False, "rule": rule, "rule_text": RULES[rule],
           "params": {"fast": fast, "slow": slow, "cost_bps": cost_bps},
           "engine": None, "metrics": None, "equity_curve": [], "note": None, "sessions": len(rows),
           "algo": _ALGO_BACKTEST}
    need = (slow if rule == "sma_cross" else fast if rule == "sma" else 2) + 10
    if len(rows) < need:
        out["note"] = ("This rule needs at least %d stored sessions (have %d). Store more price history first — "
                       "nothing is estimated." % (need, len(rows)))
        return out
    closes = [r[4] for r in rows]
    dates = [r[0] for r in rows]
    buy_hold = (closes[-1] / closes[0] - 1.0) * 100.0

    # --- preferred engine: backtesting (awesome-quant → Trading & backtesting) ---
    try:
        import pandas as pd
        from backtesting import Backtest, Strategy

        df = pd.DataFrame([(r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows],
                          columns=["Date", "Open", "High", "Low", "Close", "Volume"])
        df["Date"] = pd.to_datetime(df["Date"])
        df = df.set_index("Date")

        if rule == "sma_cross":
            class Rule(Strategy):
                def init(self):
                    c = pd.Series(self.data.Close)
                    self.sf = self.I(lambda: c.rolling(fast).mean(), name="SMA%d" % fast)
                    self.ss = self.I(lambda: c.rolling(slow).mean(), name="SMA%d" % slow)

                def next(self):
                    a, b = self.sf[-1], self.ss[-1]
                    if a != a or b != b:
                        return
                    if a > b and not self.position:
                        self.buy()
                    elif a <= b and self.position:
                        self.position.close()
        elif rule == "sma":
            class Rule(Strategy):
                def init(self):
                    c = pd.Series(self.data.Close)
                    self.sf = self.I(lambda: c.rolling(fast).mean(), name="SMA%d" % fast)

                def next(self):
                    a = self.sf[-1]
                    if a != a:
                        return
                    if self.data.Close[-1] > a and not self.position:
                        self.buy()
                    elif self.data.Close[-1] <= a and self.position:
                        self.position.close()
        else:
            class Rule(Strategy):
                def init(self):
                    pass

                def next(self):
                    if not self.position:
                        self.buy()

        bt = Backtest(df, Rule, cash=100000.0, commission=cost, exclusive_orders=True, finalize_trades=True)
        stats = bt.run()

        def g(key):
            try:
                return _num(stats[key])
            except Exception:
                return None

        eq_df = None
        try:
            eq_df = stats["_equity_curve"]
        except Exception:
            eq_df = None
        curve = []
        if eq_df is not None and len(eq_df):
            col = "Equity" if "Equity" in eq_df.columns else eq_df.columns[-1]
            step = max(1, len(eq_df) // 80)
            for i in range(0, len(eq_df), step):
                d = eq_df.index[i]
                curve.append((str(pd.Timestamp(d).date()), round(float(eq_df[col].iloc[i]), 2)))
            last_d = eq_df.index[-1]
            curve.append((str(pd.Timestamp(last_d).date()), round(float(eq_df[col].iloc[-1]), 2)))
        out.update({
            "available": True, "engine": "backtesting", "equity_curve": curve,
            "metrics": {
                "final_equity": g("Equity Final [$]"), "return_pct": g("Return [%]"),
                "buy_hold_pct": g("Buy & Hold Return [%]") if g("Buy & Hold Return [%]") is not None else _r(buy_hold),
                "cagr_pct": g("CAGR [%]"), "sharpe": g("Sharpe Ratio"),
                "max_drawdown_pct": g("Max. Drawdown [%]"), "trades": g("# Trades"),
                "win_rate_pct": g("Win Rate [%]"), "exposure_pct": g("Exposure Time [%]"),
            },
            "period": {"from": dates[0], "to": dates[-1], "sessions": len(rows)},
            "note": ("Signals use only prices up to the previous session; the backtesting library fills orders on the next "
                     "session and charges %.0f bps per trade. Buy & hold is over the same stored period. "
                     "A rule that worked on past stored history does not have to work again — this is research, not a recommendation."
                     % cost_bps),
        })
        return out
    except Exception as exc:
        fallback_reason = "%s: %s" % (type(exc).__name__, str(exc)[:160])

    # --- built-in fallback (same arithmetic, no library) ---
    try:
        res = _builtin_backtest(closes, dates, rule, fast, slow, cost)
        years = len(closes) / 252.0
        bh_cagr = ((closes[-1] / closes[0]) ** (1.0 / years) - 1.0) * 100.0 if years > 0 and closes[0] > 0 else None
        out.update({
            "available": True, "engine": "built-in fallback", "equity_curve": res["equity_curve"],
            "metrics": {
                "final_equity": _r(res["final_equity"]), "return_pct": _r(res["return_pct"]),
                "buy_hold_pct": _r(buy_hold), "cagr_pct": _r(res["cagr_pct"]), "sharpe": _r(res["sharpe"]),
                "max_drawdown_pct": _r(res["max_drawdown_pct"]), "trades": res["trades"],
                "win_rate_pct": _r(res["win_rate_pct"]), "exposure_pct": None,
                "buy_hold_cagr_pct": _r(bh_cagr),
            },
            "period": {"from": dates[0], "to": dates[-1], "sessions": len(rows)},
            "note": ("Built-in fallback engine (%s). Signal from day t-1 applied to day t's return, %.0f bps cost per "
                     "switch. Buy & hold over the same stored period. Research only, not a recommendation."
                     % (fallback_reason, cost_bps)),
        })
    except Exception as exc2:
        out["note"] = "Backtest could not run: %s" % str(exc2)[:200]
    return out


# ---------------------------------------------------------------------------
# Kalman filter — a running "fair line" that follows the price but ignores noise
# ---------------------------------------------------------------------------
# State = [level, slope]. Each session:
#   predict:  level' = level + slope ;  slope' = slope        (price keeps drifting)
#             uncertainty grows by the process noise Q
#   update:   the close is compared with level'; the gap ("innovation", in units of
#             its own expected size = z-score) decides how far the line moves:
#             level = level' + K * (close - level'),  K = P / (P + R)
# Q and R are sized from the stock's OWN daily swing (sigma of daily returns):
#   R = (obs_noise * sigma * p0)^2      — how noisy a single close is
#   Q = (trend_noise * sigma * p0)^2    — how much the drift may change per session
# so the defaults need no hand-tuning per stock.

KALMAN_MIN_SESSIONS = 30
KALMAN_DEFAULTS = {"obs_noise": 0.35, "trend_noise": 0.06}


def kalman_filter(symbol, obs_noise=None, trend_noise=None):
    """2-state (level + drift) Kalman filter on stored closes. Pure Python."""
    sym = str(symbol or "").strip().upper()
    try:
        obs_noise = float(KALMAN_DEFAULTS["obs_noise"] if obs_noise in (None, "") else obs_noise)
    except (TypeError, ValueError):
        obs_noise = KALMAN_DEFAULTS["obs_noise"]
    try:
        trend_noise = float(KALMAN_DEFAULTS["trend_noise"] if trend_noise in (None, "") else trend_noise)
    except (TypeError, ValueError):
        trend_noise = KALMAN_DEFAULTS["trend_noise"]
    obs_noise = min(3.0, max(0.05, obs_noise))
    trend_noise = min(1.0, max(0.005, trend_noise))

    s = _series(sym)
    out = {"symbol": sym, "available": False, "engine": "built-in (pure Python)",
           "params": {"obs_noise": obs_noise, "trend_noise": trend_noise},
           "latest": None, "series": [], "sessions": len(s), "note": None,
           "algo": _ALGO_KALMAN}
    if len(s) < KALMAN_MIN_SESSIONS:
        out["note"] = ("The Kalman filter needs at least %d stored sessions (have %d). Store more price history "
                       "first — nothing is estimated." % (KALMAN_MIN_SESSIONS, len(s)))
        return out
    dates = [d for d, _ in s]
    closes = [c for _, c in s]
    rets = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) < 5:
        out["note"] = "Not enough usable returns yet."
        return out
    mean_r = sum(rets) / len(rets)
    sigma = math.sqrt(sum((x - mean_r) ** 2 for x in rets) / max(1, len(rets) - 1))
    sigma = max(sigma, 0.002)

    p0 = closes[0]
    R = (obs_noise * sigma * p0) ** 2
    Q = (trend_noise * sigma * p0) ** 2

    level, slope = closes[0], 0.0
    p00, p01, p11 = R, 0.0, Q          # state covariance: var(level), cov(level,slope), var(slope)
    curve = []
    zs = []
    above = 0
    for i, (d, c) in enumerate(s):
        if i > 0:
            # predict
            level = level + slope
            p00, p01, p11 = p00 + 2.0 * p01 + p11 + Q, p01 + p11, p11 + Q
        # update (K = P·Hᵀ / (H·P·Hᵀ + R) with H = [1, 0])
        S = p00 + R
        gap = c - level
        z = gap / math.sqrt(S) if S > 0 else 0.0
        K0, K1 = p00 / S, p01 / S
        level = level + K0 * gap
        slope = slope + K1 * gap
        p00, p01, p11 = (1.0 - K0) * p00, (1.0 - K0) * p01, p11 - K1 * p01
        if i > 0:
            zs.append(z)
        if c > level:
            above += 1
        curve.append((d, c, level, slope, z, math.sqrt(max(0.0, p00 + R))))

    last_d, last_c, last_l, last_s, last_z, last_sd = curve[-1]
    vs_line = (last_c / last_l - 1.0) * 100.0 if last_l else None
    trend_pct = (last_s / last_l) * 100.0 if last_l else None   # per session
    step = max(1, len(curve) // 90)
    points = [[c_[0], round(c_[1], 2), round(c_[2], 2), round(c_[2] - 1.96 * c_[5], 2),
               round(c_[2] + 1.96 * c_[5], 2)] for c_ in curve[::step]]
    if points[-1][0] != curve[-1][0]:
        points.append([last_d, round(last_c, 2), round(last_l, 2),
                       round(last_l - 1.96 * last_sd, 2), round(last_l + 1.96 * last_sd, 2)])

    if abs(last_z) >= 2.5:
        signal = "Far above the Kalman line" if last_z > 0 else "Far below the Kalman line"
    elif abs(last_z) >= 1.5:
        signal = "Above the Kalman line" if last_z > 0 else "Below the Kalman line"
    else:
        signal = "Sitting on the Kalman line"
    if trend_pct is not None and trend_pct > 0.03:
        drift = "Kalman drift is rising"
    elif trend_pct is not None and trend_pct < -0.03:
        drift = "Kalman drift is falling"
    else:
        drift = "Kalman drift is flat"

    out.update({
        "available": True,
        "period": {"from": dates[0], "to": dates[-1], "sessions": len(closes)},
        "sigma_daily_pct": round(sigma * 100.0, 2),
        "latest": {
            "date": last_d, "close": round(last_c, 2), "kalman_level": round(last_l, 2),
            "band_low": round(last_l - 1.96 * last_sd, 2), "band_high": round(last_l + 1.96 * last_sd, 2),
            "price_vs_kalman_pct": _r(vs_line), "innovation_z": _r(last_z),
            "drift_per_session_pct": _r(trend_pct, 3),
            "drift_per_20_sessions_pct": _r(trend_pct * 20.0 if trend_pct is not None else None),
            "signal": signal, "drift": drift,
        },
        "series": points,
        "history": {
            "sessions_above_line_pct": _r(above / max(1, len(curve) - 1) * 100.0),
            "biggest_positive_z": _r(max(zs) if zs else None), "biggest_negative_z": _r(min(zs) if zs else None),
            "share_of_sessions_beyond_2sigma_pct": _r(
                sum(1 for z in zs if abs(z) > 2.0) / max(1, len(zs)) * 100.0),
        },
        "note": ("A Kalman filter is a running estimate of a stock's 'fair line' and drift that updates a little "
                 "with each close, trusting noisy moves less and persistent moves more. The band is roughly the "
                 "line ± 2× its own uncertainty, so a close outside the band is statistically surprising given "
                 "recent history — it is NOT a buy/sell signal and says nothing about the future."),
    })
    return out


# ---------------------------------------------------------------------------
# Position size calculator — arithmetic on the user's own inputs, nothing stored
# ---------------------------------------------------------------------------

def position_size(portfolio_value, risk_pct, entry, stop):
    """How many shares keep a losing trade to risk_pct of the portfolio."""
    out = {"available": False, "inputs": {}, "result": None, "note": None, "algo": _ALGO_SIZE}
    pv, rp, en, st = _num(portfolio_value), _num(risk_pct), _num(entry), _num(stop)
    out["inputs"] = {"portfolio_value": pv, "risk_pct": rp, "entry": en, "stop": st}
    if None in (pv, rp, en, st) or pv <= 0 or en <= 0 or st <= 0 or rp <= 0:
        out["note"] = "Enter a portfolio value, risk %, entry price and stop price (all above zero)."
        return out
    if abs(en - st) < 1e-9:
        out["note"] = "Entry and stop are the same — there is no per-share risk to size against."
        return out
    if rp > 100:
        out["note"] = "Risk % must be between 0 and 100."
        return out
    risk_amount = pv * rp / 100.0
    per_share = abs(en - st)
    qty = int(math.floor(risk_amount / per_share))
    pos_value = qty * en
    out.update({
        "available": True,
        "result": {
            "risk_amount": _r(risk_amount), "risk_per_share": _r(per_share),
            "quantity": qty, "position_value": _r(pos_value),
            "position_weight_pct": _r(pos_value / pv * 100.0),
            "loss_if_stop_hits": _r(qty * per_share),
            "direction": "long" if en > st else "short",
        },
        "note": ("Pure arithmetic: risk amount = portfolio × risk% ÷ 100; shares = floor(risk amount ÷ |entry − stop|). "
                 "It does not say whether the trade is a good idea, ignores gaps (a price can jump past a stop), "
                 "brokerage and slippage."),
    })
    return out


# ---------------------------------------------------------------------------
# Engineering explanations shown under every Quant lab card
# ---------------------------------------------------------------------------

_ALGO_RISK = {
    "name": "Risk statistics",
    "plain": "These numbers summarise how bumpy this stock's daily moves have been and how deep its worst fall was. "
             "They describe the past, not the future.",
    "steps": [
        "Turn stored closes into one return per session: today's close ÷ yesterday's close − 1.",
        "Volatility = the spread (standard deviation) of those daily returns, scaled to a year by × √252.",
        "Sharpe = average daily return ÷ that spread × √252: how much return you got for the bumpiness (0% risk-free rate assumed).",
        "Sortino is the same idea but only counts down-days as risk.",
        "Max drawdown = the deepest peak-to-trough fall in the stored closes, with its dates.",
        "VaR-95 = the 5th-percentile daily return: 1 in 20 sessions was worse than this in the stored past.",
        "Beta = how much the stock moved per 1% move in NIFTY (only when NIFTY prices are stored in Neon).",
    ],
    "math": "σ_ann = std(r) × √252 · Sharpe = mean(r)/std(r) × √252 · β = cov(r_stock, r_index) / var(r_index)",
    "library": "empyrical-reloaded (awesome-quant → Risk Analysis) when installed; built-in fallback otherwise",
    "limits": "Needs ≥ 40 stored sessions. History can understate future risk; a fat-tailed crash looks better in "
              "past VaR than it really was.",
}

_ALGO_BACKTEST = {
    "name": "Rule backtest",
    "plain": "We test one simple, fixed rule on this stock's stored prices — buy when the rule says 'in', sell when "
             "it says 'out' — and compare the result with simply buying and holding.",
    "steps": [
        "Compute the moving average(s) from closes only.",
        "Signal on day t uses prices up to day t−1's close, so the order is filled on the NEXT session: no peeking at the future.",
        "Each buy or sell pays the cost you set (basis points; 10 bps = 0.10%).",
        "Equity starts at ₹1,00,000; metrics (CAGR, Sharpe, max drawdown, trades, win rate, exposure) come from that curve.",
        "Buy & hold over the same stored period is shown next to it as the yardstick.",
    ],
    "math": "equity_t = equity_(t−1) × (1 + position_t × r_t − cost × |position_t − position_(t−1)|)",
    "library": "backtesting (awesome-quant → Trading & backtesting) when installed; built-in fallback otherwise",
    "limits": "One stock, one rule, one past period. Many rules look good by luck; costs, taxes and slippage are "
              "simplified. Past performance does not repeat.",
}

_ALGO_KALMAN = {
    "name": "Kalman filter",
    "plain": "The Kalman filter draws a smooth 'fair line' through the noisy price and also estimates the drift "
             "(slope) of that line. Each day it predicts where the line should be, sees the real close, and moves "
             "the line only part-way toward the surprise — how far depends on how noisy the stock normally is.",
    "steps": [
        "State: level (the fair line) and slope (drift per session). Start at the first close, slope 0.",
        "Predict: level = level + slope; uncertainty grows.",
        "Measure: gap = close − predicted level; z = gap ÷ expected size of gap. |z| > 2 is a big surprise.",
        "Correct: level += K × gap and slope += K' × gap, where K = uncertainty ÷ (uncertainty + observation noise).",
        "Noise settings are scaled to the stock's own daily swing, so the same defaults work for every stock.",
    ],
    "math": "predict: x = F·x ; P = F·P·Fᵀ + Q · update: K = P·Hᵀ / (H·P·Hᵀ + R) ; x += K·(close − H·x) ; P = (I − K·H)·P",
    "library": "built-in pure Python (no library needed — numpy is not required)",
    "limits": "The filter is a smoother, not a prophet: it lags turning points and assumes a simple linear trend. "
              "Its default noise settings are reasonable but not fitted to the stock. Not a signal by itself.",
}

_ALGO_SIZE = {
    "name": "Position size",
    "plain": "Tells you how many shares keep a losing trade to a fixed % of your practice portfolio, given where "
             "you would exit.",
    "steps": [
        "Risk amount = portfolio × risk % ÷ 100.",
        "Risk per share = |entry − stop|.",
        "Shares = floor(risk amount ÷ risk per share).",
    ],
    "math": "qty = ⌊(portfolio × risk% / 100) ÷ |entry − stop|⌋",
    "library": "built-in arithmetic",
    "limits": "The stop may be skipped by a gap-down, so real losses can exceed the planned amount. Not advice.",
}


def _with_algo(res, algo):
    res["algo"] = algo
    return res

"""ORBIT Momentum Model — a small model TRAINED on the price history stored in Neon.

What it is
  * One training example per past session of every stock stored in Neon (market_daily).
  * Inputs — all computed from prices up to that day only:
      5-session return, 20-session return, 60-session return,
      price vs its 20-session average, price vs its 50-session average,
      RSI-14, 20-session volatility, 5-vs-20-session volume change.
  * Label — did the close end higher 20 sessions later?
  * Model — L2-regularised logistic regression (deterministic; numpy only).
  * Self-check — train on the OLDER ~70% of dates, test on the NEWER ~30% that the
    model never saw; report the test hit-rate next to the base rate. No shuffling,
    no look-ahead.

What it is NOT
  * Not investment advice, not a promise, not a certainty. The “probability” comes
    only from the user's own stored history, which may be short or unusual.
  * Too little stored history → available=False with an honest message.
"""
import math

HORIZON = 20           # sessions ahead (~1 month of trading)
MIN_SESSIONS = 75      # minimum stored sessions for a stock to contribute examples
MIN_EXAMPLES = 500     # minimum total training examples across stored stocks
MIN_TEST = 80          # minimum unseen examples to judge the model
MAX_SYMBOLS = 80       # safety cap on how many stored stocks train the model

FEATURES = ["ret_5", "ret_20", "ret_60", "vs_ma20", "vs_ma50", "rsi_14", "volatility_20", "volume_change"]
FEATURE_LABELS = {
    "ret_5": "5-session return",
    "ret_20": "20-session return (~1 month)",
    "ret_60": "60-session return (~3 months)",
    "vs_ma20": "Price vs 20-session average",
    "vs_ma50": "Price vs 50-session average",
    "rsi_14": "RSI-14 (centred: 50 = neutral)",
    "volatility_20": "20-session volatility",
    "volume_change": "Volume: last 5 sessions vs 20-session average",
}


def _load_series(symbol):
    """Stored closes (adjusted if available) and volumes, oldest first."""
    try:
        from .features import _series
        rows = _series(symbol)
    except Exception:
        rows = []
    closes, vols = [], []
    for r in rows:
        v = r.get("adj_close") if r.get("adj_close") is not None else r.get("close")
        try:
            c = float(v) if v is not None else None
        except (TypeError, ValueError):
            c = None
        if c is None or not (c > 0):
            continue
        closes.append(c)
        try:
            q = float(r.get("volume")) if r.get("volume") is not None else None
        except (TypeError, ValueError):
            q = None
        vols.append(q if (q is not None and q > 0) else None)
    return closes, vols


def _arrays(closes, vols):
    """Rolling features per session, each length n. None where not enough history."""
    n = len(closes)
    ret5 = [None] * n
    ret20 = [None] * n
    ret60 = [None] * n
    ma20 = [None] * n
    ma50 = [None] * n
    rsi = [None] * n
    vol20 = [None] * n
    vchg = [None] * n
    s20 = 0.0
    for i in range(n):
        s20 += closes[i]
        if i >= 20:
            s20 -= closes[i - 20]
        if i >= 19:
            ma20[i] = s20 / 20
        if i >= 5 and closes[i - 5] > 0:
            ret5[i] = closes[i] / closes[i - 5] - 1
        if i >= 20 and closes[i - 20] > 0:
            ret20[i] = closes[i] / closes[i - 20] - 1
        if i >= 60 and closes[i - 60] > 0:
            ret60[i] = closes[i] / closes[i - 60] - 1
        if i >= 49:
            ma50[i] = sum(closes[i - 49:i + 1]) / 50
        if i >= 20:
            rs = [closes[j] / closes[j - 1] - 1 for j in range(i - 19, i + 1) if closes[j - 1] > 0]
            if len(rs) >= 10:
                m = sum(rs) / len(rs)
                vol20[i] = math.sqrt(sum((x - m) ** 2 for x in rs) / len(rs))
    # Wilder RSI-14
    if n > 15:
        g = l = 0.0
        for i in range(1, 15):
            d = closes[i] - closes[i - 1]
            g += max(d, 0.0)
            l += max(-d, 0.0)
        ag, al = g / 14, l / 14
        rsi[14] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
        for i in range(15, n):
            d = closes[i] - closes[i - 1]
            ag = (ag * 13 + max(d, 0.0)) / 14
            al = (al * 13 + max(-d, 0.0)) / 14
            rsi[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    # volume change: last 5 vs previous 20 sessions
    for i in range(24, n):
        v5 = [v for v in vols[i - 4:i + 1] if v is not None]
        v20 = [v for v in vols[i - 24:i - 4] if v is not None]
        if len(v5) >= 3 and len(v20) >= 10:
            base = sum(v20) / len(v20)
            if base > 0:
                vchg[i] = (sum(v5) / len(v5)) / base - 1
    return {"ret_5": ret5, "ret_20": ret20, "ret_60": ret60, "vs_ma20": ma20, "vs_ma50": ma50,
            "rsi_14": rsi, "volatility_20": vol20, "volume_change": vchg}


def _row(arrs, closes, i):
    """Feature vector at session i (None if a core feature is missing)."""
    f = []
    for k in FEATURES:
        v = arrs[k][i]
        if k in ("ret_5", "ret_20", "ret_60") and v is not None:
            v = v * 100.0
        elif k in ("vs_ma20", "vs_ma50") and v is not None:
            v = (closes[i] / v - 1) * 100.0 if v else None
        elif k == "rsi_14" and v is not None:
            v = v - 50.0
        elif k == "volatility_20" and v is not None:
            v = v * 100.0
        elif k == "volume_change" and v is not None:
            v = v * 100.0
        if v is None:
            return None
        f.append(float(v))
    return f


def _dataset(symbols, horizon):
    """All labelled examples across the given stored stocks, oldest dates first."""
    rows = []
    sym_summary = []
    for s in symbols:
        closes, vols = _load_series(s)
        if len(closes) < MIN_SESSIONS + horizon:
            continue
        arrs = _arrays(closes, vols)
        start = 65
        got = 0
        for i in range(start, len(closes) - horizon):
            x = _row(arrs, closes, i)
            if x is None:
                continue
            y = 1 if closes[i + horizon] > closes[i] else 0
            rows.append((i, s, x, y, closes[i + horizon] / closes[i] - 1.0))
            got += 1
        if got:
            sym_summary.append({"symbol": s, "sessions": len(closes), "examples": got})
    rows.sort(key=lambda r: (r[0], r[1]))
    return rows, sym_summary


def _fit(X, y, l2=1.0, iters=450, lr=0.35):
    import numpy as np
    n, d = X.shape
    w = np.zeros(d)
    b = 0.0
    for _ in range(iters):
        z = X @ w + b
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        g = p - y
        w -= lr * ((X.T @ g) / n + (l2 / n) * w)
        b -= lr * float(g.mean())
    return w, b


def _sigmoid(z):
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))


def momentum_model(symbol, horizon=HORIZON):
    """Train on all stored price history, self-check on unseen later dates, and
    return the probability that *symbol* is higher in ~horizon sessions."""
    import numpy as np
    sym = str(symbol or "").strip().upper()
    base = {"symbol": sym, "available": False, "horizon_sessions": int(horizon),
            "probability_pct": None, "lean": None, "model": None, "inputs": [],
            "note": None}

    try:
        from . import db
        all_syms = [s for s in db.distinct_symbols() if db.get_records("market_daily", s, limit=1)]
    except Exception:
        all_syms = []
    all_syms = all_syms[:MAX_SYMBOLS]
    if not all_syms:
        base["note"] = "No price history is stored yet — the momentum model cannot be trained."
        return base

    rows, sym_summary = _dataset(all_syms, horizon)
    if len(rows) < MIN_EXAMPLES:
        base["note"] = ("Not enough stored price history to train the model yet: it has %d labelled examples "
                        "from %d stock(s); it needs at least %d (each stock needs roughly %d+ sessions). "
                        "Store more stocks or longer history first — ORBIT won't train on thin data."
                        % (len(rows), len(sym_summary), MIN_EXAMPLES, MIN_SESSIONS + horizon))
        base["trained_on"] = {"examples": len(rows), "stocks": len(sym_summary)}
        return base

    split = int(len(rows) * 0.7)
    train, test = rows[:split], rows[split:]
    if len(test) < MIN_TEST:
        base["note"] = "Not enough unseen (later) examples to check the model honestly yet."
        return base
    Xtr = np.array([r[2] for r in train], dtype=float)
    ytr = np.array([r[3] for r in train], dtype=float)
    Xte = np.array([r[2] for r in test], dtype=float)
    yte = np.array([r[3] for r in test], dtype=float)
    mu = Xtr.mean(axis=0)
    sd = Xtr.std(axis=0)
    sd[sd < 1e-9] = 1.0
    Ztr, Zte = (Xtr - mu) / sd, (Xte - mu) / sd
    w, b = _fit(Ztr, ytr)
    p_te = 1.0 / (1.0 + np.exp(-np.clip(Zte @ w + b, -30, 30)))
    hit = float(((p_te >= 0.5) == (yte >= 0.5)).mean())
    up_share = float(yte.mean())
    baseline = max(up_share, 1.0 - up_share)
    model_info = {
        "type": "Logistic regression (%d inputs), trained on stored price history only" % len(FEATURES),
        "examples_total": len(rows), "examples_train": len(train), "examples_test": len(test),
        "stocks_total": len(sym_summary), "stocks_in_test": len({r[1] for r in test}),
        "test_hit_rate_pct": round(hit * 100, 1),
        "test_base_rate_pct": round(baseline * 100, 1),
        "edge_pp": round((hit - baseline) * 100, 1),
        "test_up_share_pct": round(up_share * 100, 1),
        "horizon_sessions": int(horizon),
    }
    base["model"] = model_info
    base["trained_on"] = {"examples": len(rows), "stocks": len(sym_summary)}
    if hit <= baseline + 0.005:
        base["caveat"] = ("On unseen later dates this model did no better than always guessing the majority direction "
                          "(%0.1f%% vs %0.1f%%). Treat the probability as a rough summary, not an edge."
                          % (hit * 100, baseline * 100))

    # predict for this symbol at its latest stored session
    if sym not in [x["symbol"] for x in sym_summary]:
        base["note"] = ("The model is trained (%d examples from %d stored stocks) but %s has too little stored "
                        "price history to score. Store it first (💾 Store in Neon)."
                        % (len(rows), len(sym_summary), sym or "this stock"))
        return base
    closes, vols = _load_series(sym)
    arrs = _arrays(closes, vols)
    x_last = _row(arrs, closes, len(closes) - 1)
    if x_last is None:
        base["note"] = "The latest stored session of %s does not have all inputs yet." % sym
        return base
    x = (np.array([x_last], dtype=float) - mu) / sd
    logit = float((x @ w + b)[0])
    prob = _sigmoid(logit)
    contributions = [(FEATURES[k], float(w[k] * x[0][k]), float(x_last[k])) for k in range(len(FEATURES))]
    contributions.sort(key=lambda t: -abs(t[1]))
    inputs = []
    for key, c, raw in contributions:
        inputs.append({"key": key, "label": FEATURE_LABELS[key], "value": round(raw, 2),
                       "push": ("up" if c > 0.02 else ("down" if c < -0.02 else "neutral")),
                       "weight": round(c, 3)})
    prob_pct = round(prob * 100, 1)
    lean = "Leans up" if prob >= 0.55 else ("Leans down" if prob <= 0.45 else "Too close to call")
    base.update({
        "available": True, "probability_pct": prob_pct, "lean": lean, "inputs": inputs,
        "last_close": round(closes[-1], 2), "sessions_used": len(closes),
        "note": ("Trained only on the price history stored in ORBIT (%d examples from %d stock(s)); "
                 "the self-check used later dates the model never saw: %0.1f%% hit-rate vs %0.1f%% for always "
                 "guessing the majority direction. This is a research reading of the stored past — not a forecast, "
                 "not a probability guarantee, and not investment advice."
                 % (len(rows), len(sym_summary), hit * 100, baseline * 100)),
    })
    return base

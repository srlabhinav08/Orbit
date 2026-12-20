"""ORBIT's built-in explainer ("AI helper"): plain-English explanation of every block
and every term ORBIT shows. It is deterministic and offline — it explains the same
stored data the screen displays and never invents facts or forecasts."""

TOPICS = {
    "terms": {
        "title": "Tap any number or term",
        "what": "Every figure on the screen — CAGR, P/E, ROE, operating margin, 52-week high, RSI, pivot levels and so on — can be tapped. A small box opens with what it means in simple English, how it is calculated, whether it is generally good or bad (with a health bar), and the industry median for this stock.",
        "how": "The explanation comes from ORBIT's built-in offline glossary, so it explains only what is actually shown. The industry median is the median of your own stored same-sector peers — when fewer than two peers have that figure, the box says it is not available yet instead of guessing.",
        "tip": "The good/bad bar is a reading aid with fixed rule-of-thumb bands, not a recommendation. Compare within the same industry — banks and software companies naturally have different normal levels.",
    },
    "keystats": {
        "title": "Key stats at a glance",
        "what": "A compact snapshot of the most important numbers for the latest statement period: revenue, profit, margins, growth, cash backing, debt, ROCE, market cap, P/E and shares.",
        "how": "Calculated only from stored statements and the latest stored close (amounts converted to ₹ crore). Tap any tile's label to see its definition, industry median and good/bad bar.",
        "tip": "Tiles showing “—” mean the source doesn't carry that number — ORBIT never fills them with guesses.",
    },
    "score": {
        "title": "ORBIT scorecard (ring + bars)",
        "what": "A friendly 0–10 summary of ORBIT's own variables in four groups: Momentum (price trend), Quality (business health), Growth (revenue and profit growth) and Value (cheaper P/E and P/B). The ring is the average of the scores that can be computed.",
        "how": "Each score is the plain average of a few line-mapped variables; the exact bands are shown under “How each score is built” and in each bar's tap popup. Value uses fixed reference bands (not sector-relative), and any score missing its inputs is shown as “—”.",
        "tip": "This is a description of stored data, not a rating or recommendation. A fast-growing company can score low on Value and still be fairly priced.",
    },
    "watch": {
        "title": "Watchlist & market depth",
        "what": "A compact list of the stocks you saved to your watchlist, with the latest stored close and 1-day change. Below it, market depth shows the best bid and ask if stored.",
        "how": "Prices come from your stored daily rows. Bid/ask depth appears only when a stored row actually carries it — ORBIT's free sources give prices only, so the ladder honestly stays empty rather than showing invented numbers.",
        "tip": "Use “☆ Add to watchlist” in Block 6, or the button in this section, to add stocks.",
    },
    "home": {
        "title": "How ORBIT works",
        "what": "Type any NSE stock symbol (e.g. HCLTECH) or a company name. ORBIT opens a stock page with six blocks: fundamentals, its own AI variables, charts, news, other AI models and your data room.",
        "how": "Search autofill uses the full NSE list from the GitHub Indian-market archive. Nothing is saved in Neon until you tap “Store in Neon”; opening a stock only previews live data.",
        "tip": "This is personal research only — not a forecast, recommendation or trade.",
    },
    "fund": {
        "title": "Block 1 · Fundamentals",
        "what": "The company's numbers in plain terms: how much it sells (revenue), what it keeps (net profit), margins, growth, debt and cash — each tied to the period it belongs to.",
        "how": "The Data Service agent fetches quarterly and yearly statements from Yahoo Finance, matches line items in any vendor naming style, uses the year-end statement only to fill gaps (marked *), and adds your own Screener export when you import it.",
        "tip": "A blank shows “—” on purpose: if the source doesn't carry a number, ORBIT does not guess it.",
    },
    "insights": {
        "title": "AI Insights",
        "what": "A two-line plain-English summary of the latest financial trend and the latest news note for this stock.",
        "how": "It is written from stored numbers only: revenue and net-profit change versus the same period last year and the operating margin before/after. The news line quotes only a newsletter you stored.",
        "tip": "It is a summary of the past, not a prediction.",
    },
    "performance": {
        "title": "Performance",
        "what": "Today's low and high, the 52-week low and high, the open, the previous close and the traded volume.",
        "how": "All from the stored daily price rows; the 52-week range is the last 252 stored sessions. Thursday/Friday market gaps or missing sessions are not filled in.",
        "tip": "Circuit limits and live VWAP are not stored, so ORBIT doesn't show them.",
    },
    "ratios": {
        "title": "Fundamentals grid (ratios)",
        "what": "Mkt Cap, P/E, P/B, ROE, EPS, Dividend Yield, Book Value, Face Value and Debt-to-Equity — the common one-glance ratios.",
        "how": "Mkt Cap = latest close × shares outstanding. P/E = market cap ÷ last 4 quarters' net profit (TTM). ROE = TTM net profit ÷ shareholders' equity. P/B = market cap ÷ equity. Book Value per share = equity ÷ shares. Div Yield = dividends in the last 365 days ÷ price. D/E = total debt ÷ equity.",
        "tip": "P/E is hidden when TTM profit is negative. Industry P/E stays “—” until peers have stored P/E.",
    },
    "finperf": {
        "title": "Financial performance",
        "what": "The latest quarter (or year) revenue and profit in ₹ crore and how much they changed versus the same period a year ago.",
        "how": "Quarterly and yearly views come from the stored statements. Percentages compare with the same quarter last year (for quarterly) or the previous year (for yearly).",
        "tip": "A bank's statement has no “operating profit” line, so that figure is not shown for banks.",
    },
    "growth": {
        "title": "Growth (1Y TTM and 3Y CAGR)",
        "what": "How fast revenue and profit grew over one year and over three years.",
        "how": "1Y (TTM) = the last 4 quarters added up versus the 4 quarters before. 3Y CAGR = compound yearly growth from the annual statements 3 years apart (or TTM vs TTM 3 years ago when enough quarters exist).",
        "tip": "CAGR is shown only when both endpoints are positive — a negative base makes CAGR meaningless.",
    },
    "datacheck": {
        "title": "Data check by the agent",
        "what": "A transparent report of what the agent could obtain, what it filled and what it had to leave blank for the latest period.",
        "how": "The agent tries Yahoo statements (quarterly + yearly, legacy attributes, alternate listing .NS ↔ .BO), the GitHub directory, TejHQ prices and your imported Screener CSV. Missing fields stay blank.",
        "tip": "If something is missing here, import your own Screener export in Block 6 to fill it in.",
    },
    "screener": {
        "title": "From your Screener export",
        "what": "The rows you imported from your own Screener CSV, shown in the same card style next to the fetched data.",
        "how": "Screener terms allow personal viewing only, so ORBIT never scrapes Screener. You import the file you exported yourself in Block 6; it is labelled with your source and marked “not cross-verified”.",
        "tip": "Amounts are shown in ₹ crore exactly as exported. Keep the export private.",
    },
    "holding": {
        "title": "Shareholding pattern",
        "what": "Who owns the company: promoters, FIIs (foreign institutions), DIIs (domestic institutions) and the public.",
        "how": "Shown only when a shareholding record is stored — rendered from a shareholding CSV you import in Block 6.",
        "tip": "Rising promoter pledge can be a warning sign; ORBIT shows pledged % when it is stored.",
    },
    "similar": {
        "title": "Similar stocks",
        "what": "Other companies in the same sector with a stored price and 1-day change.",
        "how": "Sector is taken from stored instrument data; prices are the latest stored close and the previous session close. Only peers with stored data appear.",
        "tip": "Tap any row to open that stock's page.",
    },
    "vars": {
        "title": "Block 2 · ORBIT's own AI variables",
        "what": "Variables the agent builds from prices, statements, ownership and newsletters, then weighs by how reliably each one predicted past returns.",
        "how": "Each variable has a meaning, an exact formula, today's value, its weight and its influence share. Weights are measured on history the model did not learn from; weak variables get near-zero weight.",
        "tip": "A variable with no proven link yet is shown with weight “no proven link yet” — not hidden.",
    },
    "charts": {
        "title": "Block 3 · Charts & technicals",
        "what": "The stored price history in ranges (1M to All), support/resistance levels, moving averages and delivery %.",
        "how": "Prices are the verified consensus series (or the best single stored source). Pivots, MA/EMA and returns are calculated only from stored closes.",
        "tip": "Hover or read the low/high caption for exact values; purple/right is up, red is down only.",
    },
    "pivots": {
        "title": "Support and Resistance",
        "what": "Classic pivot levels: R1–R3 above and S1–S3 below the pivot price.",
        "how": "Pivot = (High + Low + Close) ÷ 3 of the last stored session; R1 = 2×Pivot − Low, S1 = 2×Pivot − High, R2 = Pivot + (High − Low), R3 = High + 2×(Pivot − Low), and mirrored for S2/S3.",
        "tip": "Textbook levels, not a buy/sell signal.",
    },
    "ma": {
        "title": "Moving averages",
        "what": "The 10, 20 and 50-day simple average (MA) and exponential average (EMA) of stored closes.",
        "how": "MA is the plain average of the last N closes; EMA gives more weight to recent closes (k = 2 ÷ (N+1)). Green means the price is above the average, red means below.",
        "tip": "Needs at least 10 stored sessions.",
    },
    "delivery": {
        "title": "Delivery volume percentage",
        "what": "How much of the day's traded volume was actually delivered (taken for keeps) instead of squared off.",
        "how": "Shown only when the stored rows carry delivery data — TejHQ with a key on the server, or an imported CSV. Free sources don't include it.",
        "tip": "If it is blank here, ORBIT simply has no delivery source connected.",
    },
    "heatmap": {
        "title": "Sector heatmap",
        "what": "All stocks you have price data for, grouped by sector and coloured by 3-month return.",
        "how": "3-month return is calculated from stored closes; your current stock is outlined. Purple is up, red is down.",
        "tip": "Only stocks with stored prices appear.",
    },
    "operations": {
        "title": "Operations map",
        "what": "Where the company is based, plotted on a simple India outline.",
        "how": "The city is used only when an instrument record stores it. Plant or office locations are not verified by ORBIT.",
        "tip": "If no location is stored, the map says so instead of guessing.",
    },
    "news": {
        "title": "Block 4 · News & newsletters",
        "what": "Ask about any topic (e.g. “rate hike”) and ORBIT checks your stored newsletters and tries live headlines, then explains how the topic connects to this stock.",
        "how": "Stored newsletter text is scored by word matches and shows sentiment and topic. Live headlines come from a public news search; if it is blocked, ORBIT says so.",
        "tip": "Headlines are not analysis — open the link to verify before acting.",
    },
    "events": {
        "title": "Events",
        "what": "Corporate events for this stock: results dates, dividends and splits.",
        "how": "From stored event records (Yahoo actions or TejHQ actions) — dates, type and dividend amount per share when present.",
        "tip": "Events appear after you Store the stock.",
    },
    "models": {
        "title": "Block 5 · Other AI models",
        "what": "External pretrained models (Kronos) you can run as scenarios next to ORBIT's own auditable score.",
        "how": "Kronos must be switched on for the server and its package installed; otherwise this block says it is not enabled. ORBIT's own model in Block 2 always works.",
        "tip": "Use these as scenarios, never as signals.",
    },
    "room": {
        "title": "Block 6 · Your data room",
        "what": "Import your own CSVs (prices, statements, Screener export, ownership, events, newsletters), write notes, set price alerts, keep a practice portfolio and see trust flags.",
        "how": "Every imported row is validated and labelled with your source and licence, and is never silently merged into verified data. You can clear this stock or everything from Neon with typed confirmation.",
        "tip": "Practice portfolio and alerts use stored data only — no real trades.",
    },
    "portfolio": {
        "title": "Practice portfolio (SIP / Sell / Buy bar)",
        "what": "A learning-only tracker: record buys, SIPs or remove holdings and see gain/loss against the latest stored close.",
        "how": "Buy records the price and quantity you enter; SIP divides the amount by the latest stored close. Sell only removes a practice entry.",
        "tip": "Nothing here is a real order, and no money moves.",
    },
}

ALIASES = {
    "insights": "insights", "ai": "insights", "performance": "performance", "ratios": "ratios",
    "grid": "ratios", "finperf": "finperf", "growth": "growth", "datacheck": "datacheck",
    "screener": "screener", "holding": "holding", "shareholding": "holding", "similar": "similar",
    "peers": "similar", "vars": "vars", "charts": "charts", "pivots": "pivots", "ma": "ma",
    "delivery": "delivery", "heatmap": "heatmap", "operations": "operations", "map": "operations",
    "news": "news", "events": "events", "models": "models", "room": "room", "portfolio": "portfolio",
    "home": "home", "fund": "fund", "fundamentals": "fund",
    "terms": "terms", "term": "terms", "keystats": "keystats", "score": "score", "scorecard": "score",
    "watch": "watch", "watchlist": "watch", "depth": "watch",
}


def list_topics():
    return [{"key": k, "title": v["title"]} for k, v in TOPICS.items()]


def explain(topic, symbol=None):
    key = ALIASES.get((topic or "").strip().lower(), "home")
    item = TOPICS.get(key, TOPICS["home"])
    out = {"topic": key, "title": item["title"], "what": item["what"],
           "how": item["how"], "tip": item["tip"], "current": []}
    if symbol:
        out["current"] = _current_facts(symbol, key)
    return out


def _current_facts(symbol, key):
    """Short, factual lines from stored data for this stock (never guesses)."""
    from . import db
    facts = []
    try:
        px = db.get_records("market_daily", symbol, limit=600)
        if px:
            rows = sorted(px, key=lambda r: str((r.get("payload") or {}).get("session_date") or r.get("observation_date") or ""))
            last_p = rows[-1].get("payload") or {}
            c = last_p.get("close")
            facts.append("Stored sessions: %d · last close ₹%s on %s" % (
                len(rows), ("%.2f" % float(c)) if c is not None else "—",
                last_p.get("session_date") or rows[-1].get("observation_date") or "—"))
        else:
            facts.append("No price sessions stored yet for %s." % symbol)
    except Exception:
        pass
    try:
        fin = db.get_records("financials", symbol, limit=50)
        if fin:
            facts.append("Statement periods stored: %d" % len(fin))
        else:
            facts.append("No statement periods stored yet.")
    except Exception:
        pass
    try:
        own = db.get_records("ownership", symbol, limit=10)
        facts.append("Shareholding records stored: %d" % len(own) if own else "No shareholding record stored.")
    except Exception:
        pass
    return facts

"""Free/personal-research data adapters. No automated NSE/BSE website scraping."""
import asyncio
import io
import os
import pandas as pd

TEJ_TERMS = "https://tejhq.dev/data-terms"
YAHOO_TERMS = "https://github.com/ranaroussi/yfinance#legal-stuff"
GITHUB_TERMS = "https://github.com/aswinv90/indian-market-historical-data/blob/main/LICENSE"
GITHUB_ARCHIVE = "https://raw.githubusercontent.com/aswinv90/indian-market-historical-data/main"


def _tej_bundle_sync(symbol, exchange, start, end, api_key="", include_actions=True):
    from tej import Client
    client = Client(api_key=api_key or None, timeout=25, max_retries=2,
                    user_agent_suffix="ORBIT-private-research/1.0")
    prices = client.ohlcv(symbol, exchange, start, end)
    actions = []
    if include_actions:
        try:
            actions = client.actions(symbol)
        except Exception:
            # A failed optional event endpoint must not discard valid OHLCV rows.
            actions = []
    delivery = []
    if api_key:
        try:
            adjusted = client.adjusted(symbol, exchange, start, end)
            adjusted_by_date = {str(r.get("date")): r for r in adjusted}
            for row in prices:
                adj = adjusted_by_date.get(str(row.get("date")), {})
                if adj.get("adj_close") is not None:
                    row["adj_close"] = adj.get("adj_close")
                    row["adj_factor_cumulative"] = adj.get("adj_factor_cumulative")
        except Exception:
            pass
        try:
            delivery = client.delivery(symbol, exchange, start, end)
            delivery_by_date = {str(r.get("date")): r for r in delivery}
            for row in prices:
                extra = delivery_by_date.get(str(row.get("date")), {})
                row["delivery_quantity"] = extra.get("delivery_qty")
                row["delivery_pct"] = extra.get("delivery_pct")
        except Exception:
            delivery = []
    return prices, actions, delivery


async def tej_bundle(symbol, exchange, start, end, include_actions=True):
    key = os.getenv("TEJHQ_API_KEY", "").strip()
    return await asyncio.to_thread(
        _tej_bundle_sync, symbol, exchange, start, end, key, include_actions
    )


def _safe_float(value):
    try:
        x = float(value)
        return x if pd.notna(x) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _norm_name(name):
    """'Total Revenue' / 'TotalRevenue' / 'total_revenue' all become 'totalrevenue'."""
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _pick_row(df, names):
    """Find a statement line item regardless of the vendor's naming style."""
    if df is None or getattr(df, "empty", True):
        return None
    index = {_norm_name(i): i for i in df.index}
    for wanted in names:
        key = _norm_name(wanted)
        if key in index:
            return df.loc[index[key]]
    return None


def _yahoo_bundle_sync(symbol, exchange, start, end, include_market=True,
                       include_financials=True, include_events=True, include_instrument=True):
    import yfinance as yf
    suffix = ".NS" if exchange == "nse" else ".BO"
    ticker_symbol = symbol.upper() + suffix
    ticker = yf.Ticker(ticker_symbol)
    bars = []
    events = []
    if include_market:
        frame = ticker.history(start=start, end=end, auto_adjust=False, actions=True, repair=True)
        if frame is not None and not frame.empty:
            for index, row in frame.iterrows():
                bars.append({
                    "date": str(pd.Timestamp(index).date()),
                    "open": row.get("Open"), "high": row.get("High"),
                    "low": row.get("Low"), "close": row.get("Close"),
                    "adj_close": row.get("Adj Close"), "volume": row.get("Volume"),
                    "dividend": row.get("Dividends"), "stock_splits": row.get("Stock Splits"),
                })
    try:
        meta = ticker.get_info() or {} if include_instrument else {}
    except Exception:
        meta = {}

    financials = []
    if include_financials:
        import logging
        log = logging.getLogger(__name__)

        def _get(label, fn):
            try:
                return fn()
            except Exception as exc:
                log.warning("yahoo %s %s failed: %s", ticker_symbol, label, type(exc).__name__)
                return None

        quarterly = (
            _get("q_income", lambda: ticker.get_income_stmt(freq="quarterly")),
            _get("q_balance", lambda: ticker.get_balance_sheet(freq="quarterly")),
            _get("q_cashflow", lambda: ticker.get_cash_flow(freq="quarterly")),
        )
        yearly = (
            _get("a_income", lambda: ticker.get_income_stmt(freq="yearly")),
            _get("a_balance", lambda: ticker.get_balance_sheet(freq="yearly")),
            _get("a_cashflow", lambda: ticker.get_cash_flow(freq="yearly")),
        )
        # Backup way 1: older yfinance releases expose legacy statement attributes.
        if not any(df is not None and not getattr(df, "empty", True) for df in quarterly + yearly):
            try:
                yearly = (ticker.financials, ticker.balance_sheet, ticker.cashflow)
            except Exception as exc:
                log.warning("yahoo %s legacy statement attributes failed: %s", ticker_symbol, type(exc).__name__)

        def _rows_from(statements, period_type, provider=None):
            income, balance, cashflow = statements
            revenue = _pick_row(income, ["Total Revenue", "Operating Revenue", "Revenue"])
            operating = _pick_row(income, ["Operating Income", "Operating Income Loss", "EBIT"])
            net = _pick_row(income, ["Net Income", "Net Income Common Stockholders",
                                     "Net Income Continuous Operations"])
            debt = _pick_row(balance, ["Total Debt"])
            equity = _pick_row(balance, ["Stockholders Equity", "Common Stock Equity",
                                         "Total Equity Gross Minority Interest"])
            total_assets = _pick_row(balance, ["Total Assets"])
            current_liabilities = _pick_row(balance, ["Current Liabilities", "Total Current Liabilities"])
            op_cash = _pick_row(cashflow, ["Operating Cash Flow",
                                           "Cash Flow From Continuing Operating Activities"])
            shares = _pick_row(income, ["Diluted Average Shares", "Basic Average Shares",
                                        "Ordinary Shares Number"])
            columns = set()
            for df in (income, balance, cashflow):
                if df is not None and not getattr(df, "empty", True):
                    columns.update(df.columns)

            def val(series, period):
                try:
                    number = float(series.get(period)) if series is not None else None
                    return number if pd.notna(number) else None
                except (TypeError, ValueError):
                    return None

            out = []
            for period in sorted(columns):
                try:
                    period_end = str(pd.Timestamp(period).date())
                except Exception:
                    continue
                assets, liab = val(total_assets, period), val(current_liabilities, period)
                item = {
                    "symbol": symbol.upper(), "period_end": period_end,
                    "period_type": period_type, "consolidated": None,
                    "revenue": val(revenue, period), "operating_profit": val(operating, period),
                    "net_profit": val(net, period), "total_debt": val(debt, period),
                    "operating_cash_flow": val(op_cash, period),
                    "equity": val(equity, period),
                    "total_assets": assets, "current_liabilities": liab,
                    "capital_employed": (assets - liab) if (assets is not None and liab is not None) else None,
                    "shares_outstanding": val(shares, period),
                    "currency": meta.get("currency"), "amount_unit": "INR",
                    "provider_symbol": provider or ticker_symbol,
                    "statement_basis": "vendor_reported_unspecified",
                }
                if any(item[k] is not None for k in (
                    "revenue", "operating_profit", "net_profit", "total_debt",
                    "operating_cash_flow", "equity", "total_assets"
                )):
                    out.append(item)
            return out

        quarterly_rows = _rows_from(quarterly, "quarterly")
        yearly_rows = {r["period_end"]: r for r in _rows_from(yearly, "yearly")}
        # Quarterly is primary. Annual statements only fill gaps: a quarter with a
        # missing field (e.g. cash flow) borrows the year-end value and says so,
        # and year-end periods the quarterly feed omitted are added as yearly rows.
        merged = {}
        for row in quarterly_rows:
            annual = yearly_rows.get(row["period_end"])
            if annual:
                for key in ("revenue", "operating_profit", "net_profit", "total_debt",
                            "operating_cash_flow", "equity", "total_assets",
                            "current_liabilities", "capital_employed"):
                    if key in ("revenue", "operating_profit", "net_profit", "total_debt",
                               "operating_cash_flow", "equity", "total_assets",
                               "current_liabilities", "capital_employed", "shares_outstanding") \
                            and row.get(key) is None and annual.get(key) is not None:
                        row[key] = annual[key]
                        row["filled_from_annual"] = sorted(set(row.get("filled_from_annual", [])) | {key})
            merged[row["period_end"]] = row
        for period_end, annual in yearly_rows.items():
            if period_end not in merged:
                merged[period_end] = annual
        financials = [merged[k] for k in sorted(merged)]
        # Backup way 2: if the primary listing returned nothing, try the other exchange
        # listing of the same company (.NS <-> .BO) — the agent never leaves a gap untried.
        if not financials:
            alt_symbol = symbol.upper() + (".BO" if exchange.lower() == "nse" else ".NS")
            try:
                alt = yf.Ticker(alt_symbol)

                def _safe_alt(fn, label):
                    try:
                        return fn()
                    except Exception as exc:
                        log.warning("yahoo alt %s %s failed: %s", alt_symbol, label, type(exc).__name__)
                        return None

                alt_rows = _rows_from((
                    _safe_alt(lambda: alt.get_income_stmt(freq="quarterly"), "q_income"),
                    _safe_alt(lambda: alt.get_balance_sheet(freq="quarterly"), "q_balance"),
                    _safe_alt(lambda: alt.get_cash_flow(freq="quarterly"), "q_cashflow"),
                ), "quarterly", alt_symbol) + _rows_from((
                    _safe_alt(lambda: alt.get_income_stmt(freq="yearly"), "a_income"),
                    _safe_alt(lambda: alt.get_balance_sheet(freq="yearly"), "a_balance"),
                    _safe_alt(lambda: alt.get_cash_flow(freq="yearly"), "a_cashflow"),
                ), "yearly", alt_symbol)
                financials = sorted(alt_rows, key=lambda r: r["period_end"])
            except Exception as exc:
                log.warning("yahoo alternate listing %s failed: %s", alt_symbol, type(exc).__name__)

    if include_events:
        try:
            action_frame = ticker.actions
            if action_frame is not None and not action_frame.empty:
                for index, row in action_frame.iterrows():
                    dt = str(pd.Timestamp(index).date())
                    dividend = _safe_float(row.get("Dividends", 0))
                    split = _safe_float(row.get("Stock Splits", 0))
                    if dividend:
                        events.append({"symbol": symbol.upper(), "event_date": dt,
                                       "event_type": "dividend", "title": f"Dividend: {dividend}",
                                       "amount": dividend})
                    if split:
                        events.append({"symbol": symbol.upper(), "event_date": dt,
                                       "event_type": "stock_split", "title": f"Stock split: {split}",
                                       "ratio": split})
        except Exception:
            events = []

    instrument = {
        "symbol": symbol.upper(), "exchange": exchange.upper(),
        "company_name": meta.get("longName") or meta.get("shortName") or symbol.upper(),
        "sector": meta.get("sector"), "industry": meta.get("industry"),
        "isin": meta.get("isin"), "provider_symbol": ticker_symbol,
        "currency": meta.get("currency"),
    } if include_instrument else {}
    return bars, financials, events, instrument


async def yahoo_bundle(symbol, exchange, start, end, include_market=True,
                       include_financials=True, include_events=True, include_instrument=True):
    return await asyncio.to_thread(
        _yahoo_bundle_sync, symbol, exchange, start, end,
        include_market, include_financials, include_events, include_instrument
    )


async def github_archive_bars(symbol, exchange):
    """GitHub personal-use archive fallback; it mirrors yfinance, so not a second vote."""
    suffix = "_NS" if exchange == "nse" else "_BO"
    url = f"{GITHUB_ARCHIVE}/data/{exchange.upper()}/{symbol.upper()}{suffix}.parquet"
    import httpx
    async with httpx.AsyncClient(timeout=40, follow_redirects=False) as client:
        response = await client.get(url, headers={"User-Agent": "ORBIT-private-research/1.0"})
        if response.status_code == 404:
            return []
        response.raise_for_status()
    frame = await asyncio.to_thread(pd.read_parquet, io.BytesIO(response.content))
    output = []
    for index, row in frame.iterrows():
        output.append({
            "date": str(pd.Timestamp(index).date()),
            "open": row.get("Open"), "high": row.get("High"), "low": row.get("Low"),
            "close": row.get("Close"), "adj_close": row.get("Adj Close"),
            "volume": row.get("Volume"), "dividend": row.get("Dividends"),
            "stock_splits": row.get("Stock Splits"),
        })
    return output


async def github_directory_lookup(symbol, exchange="nse"):
    """GitHub library: NSE/BSE security directory (company name, ISIN, series).
    Personal/non-commercial licence. Returns one instrument dict or {} —
    the agent merges this with Yahoo metadata, never invents a sector."""
    import csv as _csv
    import httpx
    sym = symbol.strip().upper()
    fname = "stock_list_nse.csv" if exchange == "nse" else "stock_list_bse.csv"
    url = f"{GITHUB_ARCHIVE}/{fname}"
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            resp = await client.get(url, headers={"User-Agent": "ORBIT-private-research/1.0"})
            resp.raise_for_status()
        text = resp.text
        if "<html" in text[:500].lower():
            return {}
        for raw in _csv.DictReader(io.StringIO(text)):
            row = {str(k).strip(): v for k, v in raw.items() if k}
            if exchange == "nse":
                if str(row.get("SYMBOL") or "").strip().upper() == sym:
                    return {"symbol": sym, "exchange": "NSE",
                            "company_name": row.get("NAME OF COMPANY"),
                            "series": row.get("SERIES"), "isin": row.get("ISIN NUMBER"),
                            "face_value": row.get("FACE VALUE"),
                            "source": "github_indian_market_archive:nse_directory"}
            else:
                if str(row.get("Tradingsymbol") or row.get("Symbol") or "").strip().upper() == sym:
                    return {"symbol": sym, "exchange": "BSE",
                            "company_name": row.get("Issuer Name"),
                            "sector": row.get("Sector") or row.get("Group"),
                            "isin": row.get("ISIN"),
                            "source": "github_indian_market_archive:bse_directory"}
    except Exception:
        return {}
    return {}


_DIR_CACHE = {"nse": (0.0, []), "bse": (0.0, [])}
_DIR_TTL_SECONDS = 12 * 3600


async def github_stock_directory(exchange="nse"):
    """Full listed-stock directory from the GitHub Indian-market archive, cached in
    process memory for 12h. Used for autofill of EVERY listed stock (symbol + name).
    Personal/non-commercial licence; if the download fails, the last good copy (or [])
    is returned — autofill still works for known tickers and any typed ticker."""
    import csv as _csv
    import time
    import httpx
    ex = exchange.lower()
    ts, cached = _DIR_CACHE.get(ex, (0.0, []))
    if cached and (time.time() - ts) < _DIR_TTL_SECONDS:
        return cached
    fname = "stock_list_nse.csv" if ex == "nse" else "stock_list_bse.csv"
    url = f"{GITHUB_ARCHIVE}/{fname}"
    out = []
    try:
        async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
            resp = await client.get(url, headers={"User-Agent": "ORBIT-private-research/1.0"})
            resp.raise_for_status()
        text = resp.text
        if "<html" in text[:500].lower():
            return cached
        for raw in _csv.DictReader(io.StringIO(text)):
            row = {str(k).strip(): v for k, v in raw.items() if k}
            if ex == "nse":
                sym = str(row.get("SYMBOL") or "").strip().upper()
                name = str(row.get("NAME OF COMPANY") or "").strip()
                series = str(row.get("SERIES") or "").strip()
            else:
                sym = str(row.get("Tradingsymbol") or row.get("Symbol") or "").strip().upper()
                name = str(row.get("Issuer Name") or "").strip()
                series = str(row.get("Sector") or row.get("Group") or "").strip()
            if sym:
                out.append({"symbol": sym, "name": name, "series": series})
        if out:
            _DIR_CACHE[ex] = (time.time(), out)
            return out
    except Exception:
        return cached
    return cached


def peek_stock_directory(exchange="nse"):
    """Last downloaded NSE/BSE directory held in memory — no network call.
    Empty list if the directory has not been loaded yet in this process."""
    return _DIR_CACHE.get(str(exchange or "nse").lower(), (0.0, []))[1]


async def world_bank_macro():
    import httpx
    indicators = {
        "NY.GDP.MKTP.KD.ZG": "GDP growth (annual %)",
        "FP.CPI.TOTL.ZG": "Inflation, consumer prices (annual %)",
        "NE.GDI.TOTL.ZS": "Gross capital formation (% of GDP)",
        "BN.CAB.XOKA.GD.ZS": "Current account balance (% of GDP)",
        "PA.NUS.FCRF": "Official exchange rate (LCU per US$, period average)",
        "NV.IND.MANF.ZS": "Manufacturing value added (% of GDP)",
    }
    rows = []
    async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
        for code, label in indicators.items():
            url = f"https://api.worldbank.org/v2/country/IND/indicator/{code}"
            response = await client.get(url, params={"format": "json", "per_page": 100, "date": "2000:2026"})
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list) or len(payload) < 2:
                continue
            for item in payload[1] or []:
                if item.get("value") is not None:
                    rows.append({
                        "country": "India", "country_code": "IND",
                        "indicator_code": code, "indicator": label,
                        "year": int(item["date"]), "value": float(item["value"]),
                        "unit": item.get("unit") or None,
                    })
    return rows


def normalize_tej_actions(symbol, rows):
    output = []
    for item in rows or []:
        dt = item.get("ex_date")
        if not dt:
            continue
        ratio = None
        if item.get("ratio_num") is not None and item.get("ratio_den") not in (None, 0):
            ratio = f"{item['ratio_num']}:{item['ratio_den']}"
        output.append({
            "symbol": symbol.upper(), "event_date": str(dt)[:10],
            "event_type": str(item.get("type") or "corporate_action"),
            "title": str(item.get("raw_subject") or item.get("type") or "Corporate action"),
            "amount": item.get("cash_amount"), "ratio": ratio,
            "record_date": item.get("record_date"), "source_exchange": item.get("exchange"),
            "isin": item.get("isin"), "company": item.get("company"),
        })
    return output

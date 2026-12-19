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
        try:
            income = ticker.get_income_stmt(freq="quarterly")
            balance = ticker.get_balance_sheet(freq="quarterly")
            cashflow = ticker.get_cash_flow(freq="quarterly")

            def pick(df, names):
                if df is None or getattr(df, "empty", True):
                    return None
                for name in names:
                    if name in df.index:
                        return df.loc[name]
                return None

            revenue = pick(income, ["Total Revenue", "Operating Revenue"])
            operating = pick(income, ["Operating Income", "Operating Income Loss"])
            net = pick(income, ["Net Income", "Net Income Common Stockholders"])
            debt = pick(balance, ["Total Debt"])
            op_cash = pick(cashflow, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])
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

            for period in sorted(columns):
                try:
                    period_end = str(pd.Timestamp(period).date())
                except Exception:
                    continue
                record = {
                    "symbol": symbol.upper(), "period_end": period_end,
                    "period_type": "quarterly", "consolidated": None,
                    "revenue": val(revenue, period), "operating_profit": val(operating, period),
                    "net_profit": val(net, period), "total_debt": val(debt, period),
                    "operating_cash_flow": val(op_cash, period),
                    "currency": meta.get("currency"), "provider_symbol": ticker_symbol,
                    "statement_basis": "vendor_reported_unspecified",
                }
                if any(record[k] is not None for k in (
                    "revenue", "operating_profit", "net_profit", "total_debt", "operating_cash_flow"
                )):
                    financials.append(record)
        except Exception:
            financials = []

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

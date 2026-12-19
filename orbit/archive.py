"""Free, personal-use market context feeds from the licensed public GitHub archive.

This archive is community assembled, not an exchange-authorised feed. Its own
personal/non-commercial licence is recorded on every row. It is not used as an
independent confirmation of Yahoo-derived OHLCV.
"""
import asyncio
import csv
import hashlib
import io
from datetime import datetime, timezone

import httpx
import pandas as pd

from . import db

BASE = "https://raw.githubusercontent.com/aswinv90/indian-market-historical-data/main"
LICENSE_URL = "https://github.com/aswinv90/indian-market-historical-data/blob/main/LICENSE"
SOURCE = "indian_market_archive"
SOURCE_GROUP = "community_assembled_personal_research"
ARCHIVE_FILES = {
    "nse_directory": "stock_list_nse.csv",
    "bse_directory": "stock_list_bse.csv",
    "corporate_actions": "data/CORPORATE_ACTIONS/corporate_actions.csv",
    "fii_dii_cash": "data/FLOWS/fii_dii_cash.csv",
    "fii_derivatives": "data/FLOWS/fii_derivatives.csv",
    "fpi_monthly": "data/FLOWS/fpi_monthly_history.csv",
    "forex": "data/MACRO/forex_rates.csv",
    "bond_yield": "data/MACRO/in10y_bond_yield.csv",
    "rbi_policy": "data/MACRO/rbi_policy_rates.csv",
    "cpi": "data/MACRO/cpi_inflation.csv",
    "index_catalog": "data/INDICES/index_list.csv",
}
ARCHIVE_INDEX_FILES = ("NIFTY_50", "SENSEX", "NIFTY_BANK", "NIFTY_IT", "NIFTY_PHARMA", "NIFTY_500", "INDIA_VIX")


def _clean(value):
    if value is None:
        return None
    value = str(value).strip()
    if value in ("", "-", "None", "nan", "NaN"):
        return None
    try:
        if value.isdigit():
            return int(value)
        number = float(value)
        if number.is_integer():
            return int(number)
        return number
    except ValueError:
        return value


def _record(dataset, symbol, obs_date, record_key, payload, source_suffix=""):
    return {
        "dataset": dataset,
        "symbol": symbol or "",
        "observation_date": str(obs_date or ""),
        "record_key": str(record_key or obs_date or "master"),
        "source": SOURCE + (":" + source_suffix if source_suffix else ""),
        "source_group": SOURCE_GROUP,
        "quality_status": "archive_single_source",
        "quality_flags": [
            "community_assembled_dataset",
            "not_independently_cross_verified",
            "personal_noncommercial_research_licence",
        ],
        "licence_reference": LICENSE_URL,
        "payload": payload,
    }


def _event_key(row):
    raw = "|".join(str(row.get(k) or "") for k in (
        "Symbol", "Ex_Date", "Record_Date", "Action_Type", "Purpose", "Ratio_or_Amount", "ISIN"
    ))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def transform_archive_csv(name, rows):
    records = []
    for raw in rows:
        row = {str(k).strip(): _clean(v) for k, v in raw.items() if k is not None}
        if name in ("nse_directory", "bse_directory"):
            if name == "nse_directory":
                symbol = str(row.get("SYMBOL") or "").upper()
                if not symbol:
                    continue
                payload = {
                    "symbol": symbol, "exchange": "NSE",
                    "company_name": row.get("NAME OF COMPANY"),
                    "series": row.get("SERIES"), "listing_date": row.get("DATE OF LISTING"),
                    "paid_up_value": row.get("PAID UP VALUE"),
                    "market_lot": row.get("MARKET LOT"), "isin": row.get("ISIN NUMBER"),
                    "face_value": row.get("FACE VALUE"),
                }
                key = "NSE:" + symbol
            else:
                symbol = str(row.get("Tradingsymbol") or "").upper()
                if not symbol:
                    continue
                payload = {
                    "symbol": symbol, "exchange": "BSE",
                    "security_code": row.get("Security Code"),
                    "company_name": row.get("Issuer Name"),
                }
                key = "BSE:" + symbol
            records.append(_record("instruments", symbol, "", key, payload, "security_master"))
        elif name == "corporate_actions":
            symbol = str(row.get("Symbol") or "").upper()
            ex_date = str(row.get("Ex_Date") or row.get("Record_Date") or "")
            if not symbol:
                continue
            payload = {
                "symbol": symbol, "event_date": ex_date or None,
                "record_date": row.get("Record_Date"),
                "company_name": row.get("Company_Name"),
                "series": row.get("Series"),
                "event_type": row.get("Action_Type"),
                "ratio_or_amount": row.get("Ratio_or_Amount"),
                "title": row.get("Purpose"),
                "face_value": row.get("Face_Value"), "isin": row.get("ISIN"),
                "book_closure_start": row.get("BC_Start_Date"),
                "book_closure_end": row.get("BC_End_Date"),
            }
            records.append(_record("events", symbol, ex_date, _event_key(row), payload, "corporate_actions"))
        elif name == "fii_dii_cash":
            obs = str(row.get("Date") or "")
            if obs:
                records.append(_record("institutional_flows", "INDIA", obs, obs, row, "fii_dii_cash"))
        elif name == "fii_derivatives":
            obs = str(row.get("Date") or "")
            if obs:
                records.append(_record("derivatives_positioning", "INDIA", obs, obs, row, "fii_derivatives"))
        elif name == "fpi_monthly":
            year, month = row.get("Year"), row.get("Month")
            month_map = {m.lower(): f"{i:02d}" for i, m in enumerate(
                ("January","February","March","April","May","June","July","August","September","October","November","December"), 1
            )}
            month_num = month_map.get(str(month or "").lower(), "00")
            obs = f"{year}-{month_num}" if year and month_num != "00" else ""
            if obs:
                records.append(_record("foreign_flows", "INDIA", obs, obs, row, "fpi_monthly"))
        elif name in ("forex", "bond_yield"):
            obs = str(row.get("Date") or "")
            if obs:
                records.append(_record("macro_daily", "INDIA", obs, name + ":" + obs, row, name))
        elif name == "rbi_policy":
            obs = str(row.get("Date") or "")
            if obs:
                records.append(_record("macro_policy", "INDIA", obs, obs, row, "rbi_policy"))
        elif name == "cpi":
            obs = str(row.get("Date") or "")
            if obs:
                records.append(_record("macro_inflation", "INDIA", obs, obs, row, "cpi"))
        elif name == "index_catalog":
            symbol = str(row.get("Symbol") or "").upper()
            if symbol:
                records.append(_record("index_catalog", symbol, "", symbol, row, "index_catalog"))
    return records


async def _fetch_csv(client, name, path):
    url = f"{BASE}/{path}"
    response = await client.get(url, headers={"User-Agent": "ORBIT-private-research/1.0"})
    response.raise_for_status()
    text = response.text
    if "<html" in text[:500].lower() or text.lstrip().startswith("<!DOCTYPE"):
        raise ValueError("Expected CSV but received HTML.")
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise ValueError("CSV was empty or did not contain a header and data rows.")
    return name, url, rows


async def sync_public_archive(force=False, max_age_hours=12):
    """Fetch small reference/context CSVs; skip repeat download inside the freshness window."""
    sync_key = "indian_market_archive"
    previous = db.get_sync_state(sync_key)
    if previous and not force:
        try:
            last = datetime.fromisoformat(previous["last_sync_at"])
            age_hours = (datetime.now(timezone.utc) - last).total_seconds() / 3600
            if age_hours < max_age_hours and previous["status"] in ("success", "partial"):
                return {"status": "fresh_cache", "last_sync_at": previous["last_sync_at"],
                        "summary": previous["summary"], "records_written": 0}
        except (KeyError, TypeError, ValueError):
            pass

    errors, totals, source_urls = [], {}, {}
    writes = []
    async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
        semaphore = asyncio.Semaphore(4)

        async def bounded_csv(name, path):
            async with semaphore:
                return await _fetch_csv(client, name, path)

        async def bounded_index(symbol):
            async with semaphore:
                path = f"data/INDICES/{symbol}.parquet"
                url = f"{BASE}/{path}"
                response = await client.get(url, headers={"User-Agent": "ORBIT-private-research/1.0"})
                response.raise_for_status()
                return symbol, url, response.content

        tasks = [bounded_csv(name, path) for name, path in ARCHIVE_FILES.items()]
        tasks.extend(bounded_index(symbol) for symbol in ARCHIVE_INDEX_FILES)
        results = await asyncio.gather(*tasks, return_exceptions=True)

    for name, result in zip(ARCHIVE_FILES, results[:len(ARCHIVE_FILES)]):
        if isinstance(result, Exception):
            errors.append({"dataset": name, "error": type(result).__name__, "detail": str(result)[:240]})
            continue
        _, url, rows = result
        transformed = transform_archive_csv(name, rows)
        source_urls[name] = url
        writes.extend(transformed)
        totals[name] = len(transformed)

    for symbol, result in zip(ARCHIVE_INDEX_FILES, results[len(ARCHIVE_FILES):]):
        if isinstance(result, Exception):
            errors.append({"dataset": "index_daily:" + symbol, "error": type(result).__name__, "detail": str(result)[:240]})
            continue
        _, url, raw_bytes = result
        try:
            frame = await asyncio.to_thread(pd.read_parquet, io.BytesIO(raw_bytes))
            index_rows = []
            for idx, row in frame.iterrows():
                try:
                    obs = str(pd.Timestamp(idx).date())
                except Exception:
                    continue
                payload = {"symbol": symbol, "session_date": obs}
                for source_key, target_key in (("Open","open"),("High","high"),("Low","low"),
                                                ("Close","close"),("Adj Close","adj_close"),("Volume","volume")):
                    value = row.get(source_key)
                    try:
                        payload[target_key] = float(value) if pd.notna(value) else None
                    except (TypeError, ValueError):
                        payload[target_key] = None
                if payload["close"] is None or payload["close"] <= 0:
                    continue
                index_rows.append(_record("index_daily", symbol, obs, obs, payload, "yahoo_derived_index_prices"))
            writes.extend(index_rows)
            source_urls["index_daily:" + symbol] = url
            totals["index_daily:" + symbol] = len(index_rows)
        except Exception as exc:
            errors.append({"dataset": "index_daily:" + symbol, "error": type(exc).__name__, "detail": str(exc)[:240]})

    saved = db.save_records(writes)
    state = "success" if not errors else ("partial" if saved else "failed")
    summary = {"records_by_input": totals, "errors": errors, "source_urls": source_urls,
               "licence_reference": LICENSE_URL, "records_written": saved}
    db.set_sync_state(sync_key, state, summary)
    return {"status": state, **summary}

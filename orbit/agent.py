"""No-cost retrieval agent: source routing, fallback, reconciliation and audited storage."""
import asyncio
import hashlib
import json
from datetime import date, datetime, timedelta, timezone

from . import db
from .quality import validate_rows, reconcile
from .sources import (
    tej_bundle, yahoo_bundle, github_archive_bars, github_directory_lookup, world_bank_macro,
    normalize_tej_actions, TEJ_TERMS, YAHOO_TERMS, GITHUB_TERMS,
)


def _stable_key(payload):
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def record(dataset, symbol, obs_date, source, group, payload, status="unchecked",
           flags=None, licence="", record_key=None):
    return {
        "dataset": dataset, "symbol": symbol or "", "observation_date": obs_date or "",
        "record_key": str(record_key or obs_date or _stable_key(payload)),
        "source": source, "source_group": group, "payload": payload,
        "quality_status": status, "quality_flags": flags or [], "licence_reference": licence,
    }


class RetrievalAgent:
    async def acquire(self, symbols, exchange="nse", lookback_days=1825, datasets=None, persist=True):
        datasets = set(datasets or ["market_daily", "financials", "events", "instruments"])
        allowed = {"market_daily", "financials", "events", "instruments", "macro_context"}
        unknown = datasets - allowed
        if unknown:
            raise ValueError("Unsupported acquisition dataset(s): " + ", ".join(sorted(unknown)))

        today = date.today()
        start = today - timedelta(days=max(30, min(int(lookback_days), 3650)))
        end = today + timedelta(days=1)
        summaries, writes = [], []
        started = datetime.now(timezone.utc).isoformat()
        need_market = "market_daily" in datasets
        need_events = "events" in datasets
        need_financials = "financials" in datasets
        need_instruments = "instruments" in datasets

        for symbol in symbols:
            symbol = symbol.strip().upper()
            if not symbol:
                continue
            tasks = []
            use_tej = need_market or need_events
            if use_tej:
                tasks.append(tej_bundle(symbol, exchange, start.isoformat(), end.isoformat(), need_events))
            else:
                tasks.append(asyncio.sleep(0, result=None))
            tasks.append(yahoo_bundle(
                symbol, exchange, start.isoformat(), end.isoformat(),
                include_market=need_market, include_financials=need_financials,
                include_events=need_events, include_instrument=need_instruments,
            ))
            results = await asyncio.gather(*tasks, return_exceptions=True)
            tej_result, yahoo_result = results
            tej_data = tej_result if not isinstance(tej_result, Exception) else None
            yahoo_data = yahoo_result if not isinstance(yahoo_result, Exception) else None
            tej_prices = tej_data[0] if tej_data else []
            tej_actions = tej_data[1] if tej_data else []
            yahoo_prices = yahoo_data[0] if yahoo_data else []

            tej_valid, tej_invalid = validate_rows(tej_prices, symbol, "tejhq") if need_market else ([], [])
            yahoo_valid, yahoo_invalid = validate_rows(yahoo_prices, symbol, "yahoo") if need_market else ([], [])

            github_rows = []
            if need_market and not tej_valid and not yahoo_valid:
                try:
                    github_rows = await github_archive_bars(symbol, exchange)
                except Exception as exc:
                    summaries.append({"symbol": symbol, "source": "github_archive",
                                      "status": "unavailable", "error": type(exc).__name__})
            github_valid, github_invalid = validate_rows(github_rows, symbol, "github_yahoo_mirror")

            if tej_valid and yahoo_valid:
                consensus, status_map = reconcile(tej_valid, yahoo_valid)
            else:
                fallback = tej_valid or yahoo_valid or github_valid
                name = "tejhq" if tej_valid else ("yahoo" if yahoo_valid else "github_yahoo_mirror")
                consensus = [
                    (dict(row, verification_sources=[name]), "single_source",
                     ["only_one_independent_source_returned_valid_bars"])
                    for row in fallback
                ]
                status_map = {
                    name: {row["session_date"]: ("single_source", ["only_one_independent_source_returned_valid_bars"])
                           for row in fallback}
                }

            if need_market and persist:
                # Remove old consensus in the refreshed date window before writing:
                # a date that now conflicts must not remain as a stale previously-verified bar.
                # persist=False (live preview) must NEVER delete Neon rows.
                db.delete_records("market_daily", symbol, "ORBIT_CONSENSUS",
                                  start.isoformat(), end.isoformat())
                provider_sets = [
                    ("tejhq", tej_valid, tej_invalid, TEJ_TERMS, "tejhq_end_of_day"),
                    ("yahoo", yahoo_valid, yahoo_invalid, YAHOO_TERMS, "yahoo_finance"),
                    ("github_yahoo_mirror", github_valid, github_invalid, GITHUB_TERMS, "yahoo_finance"),
                ]
                for source_name, rows, invalid, licence, group in provider_sets:
                    states = status_map.get(source_name, {})
                    for row in rows:
                        state, flags = states.get(row["session_date"], ("single_source", ["no_independent_comparison"]))
                        writes.append(record("market_daily", symbol, row["session_date"], source_name,
                                              group, row, state, flags, licence))
                    for item in invalid:
                        raw = item["raw"] if isinstance(item["raw"], dict) else {"value": str(item["raw"])}
                        obs = str(raw.get("date") or raw.get("session_date") or "")[:10]
                        writes.append(record("market_daily", symbol, obs,
                                              source_name + "_quarantine", group, raw,
                                              "invalid", item["flags"], licence,
                                              record_key=(obs + ":" + _stable_key(raw))))

                # Merge Yahoo adjusted close into a price-confirmed Tej row only as
                # a separately attributed field. Tej adjusted prices, when the free
                # key is configured, take precedence.
                yahoo_by_date = {r["session_date"]: r for r in yahoo_valid}
                tej_by_date = {r["session_date"]: r for r in tej_valid}
                for row, state, flags in consensus:
                    date_key = row["session_date"]
                    if row.get("adj_close") is None:
                        alternate = yahoo_by_date.get(date_key, {})
                        if alternate.get("adj_close") is not None:
                            row["adj_close"] = alternate["adj_close"]
                            row["adj_close_source"] = "yahoo"
                    if row.get("adj_close") is None:
                        row["adj_close"] = row.get("close")
                        row["adjustment_basis"] = "unadjusted_close_no_free_adjusted_input"
                    else:
                        row.setdefault("adjustment_basis", "source_adjusted_close")
                    writes.append(record("market_daily", symbol, date_key, "ORBIT_CONSENSUS",
                                          "consensus", row, state, flags,
                                          "Derived from permitted personal-research source inputs; see source records."))

            if tej_data and need_events:
                for event in normalize_tej_actions(symbol, tej_actions):
                    writes.append(record("events", symbol, event["event_date"], "tejhq",
                                         "tejhq_end_of_day", event, "source_returned", [], TEJ_TERMS,
                                         record_key=_stable_key(event)))
            # GitHub library (Data Server): security directory enrichment for ANY ticker.
            gh_dir = {}
            if need_instruments:
                try:
                    gh_dir = await github_directory_lookup(symbol, exchange) or {}
                except Exception:
                    gh_dir = {}
                if gh_dir:
                    writes.append(record("instruments", symbol, "", "github_indian_market_archive",
                        "community_assembled_personal_research", gh_dir, "archive_single_source",
                        ["community_assembled_dataset", "personal_noncommercial_research_licence"],
                        GITHUB_TERMS, record_key=exchange.upper() + ":" + symbol + ":github_dir"))
            if yahoo_data:
                _, financials, events, instrument = yahoo_data
                if isinstance(instrument, dict) and gh_dir:
                    # Merge GitHub directory facts into Yahoo instrument (analysis step before send to ORBIT).
                    for _k in ("company_name", "isin", "series", "face_value"):
                        if not instrument.get(_k) and gh_dir.get(_k):
                            instrument[_k] = gh_dir.get(_k)
                    if not instrument.get("sector") and gh_dir.get("sector"):
                        instrument["sector"] = gh_dir.get("sector")
                    instrument["github_directory_source"] = gh_dir.get("source")
                if need_financials:
                    for item in financials:
                        writes.append(record("financials", symbol, item["period_end"], "yahoo",
                            "yahoo_finance", item, "single_source",
                            ["aggregated_vendor_data_check_against_company_filings"], YAHOO_TERMS))
                if need_events:
                    for event in events:
                        writes.append(record("events", symbol, event["event_date"], "yahoo",
                            "yahoo_finance", event, "single_source", [], YAHOO_TERMS,
                            record_key=_stable_key(event)))
                if need_instruments and instrument:
                    writes.append(record("instruments", symbol, "", "yahoo", "yahoo_finance",
                        instrument, "single_source", [], YAHOO_TERMS,
                        record_key=instrument.get("exchange", "") + ":" + symbol))
            elif need_instruments:
                writes.append(record("instruments", symbol, "", "manual_symbol", "local",
                    {"symbol": symbol, "exchange": exchange.upper()}, "symbol_only",
                    ["company_metadata_not_available"], record_key=exchange.upper() + ":" + symbol))

            summaries.append({
                "symbol": symbol,
                "tejhq_rows": len(tej_valid), "yahoo_rows": len(yahoo_valid),
                "github_archive_rows": len(github_valid), "consensus_rows": len(consensus),
                "conflict_dates": sum(1 for state, _ in status_map.get("tejhq", {}).values() if state == "conflict"),
                "invalid_tejhq_rows": len(tej_invalid), "invalid_yahoo_rows": len(yahoo_invalid),
                "fundamental_periods": len(yahoo_data[1]) if yahoo_data and need_financials else 0,
                "tejhq_actions": len(normalize_tej_actions(symbol, tej_actions)) if tej_data and need_events else 0,
                "source_errors": [
                    {"source": "tejhq", "error": type(tej_result).__name__} if isinstance(tej_result, Exception) else None,
                    {"source": "yahoo", "error": type(yahoo_result).__name__} if isinstance(yahoo_result, Exception) else None,
                ],
            })

        # Shared country-level macro observations are fetched once per acquisition,
        # not once for every stock symbol.
        if "macro_context" in datasets:
            try:
                macro = await world_bank_macro()
                for row in macro:
                    obs = str(row["year"])
                    writes.append(record("macro_context", "INDIA", obs, "world_bank",
                        "world_bank_wdi", row, "source_returned", [],
                        "World Bank open data; check indicator-specific notices.",
                        record_key=str(row["indicator_code"]) + ":" + obs))
            except Exception as exc:
                summaries.append({"dataset": "macro_context", "status": "unavailable",
                                  "error": type(exc).__name__})

        # Return structured analysis to ORBIT (for Fundamentals display).
        # persist=False = live preview only, nothing written to Neon.
        saved = db.save_records(writes) if persist else 0
        if persist:
            db.save_run(started, symbols, {"symbols": summaries, "records_written": saved,
                                          "datasets_requested": sorted(datasets)})
        structured = {}
        for _w in writes:
            if _w.get("dataset") == "financials":
                structured.setdefault(_w["symbol"], []).append(_w["payload"])
        return {"started_at": started, "symbols": summaries, "records_written": saved,
                "persisted": bool(persist),
                "structured_financials": structured,
                "datasets_requested": sorted(datasets)}

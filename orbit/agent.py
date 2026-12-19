"""No-cost retrieval agent: source routing, schema fallback and independent reconciliation."""
import asyncio
from datetime import date, datetime, timedelta, timezone
from . import db
from .quality import validate_rows, reconcile
from .sources import (
    tej_bundle, yahoo_bundle, github_archive_bars, world_bank_macro,
    normalize_tej_actions, TEJ_TERMS, YAHOO_TERMS, GITHUB_TERMS,
)


def record(dataset, symbol, obs_date, source, group, payload, status="unchecked", flags=None, licence=""):
    return {
        "dataset": dataset, "symbol": symbol or "", "observation_date": obs_date or "",
        "source": source, "source_group": group, "payload": payload,
        "quality_status": status, "quality_flags": flags or [], "licence_reference": licence,
    }


class RetrievalAgent:
    async def acquire(self, symbols, exchange="nse", lookback_days=1825, datasets=None):
        datasets = set(datasets or ["market_daily", "financials", "events", "instruments", "macro_context"])
        today = date.today()
        start = today - timedelta(days=max(30, min(int(lookback_days), 3650)))
        end = today + timedelta(days=1)
        summaries, writes = [], []
        started = datetime.now(timezone.utc).isoformat()

        for symbol in symbols:
            symbol = symbol.strip().upper()
            if not symbol:
                continue
            # TejHQ and Yahoo are independent acquisition paths. An error in one does not abort the other.
            results = await asyncio.gather(
                tej_bundle(symbol, exchange, start.isoformat(), end.isoformat()),
                yahoo_bundle(symbol, exchange, start.isoformat(), end.isoformat()),
                return_exceptions=True,
            )
            tej_data = results[0] if not isinstance(results[0], Exception) else None
            yahoo_data = results[1] if not isinstance(results[1], Exception) else None
            tej_prices = tej_data[0] if tej_data else []
            tej_actions = tej_data[1] if tej_data else []
            tej_delivery = tej_data[2] if tej_data and len(tej_data) > 2 else []
            if tej_delivery:
                by_date = {str(r.get("date") or r.get("session_date"))[:10]: r for r in tej_delivery}
                for row in tej_prices:
                    d = str(row.get("date") or row.get("session_date"))[:10]
                    extra = by_date.get(d, {})
                    row["delivery_quantity"] = extra.get("delivery_qty", extra.get("delivery_quantity"))
                    row["delivery_pct"] = extra.get("delivery_pct")
            yahoo_prices = yahoo_data[0] if yahoo_data else []

            tej_valid, tej_invalid = validate_rows(tej_prices, symbol, "tejhq")
            yahoo_valid, yahoo_invalid = validate_rows(yahoo_prices, symbol, "yahoo")
            github_rows = []
            # This GitHub archive mirrors yfinance; it is a recovery cache, never an independent verification vote.
            if not tej_valid and not yahoo_valid and "market_daily" in datasets:
                try:
                    github_rows = await github_archive_bars(symbol, exchange)
                except Exception as exc:
                    summaries.append({"symbol": symbol, "source": "github_archive", "status": "unavailable",
                                      "error": type(exc).__name__})
            github_valid, github_invalid = validate_rows(github_rows, symbol, "github_yahoo_mirror")

            if tej_valid and yahoo_valid:
                consensus, status_map = reconcile(tej_valid, yahoo_valid)
            else:
                fallback = tej_valid or yahoo_valid or github_valid
                name = "tejhq" if tej_valid else ("yahoo" if yahoo_valid else "github_yahoo_mirror")
                consensus = [(dict(r, verification_sources=[name]), "single_source",
                              ["only_one_independent_source_returned_valid_bars"]) for r in fallback]
                status_map = {name: {r["session_date"]: ("single_source", ["only_one_independent_source_returned_valid_bars"])
                                     for r in fallback}}

            if "market_daily" in datasets:
                for src, rows, invalid, licence, group in [
                    ("tejhq", tej_valid, tej_invalid, TEJ_TERMS, "exchange_bhavcopy_pipeline"),
                    ("yahoo", yahoo_valid, yahoo_invalid, YAHOO_TERMS, "yahoo_finance"),
                    ("github_yahoo_mirror", github_valid, github_invalid, GITHUB_TERMS, "yahoo_finance"),
                ]:
                    states = status_map.get(src, {})
                    for row in rows:
                        state, flags = states.get(row["session_date"], ("single_source", ["no_independent_comparison"]))
                        writes.append(record("market_daily", symbol, row["session_date"], src, group, row, state, flags, licence))
                    for item in invalid:
                        raw = item["raw"] if isinstance(item["raw"], dict) else {"value": str(item["raw"])}
                        obs = str(raw.get("date") or raw.get("session_date") or "")[:10]
                        writes.append(record("market_daily", symbol, obs, src+"_quarantine", group, raw, "invalid", item["flags"], licence))
                for row, state, flags in consensus:
                    writes.append(record("market_daily", symbol, row["session_date"], "ORBIT_CONSENSUS",
                                          "consensus", row, state, flags,
                                          "Derived from permitted personal-research source inputs; see source records."))

            if tej_data and "events" in datasets:
                for event in normalize_tej_actions(symbol, tej_actions):
                    writes.append(record("events", symbol, event["event_date"], "tejhq",
                                         "exchange_bhavcopy_pipeline", event, "source_returned", [], TEJ_TERMS))
            if yahoo_data:
                _, financials, events, instrument = yahoo_data
                if "financials" in datasets:
                    for item in financials:
                        writes.append(record("financials", symbol, item["period_end"], "yahoo",
                            "yahoo_finance", item, "single_source",
                            ["aggregated_vendor_data_check_against_company_filings"], YAHOO_TERMS))
                if "events" in datasets:
                    for event in events:
                        writes.append(record("events", symbol, event["event_date"], "yahoo",
                            "yahoo_finance", event, "single_source", [], YAHOO_TERMS))
                if "instruments" in datasets:
                    writes.append(record("instruments", symbol, "", "yahoo", "yahoo_finance",
                        instrument, "single_source", [], YAHOO_TERMS))
            elif "instruments" in datasets:
                writes.append(record("instruments", symbol, "", "manual_symbol", "local",
                    {"symbol": symbol, "exchange": exchange.upper()}, "symbol_only",
                    ["company_metadata_not_available"]))

            summaries.append({
                "symbol": symbol, "tejhq_rows": len(tej_valid), "yahoo_rows": len(yahoo_valid),
                "github_archive_rows": len(github_valid), "consensus_rows": len(consensus),
                "conflict_dates": sum(1 for state, _ in status_map.get("tejhq", {}).values() if state == "conflict"),
                "invalid_tejhq_rows": len(tej_invalid), "invalid_yahoo_rows": len(yahoo_invalid),
                "fundamental_periods": len(yahoo_data[1]) if yahoo_data and "financials" in datasets else 0,
                "tejhq_actions": len(normalize_tej_actions(symbol, tej_actions)) if tej_data else 0,
                "source_errors": [
                    {"source": "tejhq", "error": type(results[0]).__name__} if isinstance(results[0], Exception) else None,
                    {"source": "yahoo", "error": type(results[1]).__name__} if isinstance(results[1], Exception) else None,
                ],
            })

        if "macro_context" in datasets:
            try:
                macro = await world_bank_macro()
                for row in macro:
                    writes.append(record("macro_context", "INDIA", str(row["year"]), "world_bank",
                        "world_bank_wdi", row, "source_returned", [],
                        "World Bank open data; check indicator-specific notices."))
            except Exception as exc:
                summaries.append({"dataset": "macro_context", "status": "unavailable", "error": type(exc).__name__})

        saved = db.save_records(writes)
        db.save_run(started, symbols, {"symbols": summaries, "records_written": saved})
        return {"started_at": started, "symbols": summaries, "records_written": saved}

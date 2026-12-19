"""Validated normalisation for user-provided or licensed data records."""
from datetime import date, datetime, timezone
from typing import Any
from pydantic import ValidationError
from .models import (
    DataEnvelope, Dataset, DataStatus, Provenance, Instrument, DailyBar,
    FinancialPeriod, OwnershipSnapshot, CorporateEvent, DerivedMetric, MacroObservation,
)

MODEL_BY_DATASET = {
    Dataset.INSTRUMENTS: Instrument,
    Dataset.MARKET_DAILY: DailyBar,
    Dataset.FINANCIALS: FinancialPeriod,
    Dataset.OWNERSHIP: OwnershipSnapshot,
    Dataset.EVENTS: CorporateEvent,
    Dataset.DERIVED: DerivedMetric,
    Dataset.MACRO_CONTEXT: MacroObservation,
}


def import_records(dataset: Dataset, records: list[dict[str, Any]], source: str, source_url: str | None = None):
    if not records:
        raise ValueError("At least one record is required.")
    model = MODEL_BY_DATASET[dataset]
    validated = []
    try:
        for row in records:
            item = model.model_validate(row)
            validated.append(item.model_dump(mode="json"))
    except ValidationError as exc:
        raise ValueError("Record validation failed: " + str(exc.errors(include_url=False)[:5]))

    grouped = {}
    for row in validated:
        symbol = str(row.get("symbol", "")).upper() or None
        grouped.setdefault(symbol, []).append(row)

    envelopes = []
    for symbol, items in grouped.items():
        if dataset == Dataset.MACRO_CONTEXT:
            latest = max(
                (date(int(row["year"]), 12, 31) for row in items if row.get("year") is not None),
                default=None,
            )
        else:
            date_key = {
                "instruments": None,
                "market_daily": "session_date",
                "financials": "period_end",
                "ownership": "quarter_end",
                "events": "event_date",
                "derived": "as_of",
            }[dataset.value]
            latest = max(
                (date.fromisoformat(row[date_key][:10]) for row in items if date_key and row.get(date_key)),
                default=None,
            )
        envelopes.append(DataEnvelope(
            dataset=dataset,
            symbol=symbol,
            as_of=latest,
            status=DataStatus.AVAILABLE,
            records=items,
            provenance=[Provenance(
                source=source,
                source_url=source_url,
                retrieved_at=datetime.now(timezone.utc),
                permitted_use="as_attested_by_uploader",
            )],
        ))
    return envelopes

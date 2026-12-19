"""Validated JSON/CSV-style record ingestion for user-provided or licensed data."""
from datetime import date, datetime, timezone
from typing import Any
from .models import DataEnvelope, Dataset, DataStatus, Provenance

REQUIRED_KEYS={
 "instruments":{"symbol"},
 "market_daily":{"symbol","session_date"},
 "financials":{"symbol","period_end"},
 "ownership":{"symbol","quarter_end"},
 "events":{"symbol","event_type","title"},
 "derived":{"symbol","metric","as_of","value"}
}
def import_records(dataset: Dataset, records: list[dict[str,Any]], source: str, source_url: str|None=None):
    if not records: raise ValueError("At least one record is required.")
    required=REQUIRED_KEYS[dataset]
    missing=sorted(required-set(records[0]))
    if missing: raise ValueError("Missing required fields: "+", ".join(missing))
    # Normalise dates without inventing values; reject malformed date fields.
    date_fields={"session_date","period_end","quarter_end","event_date","as_of"}
    for row in records:
      for key in date_fields:
        if row.get(key):
          if isinstance(row[key],date): continue
          try: date.fromisoformat(str(row[key])[:10])
          except ValueError: raise ValueError(f"Invalid ISO date in {key}: {row[key]}")
    return [DataEnvelope(dataset=dataset,symbol=str(records[0].get("symbol","")).upper() or None,
      status=DataStatus.AVAILABLE,records=records,
      provenance=[Provenance(source=source,source_url=source_url,
       retrieved_at=datetime.now(timezone.utc),permitted_use="as_attested_by_uploader")])]

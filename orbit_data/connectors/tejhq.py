"""TejHQ daily EOD connector for a single-user private ORBIT deployment.

TejHQ's published terms describe personal use only for the free/key tiers.
This connector therefore remains disabled unless ORBIT_PRIVATE_PERSONAL_MODE=true.
Do not enable it on a multi-user instance or expose its raw data to other users.
"""
import os
from datetime import date, datetime, timedelta, timezone

import httpx

from ..models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy


class TejHQDailyConnector:
    BASE = "https://api.tejhq.dev"

    def __init__(self):
        self.api_key = os.getenv("TEJHQ_API_KEY", "").strip()
        private_mode = os.getenv("ORBIT_PRIVATE_PERSONAL_MODE", "false").lower() == "true"
        self.policy = SourcePolicy(
            source_id="tejhq_personal_daily_eod",
            datasets=frozenset({Dataset.MARKET_DAILY}),
            authorised=private_mode,
            may_store=private_mode,
            may_derive=private_mode,
            may_display_to_tenant=private_mode,
            may_redistribute=False,
            notes=(
                "Personal-use source only. Enabled solely for a single-user private ORBIT "
                "deployment; never expose source rows to other users."
            ),
        )

    @staticmethod
    def _rows(payload):
        if isinstance(payload, dict):
            rows = payload.get("data", payload.get("records", []))
        else:
            rows = payload
        return rows if isinstance(rows, list) else []

    @staticmethod
    def _int_or_none(value):
        if value in (None, ""):
            return None
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _float_or_none(value):
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def normalize_rows(cls, symbol: str, rows: list[dict], delivery_rows: list[dict] | None = None):
        delivery_by_date = {}
        for item in delivery_rows or []:
            session = item.get("date") or item.get("session_date")
            if session:
                delivery_by_date[str(session)] = item

        normalized = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            session = item.get("date") or item.get("session_date")
            if not session:
                continue
            delivery = delivery_by_date.get(str(session), {})
            normalized.append({
                "symbol": symbol,
                "session_date": str(session)[:10],
                "open": cls._float_or_none(item.get("open")),
                "high": cls._float_or_none(item.get("high")),
                "low": cls._float_or_none(item.get("low")),
                "close": cls._float_or_none(item.get("close")),
                "volume": cls._int_or_none(item.get("volume")),
                "traded_value": cls._float_or_none(
                    item.get("turnover", item.get("traded_value", item.get("value")))
                ),
                "delivery_quantity": cls._int_or_none(
                    delivery.get("delivery_qty", delivery.get("delivery_quantity",
                    delivery.get("deliverable_qty", item.get("delivery_qty"))))
                ),
                "delivery_pct": cls._float_or_none(
                    delivery.get("delivery_pct", item.get("delivery_pct"))
                ),
            })
        normalized.sort(key=lambda row: row["session_date"])
        return normalized

    async def acquire(self, request: AcquisitionRequest, dataset: Dataset) -> list[DataEnvelope]:
        if dataset != Dataset.MARKET_DAILY or not self.policy.authorised:
            return []

        today = date.today()
        start = today - timedelta(days=request.lookback_days)
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        output = []
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            for symbol in request.symbols:
                url = f"{self.BASE}/v1/ohlcv/nse/{symbol}"
                try:
                    response = await client.get(
                        url,
                        params={"from": start.isoformat(), "to": today.isoformat()},
                    )
                    response.raise_for_status()
                    price_rows = self._rows(response.json())
                    delivery_rows = []
                    delivery_warning = None
                    if self.api_key:
                        delivery_response = await client.get(
                            f"{self.BASE}/v1/delivery/nse/{symbol}",
                            params={"from": start.isoformat(), "to": today.isoformat()},
                            headers=headers,
                        )
                        if delivery_response.is_success:
                            delivery_rows = self._rows(delivery_response.json())
                        else:
                            delivery_warning = (
                                "Daily OHLCV was acquired, but the optional delivery endpoint "
                                f"returned HTTP {delivery_response.status_code}."
                            )
                    records = self.normalize_rows(symbol, price_rows, delivery_rows)
                    warnings = []
                    if not self.api_key:
                        warnings.append(
                            "OHLCV only: configure a free TejHQ API key to request delivery quantity and percentage."
                        )
                    if delivery_warning:
                        warnings.append(delivery_warning)
                    if not records:
                        warnings.append("TejHQ returned no daily bars for this symbol and date range.")
                    output.append(DataEnvelope(
                        dataset=dataset,
                        symbol=symbol,
                        status=DataStatus.AVAILABLE if records else DataStatus.UNAVAILABLE,
                        records=records,
                        warnings=warnings,
                        as_of=date.fromisoformat(records[-1]["session_date"]) if records else None,
                        provenance=[Provenance(
                            source="TejHQ daily EOD API",
                            source_url=url,
                            retrieved_at=datetime.now(timezone.utc),
                            licence_reference="TejHQ personal-use data terms (updated 2026-11-26); exchange terms apply independently",
                            permitted_use="single_user_private_research_only",
                        )],
                    ))
                except (httpx.HTTPError, ValueError) as exc:
                    output.append(DataEnvelope(
                        dataset=dataset,
                        symbol=symbol,
                        status=DataStatus.UNAVAILABLE,
                        warnings=[f"TejHQ daily retrieval failed ({type(exc).__name__})."],
                        provenance=[Provenance(
                            source="TejHQ daily EOD API",
                            source_url=url,
                            retrieved_at=datetime.now(timezone.utc),
                            licence_reference="TejHQ personal-use data terms; exchange terms apply independently",
                            permitted_use="single_user_private_research_only",
                        )],
                    ))
        return output

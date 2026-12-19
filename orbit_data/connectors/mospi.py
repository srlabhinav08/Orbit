"""MoSPI official CPI API connector for macroeconomic research context.

The API requires an access token. Configure MOSPI_ACCESS_TOKEN and explicitly
confirm the rights flags before enabling storage/display in a multi-tenant app.
"""
import os
from datetime import datetime, timezone

import httpx

from ..models import DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy


class MospiCPIConnector:
    BASE = "https://api.mospi.gov.in"
    ENDPOINT = "/api/cpi/getCPIIndex"
    PAGE_SIZE = 1000
    MAX_PAGES = 20

    def __init__(self):
        self.token = os.getenv("MOSPI_ACCESS_TOKEN", "").strip()
        enabled = os.getenv("MOSPI_ENABLED", "").lower() == "true" and bool(self.token)
        store = enabled and os.getenv("MOSPI_STORAGE_ALLOWED", "").lower() == "true"
        derive = store and os.getenv("MOSPI_DERIVED_ALLOWED", "").lower() == "true"
        display = store and os.getenv("MOSPI_TENANT_DISPLAY_ALLOWED", "").lower() == "true"
        self.policy = SourcePolicy(
            "mospi_cpi",
            frozenset({Dataset.MACRO_CONTEXT}),
            enabled,
            store,
            derive,
            display,
            False,
            "Official MoSPI CPI macro context. Enable only after confirming API terms for storage, derived use and tenant display.",
        )

    def _params(self, year: str, page: int) -> dict[str, str | int]:
        return {
            "base_year": os.getenv("MOSPI_CPI_BASE_YEAR", "2012"),
            "series": os.getenv("MOSPI_CPI_SERIES", "Current"),
            "year": year,
            "state_code": os.getenv("MOSPI_CPI_STATE_CODE", "99"),
            "Format": "JSON",
            "limit": self.PAGE_SIZE,
            "page": page,
        }

    async def acquire(self, request, dataset):
        if not (self.policy.authorised and self.policy.may_store and self.policy.may_display_to_tenant):
            return []

        year = os.getenv("MOSPI_CPI_YEAR", "").strip()
        if not year:
            return []

        all_rows = []
        source_url = self.BASE + self.ENDPOINT
        async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
            for page in range(1, self.MAX_PAGES + 1):
                response = await client.get(
                    source_url,
                    params=self._params(year, page),
                    headers={"Authorization": f"Bearer {self.token}"},
                )
                response.raise_for_status()
                payload = response.json()
                rows = payload if isinstance(payload, list) else payload.get("data", payload.get("records", []))
                if not isinstance(rows, list):
                    raise ValueError("MoSPI CPI response did not contain a records list.")
                all_rows.extend(rows)
                if len(rows) < self.PAGE_SIZE:
                    break

        warnings = [
            "Macro CPI context only; it is not a stock price, company fundamental, or security-level dataset.",
            "Source data is retained/displayed only under the configured and verified MoSPI permissions.",
        ]
        if len(all_rows) >= self.PAGE_SIZE * self.MAX_PAGES:
            warnings.append(f"Retrieval stopped at the safety cap of {self.MAX_PAGES} pages.")

        return [
            DataEnvelope(
                dataset=dataset,
                status=DataStatus.AVAILABLE if all_rows else DataStatus.PARTIAL,
                symbol=None,
                records=all_rows,
                warnings=warnings,
                provenance=[
                    Provenance(
                        source="Ministry of Statistics and Programme Implementation (MoSPI) CPI API",
                        source_url=source_url,
                        retrieved_at=datetime.now(timezone.utc),
                        permitted_use="subject_to_configured_and_verified_MoSPI_API_terms",
                    )
                ],
            )
        ]

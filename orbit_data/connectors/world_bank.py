"""No-key World Bank World Development Indicators connector for India.

The source is the official World Bank Indicators API v2. The connector retrieves
country-level macro context only; it does not provide security-level market data.
World Bank Open Data is generally CC BY 4.0 unless a dataset/indicator notice says
otherwise. Attribution and any indicator-specific notices are retained.
"""
from datetime import date, datetime, timezone
import httpx

from ..models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy


class WorldBankMacroConnector:
    BASE = "https://api.worldbank.org/v2"
    COUNTRY = "IND"
    PAGE_SIZE = 100
    INDICATORS = (
        ("NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)"),
        ("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)"),
        ("NE.GDI.TOTL.ZS", "Gross capital formation (% of GDP)"),
        ("BN.CAB.XOKA.GD.ZS", "Current account balance (% of GDP)"),
        ("PA.NUS.FCRF", "Official exchange rate (LCU per US$, period average)"),
        ("NV.IND.MANF.ZS", "Manufacturing value added (% of GDP)"),
    )

    def __init__(self):
        self.policy = SourcePolicy(
            source_id="world_bank_wdi_india",
            datasets=frozenset({Dataset.MACRO_CONTEXT}),
            authorised=True,
            may_store=True,
            may_derive=True,
            may_display_to_tenant=True,
            may_redistribute=True,
            notes="Public World Bank WDI API; attribute World Bank and honour indicator-specific notices.",
        )

    @classmethod
    def parse_indicator_payload(cls, code: str, label: str, payload) -> list[dict]:
        if not isinstance(payload, list) or len(payload) < 2 or not isinstance(payload[1], list):
            return []
        output = []
        for item in payload[1]:
            if not isinstance(item, dict) or item.get("value") is None:
                continue
            try:
                value = float(item["value"])
                year = int(item["date"])
            except (TypeError, ValueError):
                continue
            country = item.get("country") or {}
            indicator = item.get("indicator") or {}
            output.append({
                "country_code": item.get("countryiso3code") or cls.COUNTRY,
                "country": country.get("value") or "India",
                "indicator_code": code,
                "indicator": indicator.get("value") or label,
                "year": year,
                "value": value,
                "unit": item.get("unit") or None,
                "decimal_places": item.get("decimal"),
            })
        return output

    async def acquire(self, request: AcquisitionRequest, dataset: Dataset) -> list[DataEnvelope]:
        if dataset != Dataset.MACRO_CONTEXT:
            return []
        current_year = datetime.now(timezone.utc).year
        years_back = max(10, min(25, (request.lookback_days + 364) // 365 + 9))
        start_year = current_year - years_back
        params = {
            "format": "json",
            "per_page": self.PAGE_SIZE,
            "date": f"{start_year}:{current_year}",
        }
        records: list[dict] = []
        warnings: list[str] = []
        successful_indicators = 0
        async with httpx.AsyncClient(timeout=25, follow_redirects=False) as client:
            for code, label in self.INDICATORS:
                url = f"{self.BASE}/country/{self.COUNTRY}/indicator/{code}"
                try:
                    response = await client.get(url, params=params)
                    response.raise_for_status()
                    parsed = self.parse_indicator_payload(code, label, response.json())
                    if parsed:
                        successful_indicators += 1
                        records.extend(parsed)
                except (httpx.HTTPError, ValueError):
                    warnings.append(f"World Bank indicator {code} could not be retrieved in this request.")

        if successful_indicators < len(self.INDICATORS):
            warnings.append(
                f"{successful_indicators} of {len(self.INDICATORS)} macro indicators returned observations."
            )
        if not records:
            return [DataEnvelope(
                dataset=dataset,
                status=DataStatus.UNAVAILABLE,
                warnings=warnings or ["World Bank API returned no non-null observations for the requested period."],
                provenance=[Provenance(
                    source="World Bank, World Development Indicators",
                    source_url=f"{self.BASE}/country/{self.COUNTRY}/indicator",
                    retrieved_at=datetime.now(timezone.utc),
                    licence_reference="World Bank Open Data default CC BY 4.0; check indicator-specific notices",
                    permitted_use="open_data_with_attribution_subject_to_indicator_specific_notices",
                )],
            )]

        newest_year = max(row["year"] for row in records)
        warnings.extend([
            "These are annual, country-level India macroeconomic indicators, not stock-specific data.",
            "World Bank series can be published with a lag; use the observation year, not retrieval date, when interpreting them.",
            "Attribution: World Bank, World Development Indicators. Check indicator-specific notices before redistribution.",
        ])
        return [DataEnvelope(
            dataset=dataset,
            status=DataStatus.AVAILABLE if successful_indicators == len(self.INDICATORS) else DataStatus.PARTIAL,
            symbol=None,
            as_of=date(newest_year, 12, 31),
            records=records,
            warnings=warnings,
            provenance=[Provenance(
                source="World Bank, World Development Indicators",
                source_url=f"{self.BASE}/country/{self.COUNTRY}/indicator",
                retrieved_at=datetime.now(timezone.utc),
                licence_reference="World Bank Open Data default CC BY 4.0; check indicator-specific notices",
                permitted_use="open_data_with_attribution_subject_to_indicator_specific_notices",
            )],
        )]

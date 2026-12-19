"""MoSPI CPI API connector for macro context (official API; account token optional)."""
import os
from datetime import datetime, timezone
import httpx
from ..models import DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy

class MospiCPIConnector:
    BASE="https://api.mospi.gov.in"
    def __init__(self):
        self.token=os.getenv("MOSPI_ACCESS_TOKEN","")
        self.enabled=os.getenv("MOSPI_ENABLED","").lower()=="true"
        # Macro series are attached as context, not misrepresented as company financials.
        self.policy=SourcePolicy("mospi_cpi",frozenset({Dataset.DERIVED}),self.enabled, self.enabled,
          self.enabled,self.enabled,False,"Official CPI API; configure access token for full result sets.")
    async def acquire(self, request, dataset):
        if not self.enabled: return []
        year=os.getenv("MOSPI_CPI_YEAR","")
        if not year: return []
        params={"Series":"Current_series_2012","Year":year,"Format":"JSON"}
        headers={"Authorization":f"Bearer {self.token}"} if self.token else {}
        async with httpx.AsyncClient(timeout=30) as client:
          response=await client.get(self.BASE+"/api/getCPIIndex",params=params,headers=headers)
          response.raise_for_status()
          payload=response.json()
        rows=payload if isinstance(payload,list) else payload.get("data",payload.get("records",[]))
        return [DataEnvelope(dataset=dataset,status=DataStatus.AVAILABLE if rows else DataStatus.PARTIAL,
          records=rows if isinstance(rows,list) else [{"response":payload}],
          provenance=[Provenance(source="MoSPI CPI API",source_url=str(response.url),
            retrieved_at=datetime.now(timezone.utc),permitted_use="subject_to_MoSPI_API_terms")],
          warnings=["Macro context series; not a substitute for stock-specific datasets."])]

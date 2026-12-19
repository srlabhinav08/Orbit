"""MoSPI CPI API connector for official macroeconomic context."""
import os
from datetime import datetime, timezone
import httpx
from ..models import DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy

class MospiCPIConnector:
    BASE="https://api.mospi.gov.in"
    def __init__(self):
        self.token=os.getenv("MOSPI_ACCESS_TOKEN","")
        enabled=os.getenv("MOSPI_ENABLED","").lower()=="true" and bool(self.token)
        store=enabled and os.getenv("MOSPI_STORAGE_ALLOWED","").lower()=="true"
        derive=store and os.getenv("MOSPI_DERIVED_ALLOWED","").lower()=="true"
        display=store and os.getenv("MOSPI_TENANT_DISPLAY_ALLOWED","").lower()=="true"
        self.policy=SourcePolicy("mospi_cpi",frozenset({Dataset.DERIVED}),enabled,store,
          derive,display,False,"Enable only after confirming MoSPI API terms for storage, derived use and tenant display.")
    async def acquire(self,request,dataset):
        if not self.policy.authorised or not self.policy.may_store or not self.policy.may_display_to_tenant: return []
        year=os.getenv("MOSPI_CPI_YEAR","")
        if not year: return []
        params={"Series":"Current_series_2012","Year":year,"Format":"JSON"}
        async with httpx.AsyncClient(timeout=30) as client:
          response=await client.get(self.BASE+"/api/getCPIIndex",params=params,
            headers={"Authorization":f"Bearer {self.token}"})
          response.raise_for_status()
          payload=response.json()
        rows=payload if isinstance(payload,list) else payload.get("data",payload.get("records",[]))
        return [DataEnvelope(dataset=dataset,status=DataStatus.AVAILABLE if rows else DataStatus.PARTIAL,
          records=rows if isinstance(rows,list) else [{"response":payload}],
          provenance=[Provenance(source="MoSPI CPI API",source_url=str(response.url),
            retrieved_at=datetime.now(timezone.utc),permitted_use="subject_to_confirmed_MoSPI_API_terms")],
          warnings=["Macro context; not a substitute for stock-specific datasets."])]

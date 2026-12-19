"""Generic allow-listed JSON API connector for contracted/licensed providers.

Configure ORBIT_FEED_URL and ORBIT_FEED_TOKEN only for an endpoint whose contract
permits storage, derived calculations and display to the requesting tenant.
The endpoint must return {records:[...]} or a list of records.
"""
import os
from datetime import datetime, timezone
import httpx
from ..models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus, Provenance
from ..registry import SourcePolicy

class ContractedJSONFeed:
    def __init__(self):
        self.url=os.getenv("ORBIT_FEED_URL","").rstrip("/")
        self.token=os.getenv("ORBIT_FEED_TOKEN","")
        enabled=os.getenv("ORBIT_FEED_AUTHORISED","").lower()=="true"
        flags=enabled and bool(self.url)
        self.policy=SourcePolicy(
          source_id="contracted_json_feed",
          datasets=frozenset(Dataset), authorised=flags, may_store=flags,
          may_derive=flags, may_display_to_tenant=flags,
          may_redistribute=False,
          notes="Must be covered by the provider agreement for tenant display and derived use."
        )

    async def acquire(self, request: AcquisitionRequest, dataset: Dataset) -> list[DataEnvelope]:
        if not self.policy.authorised: return []
        results=[]
        async with httpx.AsyncClient(timeout=30,follow_redirects=False) as client:
          for symbol in request.symbols:
            response=await client.get(self.url,params={"symbol":symbol,"dataset":dataset.value,
              "lookback_days":request.lookback_days,"frequency":"1d"},
              headers={"Authorization":f"Bearer {self.token}"} if self.token else {})
            response.raise_for_status()
            payload=response.json()
            records=payload.get("records",[]) if isinstance(payload,dict) else payload
            if not isinstance(records,list): raise ValueError("Provider response must contain a records array.")
            results.append(DataEnvelope(dataset=dataset,symbol=symbol,status=DataStatus.AVAILABLE if records else DataStatus.PARTIAL,
              records=records,provenance=[Provenance(source="contracted_json_feed",source_url=self.url,
              retrieved_at=datetime.now(timezone.utc),permitted_use="tenant_display_under_provider_contract")],
              warnings=[] if records else ["Provider returned no records."]))
        return results

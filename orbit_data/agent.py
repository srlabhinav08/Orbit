"""Retrieval agent: plans against approved connectors, fetches, persists, and reports gaps."""
from .models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus
from .planner import RetrievalPlanner
from .storage import save_envelopes

class RetrievalAgent:
    def __init__(self, registry):
        self.registry=registry
        self.planner=RetrievalPlanner(registry)

    async def run(self, request: AcquisitionRequest):
        plans=self.planner.plan(request)
        output=[]
        for plan in plans:
          if not plan.source_ids:
            output.append(DataEnvelope(dataset=plan.dataset,status=DataStatus.NOT_CONFIGURED,
              warnings=[plan.reason]))
            continue
          connectors=[c for c in self.registry.eligible(plan.dataset) if c.policy.source_id in plan.source_ids]
          success=False
          for connector in connectors:
            try:
              items=await connector.acquire(request,plan.dataset)
              if items:
                output.extend(items); success=True; break
            except Exception as exc:
              output.append(DataEnvelope(dataset=plan.dataset,status=DataStatus.PARTIAL,
                warnings=[f"{connector.policy.source_id} retrieval failed ({type(exc).__name__})."]))
          if not success and not any(x.dataset==plan.dataset for x in output):
            output.append(DataEnvelope(dataset=plan.dataset,status=DataStatus.UNAVAILABLE,
              warnings=["All eligible connectors returned no data."]))
        save_envelopes(request.tenant_id,output)
        return output

"""Agentic planner constrained to sources that pass the connector rights policy."""
import json, os
import httpx
from dataclasses import dataclass
from .models import AcquisitionRequest, Dataset
from .registry import ConnectorRegistry

@dataclass
class RetrievalPlan:
    dataset: Dataset
    source_ids: list[str]
    reason: str

class RetrievalPlanner:
    def __init__(self, registry: ConnectorRegistry):
        self.registry=registry
        self.base=os.getenv("ORBIT_LLM_BASE_URL","https://api.openai.com/v1").rstrip("/")
        self.key=os.getenv("ORBIT_LLM_API_KEY","")
        self.model=os.getenv("ORBIT_LLM_MODEL","gpt-4.1-mini")

    async def plan(self, request: AcquisitionRequest) -> list[RetrievalPlan]:
        eligible={d.value:[c.policy.source_id for c in self.registry.eligible(d)] for d in request.datasets}
        if self.key and any(eligible.values()):
            try:
                payload={
                  "model":self.model,
                  "temperature":0,
                  "response_format":{"type":"json_object"},
                  "messages":[
                    {"role":"system","content":"You are ORBIT's data retrieval planner. Select only source IDs listed as eligible for each dataset. Never invent a source, bypass a permission, scrape a website, or change the requested frequency. Return JSON with a plans array; each item has dataset, source_id, reason. If you cannot select a source for a dataset, the deterministic allow-listed sources will be used."},
                    {"role":"user","content":json.dumps({"symbols":request.symbols,"datasets":[d.value for d in request.datasets],"frequency":request.frequency,"lookback_days":request.lookback_days,"eligible_sources":eligible})}
                  ]
                }
                async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
                    response=await client.post(self.base+"/chat/completions",json=payload,
                      headers={"Authorization":f"Bearer {self.key}"})
                    response.raise_for_status()
                    content=response.json()["choices"][0]["message"]["content"]
                parsed=json.loads(content)
                selected=[]
                for item in parsed.get("plans",[]):
                    dataset=Dataset(item["dataset"])
                    source=item["source_id"]
                    if dataset in request.datasets and source in eligible.get(dataset.value,[]):
                        selected.append((dataset,source,str(item.get("reason","LLM selected an eligible source."))))
                by_dataset={d:[] for d in request.datasets}
                reasons={}
                for d,s,r in selected:
                    if s not in by_dataset[d]: by_dataset[d].append(s)
                    reasons[d]=r
                plans=[]
                for dataset in request.datasets:
                    sources=by_dataset[dataset]
                    if not sources:
                        sources=eligible.get(dataset.value,[])
                        reason=("Deterministic fallback: LLM did not select a source; "
                                "using only the connector registry allow-list.")
                    else:
                        reason=reasons.get(dataset,"LLM selected an eligible source.")
                    plans.append(RetrievalPlan(dataset,sources,reason))
                return plans
            except Exception:
                # Fail closed to deterministic source selection; never widen the allow-list.
                pass
        return [RetrievalPlan(d,[c.policy.source_id for c in self.registry.eligible(d)],
          "Deterministic fallback: only sources with verified permissions are eligible.") for d in request.datasets]

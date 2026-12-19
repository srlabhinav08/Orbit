"""Bounded retrieval planning. LLMs can rank approved sources, never grant permissions."""
from dataclasses import dataclass
from .models import AcquisitionRequest, Dataset
from .registry import ConnectorRegistry

@dataclass
class RetrievalPlan:
    dataset: Dataset
    source_ids: list[str]
    reason: str

class RetrievalPlanner:
    def __init__(self, registry: ConnectorRegistry): self.registry=registry

    def plan(self, request: AcquisitionRequest) -> list[RetrievalPlan]:
        plans=[]
        for dataset in request.datasets:
            eligible=self.registry.eligible(dataset)
            plans.append(RetrievalPlan(dataset,[c.policy.source_id for c in eligible],
                "Selected only connectors whose authorisation, storage and tenant-display flags are enabled."
                if eligible else "No authorised connector is configured for this dataset."))
        return plans

"""Bounded agentic planner: LLM may plan among approved tools, never bypass policy."""
from .models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus
from .registry import ConnectorRegistry


class RetrievalOrchestrator:
    def __init__(self, registry: ConnectorRegistry):
        self.registry = registry

    async def execute(self, request: AcquisitionRequest) -> list[DataEnvelope]:
        if request.frequency != "1d":
            raise ValueError("Only daily-frequency acquisition is supported; intraday is out of scope.")
        output: list[DataEnvelope] = []
        for dataset in request.datasets:
            connectors = self.registry.eligible(dataset)
            if not connectors:
                output.append(DataEnvelope(
                    dataset=dataset, status=DataStatus.NOT_CONFIGURED,
                    warnings=["No connector with verified storage and tenant-display permissions is configured."]
                ))
                continue
            # Deterministic selection for now. An LLM planner can rank only this eligible list.
            acquired = False
            for connector in connectors:
                try:
                    output.extend(await connector.acquire(request, dataset))
                    acquired = True
                    break
                except Exception as exc:
                    output.append(DataEnvelope(
                        dataset=dataset, status=DataStatus.PARTIAL,
                        warnings=[f"Connector {connector.policy.source_id} failed: {type(exc).__name__}"]
                    ))
            if not acquired and not connectors:
                output.append(DataEnvelope(dataset=dataset, status=DataStatus.UNAVAILABLE))
        return output

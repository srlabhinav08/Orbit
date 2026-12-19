"""Allow-listed connector registry. A connector must declare rights before it can run."""
from dataclasses import dataclass
from typing import Protocol
from .models import AcquisitionRequest, DataEnvelope, Dataset


@dataclass(frozen=True)
class SourcePolicy:
    source_id: str
    datasets: frozenset[Dataset]
    authorised: bool
    may_store: bool
    may_derive: bool
    may_display_to_tenant: bool
    may_redistribute: bool = False
    notes: str = ""


class Connector(Protocol):
    policy: SourcePolicy
    async def acquire(self, request: AcquisitionRequest, dataset: Dataset) -> list[DataEnvelope]: ...


class ConnectorRegistry:
    def __init__(self) -> None:
        self._connectors: list[Connector] = []

    def register(self, connector: Connector) -> None:
        self._connectors.append(connector)

    def eligible(self, dataset: Dataset) -> list[Connector]:
        return [c for c in self._connectors if dataset in c.policy.datasets
                and c.policy.authorised and c.policy.may_store
                and c.policy.may_display_to_tenant]

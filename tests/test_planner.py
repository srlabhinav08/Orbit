import asyncio

from orbit_data.models import AcquisitionRequest, Dataset
from orbit_data.planner import RetrievalPlanner
from orbit_data.registry import ConnectorRegistry, SourcePolicy


def test_llm_omission_falls_back_to_eligible_source(monkeypatch):
    class Connector:
        policy = SourcePolicy(
            source_id="world_bank_wdi_india",
            datasets=frozenset({Dataset.MACRO_CONTEXT}),
            authorised=True,
            may_store=True,
            may_derive=True,
            may_display_to_tenant=True,
            may_redistribute=True,
        )

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": '{"plans": []}'}}]}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("orbit_data.planner.httpx.AsyncClient", FakeClient)
    registry = ConnectorRegistry()
    registry.register(Connector())
    planner = RetrievalPlanner(registry)
    planner.key = "test-key"
    request = AcquisitionRequest(
        tenant_id="test-tenant",
        symbols=["TCS"],
        datasets=[Dataset.MACRO_CONTEXT],
    )

    plans = asyncio.run(planner.plan(request))
    assert plans[0].source_ids == ["world_bank_wdi_india"]
    assert "Deterministic fallback" in plans[0].reason

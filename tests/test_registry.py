from orbit_data.models import Dataset
from orbit_data.registry import ConnectorRegistry, SourcePolicy


def make_connector(source_id, may_derive):
    class Connector:
        policy = SourcePolicy(
            source_id=source_id,
            datasets=frozenset({Dataset.MACRO_CONTEXT}),
            authorised=True,
            may_store=True,
            may_derive=may_derive,
            may_display_to_tenant=True,
        )
    return Connector()


def test_registry_excludes_sources_without_derived_use_permission():
    registry = ConnectorRegistry()
    registry.register(make_connector("display_only", False))
    registry.register(make_connector("research_permitted", True))

    eligible = registry.eligible(Dataset.MACRO_CONTEXT)
    assert [connector.policy.source_id for connector in eligible] == ["research_permitted"]

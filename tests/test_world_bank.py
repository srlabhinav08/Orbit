from orbit_data.connectors.world_bank import WorldBankMacroConnector
from orbit_data.models import Dataset


def test_world_bank_connector_is_no_key_and_only_macro():
    connector = WorldBankMacroConnector()
    assert connector.policy.authorised
    assert connector.policy.may_store
    assert connector.policy.may_display_to_tenant
    assert connector.policy.may_redistribute
    assert connector.policy.datasets == frozenset({Dataset.MACRO_CONTEXT})


def test_world_bank_parser_normalises_non_null_observations():
    payload = [
        {"page": 1, "pages": 1, "per_page": 100, "total": 2},
        [
            {
                "date": "2024",
                "value": 6.5,
                "countryiso3code": "IND",
                "country": {"value": "India"},
                "indicator": {"value": "GDP growth (annual %)"},
                "unit": "",
                "decimal": 1,
            },
            {
                "date": "2023",
                "value": None,
                "countryiso3code": "IND",
                "country": {"value": "India"},
                "indicator": {"value": "GDP growth (annual %)"},
            },
        ],
    ]
    rows = WorldBankMacroConnector.parse_indicator_payload(
        "NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)", payload
    )
    assert len(rows) == 1
    assert rows[0]["country_code"] == "IND"
    assert rows[0]["year"] == 2024
    assert rows[0]["value"] == 6.5
    assert rows[0]["indicator_code"] == "NY.GDP.MKTP.KD.ZG"


def test_world_bank_parser_handles_error_payload():
    assert WorldBankMacroConnector.parse_indicator_payload("X", "label", {"message": "error"}) == []

import pytest
from orbit_data.importer import import_records
from orbit_data.models import Dataset


def test_import_rejects_missing_required_fields():
    with pytest.raises(ValueError):
        import_records(Dataset.MARKET_DAILY, [{"symbol": "TCS"}], "manual_upload")


def test_import_accepts_world_bank_macro_observations():
    envelopes = import_records(
        Dataset.MACRO_CONTEXT,
        [{
            "country_code": "IND",
            "country": "India",
            "indicator_code": "NY.GDP.MKTP.KD.ZG",
            "indicator": "GDP growth (annual %)",
            "year": 2024,
            "value": 6.5,
        }],
        "world_bank_wdi",
    )
    assert len(envelopes) == 1
    assert envelopes[0].symbol is None
    assert envelopes[0].as_of.isoformat() == "2024-12-31"
    assert envelopes[0].records[0]["value"] == 6.5

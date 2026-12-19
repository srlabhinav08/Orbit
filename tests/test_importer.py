import pytest
from orbit_data.importer import import_records
from orbit_data.models import Dataset

def test_import_rejects_missing_required_fields():
    with pytest.raises(ValueError):
      import_records(Dataset.MARKET_DAILY,[{"symbol":"TCS"}],"manual_upload")

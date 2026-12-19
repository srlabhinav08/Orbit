from orbit_data.connectors.mospi import MospiCPIConnector


def test_mospi_connector_uses_current_official_endpoint_and_query(monkeypatch):
    monkeypatch.setenv("MOSPI_CPI_BASE_YEAR", "2012")
    monkeypatch.setenv("MOSPI_CPI_SERIES", "Current")
    monkeypatch.setenv("MOSPI_CPI_STATE_CODE", "99")
    connector = MospiCPIConnector()
    params = connector._params("2025", 2)

    assert connector.ENDPOINT == "/api/cpi/getCPIIndex"
    assert params["base_year"] == "2012"
    assert params["series"] == "Current"
    assert params["year"] == "2025"
    assert params["state_code"] == "99"
    assert params["Format"] == "JSON"
    assert params["page"] == 2


def test_mospi_connector_is_disabled_without_explicit_rights(monkeypatch):
    monkeypatch.setenv("MOSPI_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("MOSPI_ENABLED", "true")
    monkeypatch.setenv("MOSPI_STORAGE_ALLOWED", "false")
    monkeypatch.setenv("MOSPI_DERIVED_ALLOWED", "true")
    monkeypatch.setenv("MOSPI_TENANT_DISPLAY_ALLOWED", "true")

    connector = MospiCPIConnector()
    assert not connector.policy.authorised or not connector.policy.may_store

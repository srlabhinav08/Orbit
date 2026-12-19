from orbit_data.models import Dataset
from orbit_data.research import build_research_report


def test_research_report_uses_stored_data_and_marks_missing_unknown(monkeypatch):
    market = [
        {
            "symbol": "TEST",
            "session_date": f"2026-01-{day:02d}",
            "close": 100.0 + day,
            "volume": 1000 + day,
            "high": 110.0 + day,
            "low": 90.0 + day,
            "open": 100.0 + day,
            "delivery_pct": 42.0,
        }
        for day in range(1, 25)
    ]
    financials = [
        {"symbol": "TEST", "period_end": "2025-03-31", "period_type": "quarterly",
         "consolidated": True, "revenue": 100.0, "operating_profit": 20.0,
         "net_profit": 10.0, "total_debt": 30.0, "operating_cash_flow": 12.0},
        {"symbol": "TEST", "period_end": "2025-06-30", "period_type": "quarterly",
         "consolidated": True, "revenue": 110.0, "operating_profit": 24.0,
         "net_profit": 12.0, "total_debt": 28.0, "operating_cash_flow": 15.0},
    ]
    macro = [
        {"country_code": "IND", "indicator_code": "NY.GDP.MKTP.KD.ZG",
         "indicator": "GDP growth", "year": 2023, "value": 7.0},
        {"country_code": "IND", "indicator_code": "NY.GDP.MKTP.KD.ZG",
         "indicator": "GDP growth", "year": 2024, "value": 6.5},
    ]

    def fake_read(tenant_id, dataset=None, symbol=None, limit=500):
        if dataset == Dataset.MARKET_DAILY.value:
            return [{"records": market}]
        if dataset == Dataset.FINANCIALS.value:
            return [{"records": financials}]
        if dataset == Dataset.MACRO_CONTEXT.value:
            return [{"records": macro}]
        return []

    monkeypatch.setattr("orbit_data.research.read_envelopes", fake_read)
    report = build_research_report("tenant-one", "test")

    ids = {item["id"] for item in report["findings"]}
    assert report["symbol"] == "TEST"
    assert "financial_operating_margin" in ids
    assert "macro_NY.GDP.MKTP.KD.ZG_latest" in ids
    assert report["recommendation"] is None
    assert report["investment_signal"] is None
    assert any("ownership snapshots" in item for item in report["caveats"])
    assert report["coverage"]["market_daily"] == len(market)

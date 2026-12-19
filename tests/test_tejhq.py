from orbit_data.connectors.tejhq import TejHQDailyConnector


def test_normalize_tejhq_ohlcv_rows_and_delivery():
    bars = [{
        "date": "2026-12-18",
        "open": 100,
        "high": 105,
        "low": 99,
        "close": 104,
        "volume": 1200,
        "turnover": 124800,
    }]
    delivery = [{"date": "2026-12-18", "delivery_qty": 600, "delivery_pct": 50.0}]
    rows = TejHQDailyConnector.normalize_rows("TEST", bars, delivery)
    assert rows == [{
        "symbol": "TEST",
        "session_date": "2026-12-18",
        "open": 100.0,
        "high": 105.0,
        "low": 99.0,
        "close": 104.0,
        "volume": 1200,
        "traded_value": 124800.0,
        "delivery_quantity": 600,
        "delivery_pct": 50.0,
    }]


def test_normalize_tejhq_without_delivery_data():
    rows = TejHQDailyConnector.normalize_rows(
        "TEST", [{"date": "2026-12-18", "close": "42", "volume": "7"}]
    )
    assert rows[0]["close"] == 42.0
    assert rows[0]["delivery_pct"] is None

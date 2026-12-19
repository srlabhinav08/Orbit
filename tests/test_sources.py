import sys
from types import SimpleNamespace

from orbit.sources import _tej_bundle_sync


def test_optional_tej_endpoints_do_not_discard_valid_ohlcv(monkeypatch):
    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def ohlcv(self, symbol, exchange, start, end):
            return [{
                "date": "2026-12-18", "open": 100.0, "high": 105.0,
                "low": 99.0, "close": 103.0, "volume": 1000,
            }]

        def actions(self, symbol):
            raise RuntimeError("actions temporarily unavailable")

        def adjusted(self, symbol, exchange, start, end):
            raise RuntimeError("adjusted endpoint temporarily unavailable")

        def delivery(self, symbol, exchange, start, end):
            raise RuntimeError("delivery endpoint temporarily unavailable")

    monkeypatch.setitem(sys.modules, "tej", SimpleNamespace(Client=FakeClient))
    prices, actions, delivery = _tej_bundle_sync(
        "TCS", "nse", "2026-12-01", "2026-12-19",
        api_key="free-key", include_actions=True,
    )

    assert len(prices) == 1
    assert prices[0]["close"] == 103.0
    assert actions == []
    assert delivery == []

from orbit.analysis import _num, _technical_metrics


def test_numeric_normalization():
    assert _num("12.5") == 12.5
    assert _num("bad") is None


def test_52_week_metrics_are_unknown_until_full_history():
    rows = []
    for i in range(30):
        price = 100 + i
        rows.append({
            "session_date": f"2026-01-{(i % 28) + 1:02d}",
            "open": price, "high": price + 2, "low": price - 2,
            "close": price, "adj_close": price, "volume": 1000,
        })
    metrics, _ = _technical_metrics(rows)
    assert metrics["high_52w"] is None
    assert metrics["low_52w"] is None
    assert metrics["max_drawdown_1y_pct"] is None


def test_trend_metrics_require_enough_history():
    rows = []
    for i in range(80):
        price = 100 + i
        rows.append({
            "session_date": f"2026-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
            "open": price, "high": price + 1, "low": price - 1,
            "close": price, "adj_close": price, "volume": 1000 + i,
        })
    metrics, _ = _technical_metrics(rows)
    assert metrics["return_3m_pct"] is not None
    assert metrics["sma_50"] is not None
    assert metrics["sma_200"] is None
    assert metrics["return_1y_pct"] is None

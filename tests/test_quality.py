from orbit.quality import validate_rows, reconcile


def bar(session, close=105.0, volume=1000):
    return {
        "session_date": session,
        "open": close - 2,
        "high": close + 2,
        "low": close - 3,
        "close": close,
        "volume": volume,
    }


def test_bad_ohlc_is_quarantined():
    rows = [
        {"date":"2026-12-18","open":100,"high":110,"low":99,"close":105,"volume":1000},
        {"date":"2026-12-19","open":110,"high":100,"low":99,"close":105,"volume":1000},
    ]
    valid, invalid = validate_rows(rows, "TCS", "fixture")
    assert len(valid) == 1
    assert len(invalid) == 1
    assert "invalid_ohlc_range" in invalid[0]["flags"]


def test_duplicate_session_dates_are_quarantined():
    rows = [bar("2026-12-18"), bar("2026-12-18", close=106)]
    valid, invalid = validate_rows(rows, "TCS", "fixture")
    assert len(valid) == 1
    assert len(invalid) == 1
    assert invalid[0]["flags"] == ["duplicate_session_date"]


def test_independent_sources_cross_verify_and_conflict():
    a = [bar("2026-12-18", close=105.0)]
    b = [bar("2026-12-18", close=105.2)]
    consensus, status = reconcile(a, b)
    assert consensus[0][1] == "cross_verified"
    b[0] = bar("2026-12-18", close=110.0)
    consensus, status = reconcile(a, b)
    assert consensus == []
    assert status["tejhq"]["2026-12-18"][0] == "conflict"


def test_volume_mismatch_marks_partial_verification():
    a = [bar("2026-12-18", volume=1000)]
    b = [bar("2026-12-18", volume=1600)]
    consensus, status = reconcile(a, b)
    assert consensus[0][1] == "partial_verification"
    assert "volume_not_cross_verified" in consensus[0][2]


def test_single_source_is_not_marked_cross_verified():
    consensus, status = reconcile([bar("2026-12-18")], [])
    assert consensus[0][1] == "single_source"


def test_invalid_delivery_percentage_is_rejected():
    row = bar("2026-12-18")
    row["delivery_pct"] = 140
    valid, invalid = validate_rows([row], "TCS", "fixture")
    assert not valid
    assert "delivery_pct_out_of_range" in invalid[0]["flags"]

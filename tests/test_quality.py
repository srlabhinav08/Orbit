from orbit.quality import validate_rows, reconcile

def test_bad_ohlc_is_quarantined():
    rows = [
        {"date":"2026-12-18","open":100,"high":110,"low":99,"close":105,"volume":1000},
        {"date":"2026-12-19","open":110,"high":100,"low":99,"close":105,"volume":1000},
    ]
    valid, invalid = validate_rows(rows, "TCS", "fixture")
    assert len(valid) == 1
    assert len(invalid) == 1
    assert "invalid_ohlc_range" in invalid[0]["flags"]

def test_independent_sources_cross_verify_and_conflict():
    a = [{"session_date":"2026-12-18","close":100.0}]
    b = [{"session_date":"2026-12-18","close":100.2}]
    consensus, status = reconcile(a, b)
    assert consensus[0][1] == "cross_verified"
    b[0]["close"] = 105.0
    consensus, status = reconcile(a, b)
    assert consensus == []
    assert status["tejhq"]["2026-12-18"][0] == "conflict"

def test_single_source_is_not_marked_cross_verified():
    consensus, status = reconcile([{"session_date":"2026-12-18","close":100.0}], [])
    assert consensus[0][1] == "single_source"

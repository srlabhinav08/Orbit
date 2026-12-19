import os
import tempfile

os.environ.setdefault("ORBIT_DB_PATH", os.path.join(tempfile.mkdtemp(), "test.sqlite3"))

from orbit import db
from orbit.features import score_text, discover_patterns, _spearman, ai_model, explain_variable, _derived_variables
from orbit.quality import validate_rows, parse_session_date


def test_parse_session_date_formats():
    assert parse_session_date("2026-12-18") == "2026-12-18"
    assert parse_session_date("18-12-2026") == "2026-12-18"
    assert parse_session_date("18/12/2026") == "2026-12-18"
    assert parse_session_date("18-Dec-2026") == "2026-12-18"
    assert parse_session_date("2026-12-18 09:15:00") == "2026-12-18"
    assert parse_session_date("nonsense") is None


def test_validate_rows_accepts_thousands_separators():
    rows = [{
        "Date": "18-12-2026", "Open": "1,000.50", "High": "1,050",
        "Low": "990", "Close": "1,025.25", "Volume": "12,345",
    }]
    valid, invalid = validate_rows(rows, "TCS", "csv")
    assert invalid == []
    assert valid[0]["close"] == 1025.25
    assert valid[0]["volume"] == 12345
    assert valid[0]["session_date"] == "2026-12-18"


def test_score_text_lexicon():
    s, topic, _ = score_text("Company beats earnings with strong growth and record profit, announces buyback")
    assert s > 0
    assert topic == "earnings"
    s2, topic2, _ = score_text("Regulator probe deepens as losses mount amid fraud concerns and lawsuit risk")
    assert s2 < 0
    assert topic2 == "risk_legal"


def test_spearman_perfect_and_flat():
    assert _spearman([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], [2, 4, 6, 8, 10, 12, 14, 16, 18, 20]) == 1.0
    assert _spearman([1, 1, 1, 1, 1, 1, 1, 1, 1, 1], list(range(10))) is None


def test_discover_patterns_on_synthetic_series(monkeypatch):
    db.init_db()
    records = []
    price = 100.0
    for i in range(300):
        # Deterministic uptrend with momentum oscillation
        price *= 1.0015 + (0.004 if (i // 10) % 2 == 0 else -0.002)
        records.append({
            "dataset": "market_daily", "symbol": "TESTX",
            "observation_date": f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
            "record_key": f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
            "source": "ORBIT_CONSENSUS", "source_group": "consensus",
            "quality_status": "cross_verified", "quality_flags": [],
            "licence_reference": "test",
            "payload": {"symbol": "TESTX",
                        "session_date": f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}",
                        "open": price, "high": price * 1.01, "low": price * 0.99,
                        "close": price, "adj_close": price, "volume": 1000 + i},
        })
    db.save_records(records)
    report = discover_patterns("TESTX")
    assert report["sessions"] == 300
    assert "features_considered" in report
    # Every promoted pattern must carry out-of-sample evidence fields
    for pattern in report["candidate_patterns"]:
        assert pattern["spearman_second_half_oos"] is not None
        assert pattern["status"] == "candidate_pattern"


def test_derived_variables_are_pure_maths():
    feats = {"price_vs_sma_20_pct": 10.0, "price_vs_sma_50_pct": 5.0,
             "price_vs_sma_200_pct": -10.0, "volatility_20d_annual_pct": 20.0,
             "return_3m_pct": 30.0, "volume_vs_20d_avg": 2.0, "agent_gap_vs_5d_pct": -1.0}
    out = _derived_variables(feats)
    assert abs(out["agent_trend_strength"] - (10 * 0.5 + 5 * 0.3 - 10 * 0.2)) < 1e-9
    assert out["agent_risk_adjusted_momentum"] == 1.5
    assert out["agent_volume_conviction"] == -2.0  # heavy volume on a down move


def test_ai_model_weights_and_explanations():
    model = ai_model("TESTX")
    assert model["available"] is True
    assert "combined_score" in model and "verdict" in model
    names = {v["name"] for v in model["variables"]}
    assert "agent_trend_strength" in names
    for var in model["variables"]:
        assert var["meaning"] and var["formula"] and var["category"]
    info = explain_variable("rsi_14")
    assert "overheated" in info["meaning"] and "14" in info["formula"]

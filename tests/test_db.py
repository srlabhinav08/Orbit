from orbit import db


def test_sqlite_record_roundtrip_and_upsert(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setenv("ORBIT_DB_PATH", str(tmp_path / "orbit.sqlite3"))
    db.init_db()
    first = {
        "dataset": "market_daily",
        "symbol": "TCS",
        "observation_date": "2026-12-18",
        "source": "test_source",
        "source_group": "test",
        "quality_status": "single_source",
        "quality_flags": ["not_cross_verified"],
        "licence_reference": "test-only",
        "payload": {"close": 100.0},
    }
    assert db.save_records([first]) == 1
    updated = {**first, "payload": {"close": 101.0}}
    assert db.save_records([updated]) == 1
    rows = db.get_records("market_daily", "TCS", 10)
    assert len(rows) == 1
    assert rows[0]["payload"]["close"] == 101.0
    assert rows[0]["quality_flags"] == ["not_cross_verified"]


def test_run_history_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setenv("ORBIT_DB_PATH", str(tmp_path / "orbit.sqlite3"))
    db.init_db()
    db.save_run("2026-12-19T00:00:00+00:00", ["TCS"], {"records_written": 5})
    result = db.status_summary()
    assert result["database_backend"] == "sqlite"
    assert result["recent_runs"][0]["symbols"] == ["TCS"]
    assert result["recent_runs"][0]["summary"]["records_written"] == 5

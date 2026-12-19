import sqlite3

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


def test_same_day_corporate_events_are_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setenv("ORBIT_DB_PATH", str(tmp_path / "orbit.sqlite3"))
    db.init_db()
    base = {
        "dataset": "events", "symbol": "TCS", "observation_date": "2026-12-18",
        "source": "archive", "source_group": "test",
        "quality_status": "archive_single_source", "quality_flags": [],
        "licence_reference": "test", "payload": {},
    }
    first = {**base, "record_key": "event-dividend", "payload": {"type": "dividend"}}
    second = {**base, "record_key": "event-meeting", "payload": {"type": "meeting"}}
    assert db.save_records([first, second]) == 2
    rows = db.get_records("events", "TCS", 10)
    assert len(rows) == 2


def test_run_history_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setenv("ORBIT_DB_PATH", str(tmp_path / "orbit.sqlite3"))
    db.init_db()
    db.save_run("2026-12-19T00:00:00+00:00", ["TCS"], {"records_written": 5})
    result = db.status_summary()
    assert result["database_backend"] == "sqlite"
    assert result["recent_runs"][0]["symbols"] == ["TCS"]
    assert result["recent_runs"][0]["summary"]["records_written"] == 5


def test_legacy_sqlite_schema_migrates_without_losing_records(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite3"
    monkeypatch.setattr(db, "DATABASE_URL", "")
    monkeypatch.setenv("ORBIT_DB_PATH", str(path))
    connection = sqlite3.connect(path)
    connection.execute("""CREATE TABLE records (
        id INTEGER PRIMARY KEY AUTOINCREMENT, dataset TEXT NOT NULL,
        symbol TEXT NOT NULL DEFAULT '', observation_date TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL, source_group TEXT NOT NULL DEFAULT '',
        quality_status TEXT NOT NULL DEFAULT 'unchecked',
        quality_flags TEXT NOT NULL DEFAULT '[]', licence_reference TEXT NOT NULL DEFAULT '',
        payload TEXT NOT NULL, updated_at TEXT NOT NULL)""")
    connection.execute(
        """INSERT INTO records(dataset,symbol,observation_date,source,source_group,
           quality_status,quality_flags,licence_reference,payload,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?)""",
        ("market_daily", "TCS", "2026-12-18", "old_source", "legacy",
         "single_source", "[]", "test", '{"close": 99.0}', "2026-12-18T00:00:00+00:00")
    )
    connection.commit()
    connection.close()
    db.init_db()
    rows = db.get_records("market_daily", "TCS", 10)
    assert len(rows) == 1
    assert rows[0]["payload"]["close"] == 99.0
    assert rows[0]["record_key"] == "2026-12-18"

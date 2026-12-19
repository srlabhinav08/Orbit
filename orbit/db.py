"""Single-user SQLite or private Postgres data store."""
import json
import os
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()


def db_path():
    path = Path(os.getenv("ORBIT_DB_PATH", "data/orbit.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect():
    if DATABASE_URL:
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(DATABASE_URL, row_factory=dict_row)
    db = sqlite3.connect(db_path(), timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    return db


def init_db():
    with connect() as db:
        if DATABASE_URL:
            db.execute("""CREATE TABLE IF NOT EXISTS records (
              id BIGSERIAL PRIMARY KEY, dataset TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
              observation_date TEXT NOT NULL DEFAULT '', source TEXT NOT NULL,
              source_group TEXT NOT NULL DEFAULT '', quality_status TEXT NOT NULL DEFAULT 'unchecked',
              quality_flags TEXT NOT NULL DEFAULT '[]', licence_reference TEXT NOT NULL DEFAULT '',
              payload JSONB NOT NULL, updated_at TEXT NOT NULL,
              UNIQUE(dataset,symbol,observation_date,source))""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
              id BIGSERIAL PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
              symbols TEXT NOT NULL, summary TEXT NOT NULL)""")
        else:
            db.execute("""CREATE TABLE IF NOT EXISTS records (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              dataset TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
              observation_date TEXT NOT NULL DEFAULT '', source TEXT NOT NULL,
              source_group TEXT NOT NULL DEFAULT '', quality_status TEXT NOT NULL DEFAULT 'unchecked',
              quality_flags TEXT NOT NULL DEFAULT '[]', licence_reference TEXT NOT NULL DEFAULT '',
              payload TEXT NOT NULL, updated_at TEXT NOT NULL,
              UNIQUE(dataset,symbol,observation_date,source))""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
              id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL,
              finished_at TEXT NOT NULL, symbols TEXT NOT NULL, summary TEXT NOT NULL)""")


def save_records(records):
    if not records:
        return 0
    now = datetime.now(timezone.utc).isoformat()
    rows = [(r.get("dataset",""), r.get("symbol","") or "",
        str(r.get("observation_date","") or ""), r.get("source","unknown"),
        r.get("source_group",""), r.get("quality_status","unchecked"),
        json.dumps(r.get("quality_flags",[]),ensure_ascii=False),
        r.get("licence_reference",""),
        json.dumps(r.get("payload",{}),ensure_ascii=False,default=str), now) for r in records]
    with connect() as db:
        if DATABASE_URL:
            db.executemany("""INSERT INTO records
              (dataset,symbol,observation_date,source,source_group,quality_status,quality_flags,licence_reference,payload,updated_at)
              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)
              ON CONFLICT(dataset,symbol,observation_date,source) DO UPDATE SET
              source_group=excluded.source_group,quality_status=excluded.quality_status,
              quality_flags=excluded.quality_flags,licence_reference=excluded.licence_reference,
              payload=excluded.payload,updated_at=excluded.updated_at""", rows)
        else:
            db.executemany("""INSERT INTO records
              (dataset,symbol,observation_date,source,source_group,quality_status,quality_flags,licence_reference,payload,updated_at)
              VALUES (?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(dataset,symbol,observation_date,source) DO UPDATE SET
              source_group=excluded.source_group,quality_status=excluded.quality_status,
              quality_flags=excluded.quality_flags,licence_reference=excluded.licence_reference,
              payload=excluded.payload,updated_at=excluded.updated_at""", rows)
    return len(rows)


def get_records(dataset=None, symbol=None, limit=5000, source=None):
    clauses, args = [], []
    if dataset:
        clauses.append("dataset=?"); args.append(dataset)
    if symbol:
        clauses.append("upper(symbol)=upper(?)"); args.append(symbol)
    if source:
        clauses.append("source=?"); args.append(source)
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    args.append(max(1,min(int(limit),50000)))
    with connect() as db:
        if DATABASE_URL:
            clauses_pg=[x.replace("?", "%s") for x in clauses]
            where_pg=(" WHERE " + " AND ".join(clauses_pg)) if clauses_pg else ""
            rows=db.execute("SELECT * FROM records"+where_pg+" ORDER BY observation_date DESC,id DESC LIMIT %s",args).fetchall()
        else:
            rows=db.execute("SELECT * FROM records"+where+" ORDER BY observation_date DESC,id DESC LIMIT ?",args).fetchall()
    out=[]
    for row in rows:
        item=dict(row)
        flags=item["quality_flags"]
        payload=item["payload"]
        item["quality_flags"]=json.loads(flags or "[]") if isinstance(flags,str) else (flags or [])
        item["payload"]=json.loads(payload or "{}") if isinstance(payload,str) else (payload or {})
        out.append(item)
    return out


def save_run(started_at, symbols, summary):
    with connect() as db:
        if DATABASE_URL:
            db.execute("INSERT INTO runs(started_at,finished_at,symbols,summary) VALUES(%s,%s,%s,%s)",
                (started_at,datetime.now(timezone.utc).isoformat(),json.dumps(symbols),
                 json.dumps(summary,ensure_ascii=False,default=str)))
        else:
            db.execute("INSERT INTO runs(started_at,finished_at,symbols,summary) VALUES(?,?,?,?)",
                (started_at,datetime.now(timezone.utc).isoformat(),json.dumps(symbols),
                 json.dumps(summary,ensure_ascii=False,default=str)))


def status_summary():
    with connect() as db:
        counts=db.execute("SELECT dataset,quality_status,COUNT(*) AS n FROM records GROUP BY dataset,quality_status").fetchall()
        runs=db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 10").fetchall()
    output_runs=[]
    for row in runs:
        item=dict(row)
        item["symbols"]=json.loads(item["symbols"])
        item["summary"]=json.loads(item["summary"])
        output_runs.append(item)
    return {"counts":[dict(x) for x in counts],"recent_runs":output_runs,
        "database_backend":"postgresql" if DATABASE_URL else "sqlite",
        "database_path":None if DATABASE_URL else str(db_path())}

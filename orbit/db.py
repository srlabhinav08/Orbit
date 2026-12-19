"""Single-user SQLite or private PostgreSQL data store with event-safe identities."""
import json
import hashlib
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
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _sqlite_create_records(db):
    db.execute("""CREATE TABLE IF NOT EXISTS records (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      dataset TEXT NOT NULL,
      symbol TEXT NOT NULL DEFAULT '',
      observation_date TEXT NOT NULL DEFAULT '',
      record_key TEXT NOT NULL DEFAULT '',
      source TEXT NOT NULL,
      source_group TEXT NOT NULL DEFAULT '',
      quality_status TEXT NOT NULL DEFAULT 'unchecked',
      quality_flags TEXT NOT NULL DEFAULT '[]',
      licence_reference TEXT NOT NULL DEFAULT '',
      payload TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(dataset,symbol,record_key,source))""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")


def _migrate_sqlite_records(db):
    columns = {row["name"] for row in db.execute("PRAGMA table_info(records)").fetchall()}
    if not columns:
        _sqlite_create_records(db)
        return
    if "record_key" in columns:
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_records_identity ON records(dataset,symbol,record_key,source)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")
        return
    # Preserve existing rows while replacing the old uniqueness rule that dropped
    # same-day events and same-year multi-indicator records.
    db.execute("DROP INDEX IF EXISTS idx_records_lookup")
    db.execute("ALTER TABLE records RENAME TO records_legacy_identity")
    _sqlite_create_records(db)
    old_rows = db.execute("SELECT * FROM records_legacy_identity").fetchall()
    migrated = []
    for row in old_rows:
        item = dict(row)
        key = item.get("observation_date") or ("legacy-" + str(item.get("id", "")))
        migrated.append((
            item.get("id"), item.get("dataset",""), item.get("symbol",""),
            item.get("observation_date",""), key, item.get("source","unknown"),
            item.get("source_group",""), item.get("quality_status","unchecked"),
            item.get("quality_flags","[]"), item.get("licence_reference",""),
            item.get("payload","{}"), item.get("updated_at",""),
        ))
    if migrated:
        db.executemany("""INSERT INTO records
          (id,dataset,symbol,observation_date,record_key,source,source_group,
           quality_status,quality_flags,licence_reference,payload,updated_at)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", migrated)
    db.execute("DROP TABLE records_legacy_identity")
    db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")


def init_db():
    with connect() as db:
        if DATABASE_URL:
            db.execute("""CREATE TABLE IF NOT EXISTS records (
              id BIGSERIAL PRIMARY KEY, dataset TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
              observation_date TEXT NOT NULL DEFAULT '', record_key TEXT NOT NULL DEFAULT '',
              source TEXT NOT NULL, source_group TEXT NOT NULL DEFAULT '',
              quality_status TEXT NOT NULL DEFAULT 'unchecked', quality_flags TEXT NOT NULL DEFAULT '[]',
              licence_reference TEXT NOT NULL DEFAULT '', payload JSONB NOT NULL, updated_at TEXT NOT NULL)""")
            db.execute("ALTER TABLE records ADD COLUMN IF NOT EXISTS record_key TEXT NOT NULL DEFAULT ''")
            db.execute("""UPDATE records SET record_key =
              CASE WHEN observation_date <> '' THEN observation_date ELSE 'legacy-' || id::text END
              WHERE record_key = ''""")
            db.execute("ALTER TABLE records DROP CONSTRAINT IF EXISTS records_dataset_symbol_observation_date_source_key")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_records_identity ON records(dataset,symbol,record_key,source)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_records_lookup ON records(dataset,symbol,observation_date)")
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
              id BIGSERIAL PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
              symbols TEXT NOT NULL, summary TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS sync_state (
              source TEXT PRIMARY KEY, last_sync_at TEXT NOT NULL, status TEXT NOT NULL,
              summary TEXT NOT NULL DEFAULT '{}')""")
        else:
            _migrate_sqlite_records(db)
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
              id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT NOT NULL,
              finished_at TEXT NOT NULL, symbols TEXT NOT NULL, summary TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS sync_state (
              source TEXT PRIMARY KEY, last_sync_at TEXT NOT NULL, status TEXT NOT NULL,
              summary TEXT NOT NULL DEFAULT '{}')""")


def save_records(records):
    if not records:
        return 0
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for r in records:
        observation_date = str(r.get("observation_date", "") or "")
        record_key = str(r.get("record_key") or observation_date or
                         ("row-" + hashlib.sha256(json.dumps(r.get("payload", {}), sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]))
        rows.append((
            r.get("dataset",""), r.get("symbol","") or "", observation_date, record_key,
            r.get("source","unknown"), r.get("source_group",""),
            r.get("quality_status","unchecked"),
            json.dumps(r.get("quality_flags",[]),ensure_ascii=False),
            r.get("licence_reference",""),
            json.dumps(r.get("payload",{}),ensure_ascii=False,default=str), now))
    with connect() as db:
        if DATABASE_URL:
            with db.cursor() as cursor:
                cursor.executemany("""INSERT INTO records
                  (dataset,symbol,observation_date,record_key,source,source_group,
                   quality_status,quality_flags,licence_reference,payload,updated_at)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)
                  ON CONFLICT(dataset,symbol,record_key,source) DO UPDATE SET
                  observation_date=excluded.observation_date,source_group=excluded.source_group,
                  quality_status=excluded.quality_status,quality_flags=excluded.quality_flags,
                  licence_reference=excluded.licence_reference,payload=excluded.payload,
                  updated_at=excluded.updated_at""", rows)
        else:
            db.executemany("""INSERT INTO records
              (dataset,symbol,observation_date,record_key,source,source_group,
               quality_status,quality_flags,licence_reference,payload,updated_at)
              VALUES (?,?,?,?,?,?,?,?,?,?,?)
              ON CONFLICT(dataset,symbol,record_key,source) DO UPDATE SET
              observation_date=excluded.observation_date,source_group=excluded.source_group,
              quality_status=excluded.quality_status,quality_flags=excluded.quality_flags,
              licence_reference=excluded.licence_reference,payload=excluded.payload,
              updated_at=excluded.updated_at""", rows)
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


def delete_records(dataset, symbol, source, start_date=None, end_date=None):
    """Delete only the source/date window being re-acquired; preserve older history."""
    clauses=["dataset=?","upper(symbol)=upper(?)","source=?"]
    args=[dataset,symbol,source]
    if start_date is not None:
        clauses.append("observation_date>=?"); args.append(str(start_date))
    if end_date is not None:
        clauses.append("observation_date<=?"); args.append(str(end_date))
    where=" AND ".join(clauses)
    with connect() as db:
        if DATABASE_URL:
            where=where.replace("?","%s")
            cursor=db.execute("DELETE FROM records WHERE "+where,args)
        else:
            cursor=db.execute("DELETE FROM records WHERE "+where,args)
        return cursor.rowcount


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


def get_sync_state(source):
    with connect() as db:
        if DATABASE_URL:
            row=db.execute("SELECT * FROM sync_state WHERE source=%s",(source,)).fetchone()
        else:
            row=db.execute("SELECT * FROM sync_state WHERE source=?",(source,)).fetchone()
    if not row:
        return None
    item=dict(row)
    try:
        item["summary"]=json.loads(item["summary"])
    except (TypeError,ValueError):
        pass
    return item


def set_sync_state(source,status,summary):
    now=datetime.now(timezone.utc).isoformat()
    body=json.dumps(summary,ensure_ascii=False,default=str)
    with connect() as db:
        if DATABASE_URL:
            db.execute("""INSERT INTO sync_state(source,last_sync_at,status,summary)
              VALUES(%s,%s,%s,%s) ON CONFLICT(source) DO UPDATE SET
              last_sync_at=excluded.last_sync_at,status=excluded.status,summary=excluded.summary""",
              (source,now,status,body))
        else:
            db.execute("""INSERT INTO sync_state(source,last_sync_at,status,summary)
              VALUES(?,?,?,?) ON CONFLICT(source) DO UPDATE SET
              last_sync_at=excluded.last_sync_at,status=excluded.status,summary=excluded.summary""",
              (source,now,status,body))


def status_summary():
    with connect() as db:
        counts=db.execute("SELECT dataset,quality_status,COUNT(*) AS n FROM records GROUP BY dataset,quality_status").fetchall()
        runs=db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 10").fetchall()
        syncs=db.execute("SELECT * FROM sync_state ORDER BY last_sync_at DESC").fetchall()
    output_runs=[]
    for row in runs:
        item=dict(row)
        item["symbols"]=json.loads(item["symbols"])
        item["summary"]=json.loads(item["summary"])
        output_runs.append(item)
    output_syncs=[]
    for row in syncs:
        item=dict(row)
        item["summary"]=json.loads(item["summary"])
        output_syncs.append(item)
    return {"counts":[dict(x) for x in counts],"recent_runs":output_runs,"sync_sources":output_syncs,
        "database_backend":"postgresql" if DATABASE_URL else "sqlite",
        "database_path":None if DATABASE_URL else str(db_path())}

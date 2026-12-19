"""Tenant-scoped SQLite/PostgreSQL persistence for normalised data envelopes."""
import json, os, sqlite3
from pathlib import Path
from datetime import datetime, timezone

DB_PATH=Path(os.getenv("ORBIT_DB_PATH","orbit_data.sqlite3"))
DATABASE_URL=os.getenv("DATABASE_URL","").strip()

def connect():
    if DATABASE_URL:
        import psycopg
        return psycopg.connect(DATABASE_URL)
    DB_PATH.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB_PATH)
    db.execute("""CREATE TABLE IF NOT EXISTS datasets (
      id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
      dataset TEXT NOT NULL, symbol TEXT, as_of TEXT, payload TEXT NOT NULL,
      retrieved_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_dataset_tenant ON datasets(tenant_id,dataset,symbol,as_of)")
    return db

def ensure_postgres(db):
    db.execute("""CREATE TABLE IF NOT EXISTS datasets (
      id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, dataset TEXT NOT NULL,
      symbol TEXT, as_of TEXT, payload JSONB NOT NULL, retrieved_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_dataset_tenant ON datasets(tenant_id,dataset,symbol,as_of)")

def save_envelopes(tenant_id,envelopes):
    now=datetime.now(timezone.utc).isoformat()
    with connect() as db:
      if DATABASE_URL:
        ensure_postgres(db)
        for env in envelopes:
          db.execute("INSERT INTO datasets(tenant_id,dataset,symbol,as_of,payload,retrieved_at) VALUES(%s,%s,%s,%s,%s::jsonb,%s)",
            (tenant_id,env.dataset.value,env.symbol,env.as_of.isoformat() if env.as_of else None,env.model_dump_json(),now))
      else:
        for env in envelopes:
          db.execute("INSERT INTO datasets(tenant_id,dataset,symbol,as_of,payload,retrieved_at) VALUES(?,?,?,?,?,?)",
            (tenant_id,env.dataset.value,env.symbol,env.as_of.isoformat() if env.as_of else None,env.model_dump_json(),now))

def read_envelopes(tenant_id,dataset=None,symbol=None,limit=500):
    clauses=["tenant_id=?"]; args=[tenant_id]
    if dataset: clauses.append("dataset=?"); args.append(dataset)
    if symbol: clauses.append("upper(symbol)=upper(?)"); args.append(symbol)
    args.append(max(1,min(limit,5000)))
    if DATABASE_URL:
      clauses=[x.replace("?","%s") for x in clauses]
      with connect() as db:
        ensure_postgres(db)
        rows=db.execute("SELECT payload FROM datasets WHERE "+" AND ".join(clauses)+" ORDER BY id DESC LIMIT %s",args).fetchall()
        return [row[0] if isinstance(row[0],dict) else json.loads(row[0]) for row in rows]
    with connect() as db:
      rows=db.execute("SELECT payload FROM datasets WHERE "+" AND ".join(clauses)+" ORDER BY id DESC LIMIT ?",args).fetchall()
      return [json.loads(row[0]) for row in rows]

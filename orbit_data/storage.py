"""Tenant-scoped SQLite persistence for normalised data envelopes."""
import json, sqlite3
from pathlib import Path
from datetime import datetime, timezone
from .models import DataEnvelope

DB_PATH = Path(__import__("os")..getenv("ORBIT_DB_PATH", "orbit_data.sqlite3"))

def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db=sqlite3.connect(DB_PATH)
    db.execute("""CREATE TABLE IF NOT EXISTS datasets (
      id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id TEXT NOT NULL,
      dataset TEXT NOT NULL, symbol TEXT, as_of TEXT, payload TEXT NOT NULL,
      retrieved_at TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS idx_dataset_tenant ON datasets(tenant_id,dataset,symbol,as_of)")
    return db

def save_envelopes(tenant_id: str, envelopes: list[DataEnvelope]):
    now=datetime.now(timezone.utc).isoformat()
    with connect() as db:
      for env in envelopes:
        db.execute("INSERT INTO datasets(tenant_id,dataset,symbol,as_of,payload,retrieved_at) VALUES(?,?,?,?,?,?)",
          (tenant_id,env.dataset.value,env.symbol,env.as_of.isoformat() if env.as_of else None,
           env.model_dump_json(),now))

def read_envelopes(tenant_id: str, dataset: str|None=None, symbol: str|None=None, limit: int=500):
    sql="SELECT payload FROM datasets WHERE tenant_id=?"; args=[tenant_id]
    if dataset: sql+=" AND dataset=?"; args.append(dataset)
    if symbol: sql+=" AND upper(symbol)=upper(?)"; args.append(symbol)
    sql+=" ORDER BY id DESC LIMIT ?"; args.append(max(1,min(limit,5000)))
    with connect() as db:
      return [json.loads(row[0]) for row in db.execute(sql,args).fetchall()]

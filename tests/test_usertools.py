import os
import tempfile

os.environ.setdefault("ORBIT_DB_PATH", os.path.join(tempfile.mkdtemp(), "test2.sqlite3"))
os.environ.setdefault("ORBIT_PASSWORD", "testpass123")
os.environ.setdefault("ORBIT_USERNAME", "owner")

from fastapi.testclient import TestClient

from orbit import db
from orbit.api import app

AUTH = ("owner", "testpass123")
client = TestClient(app)


def test_db_tables_create_and_crud():
    db.init_db()
    db.add_watch("TCS", "core holding")
    assert any(w["symbol"] == "TCS" for w in db.list_watchlist())
    db.add_note("TCS", "watch margins")
    assert db.list_notes("TCS")
    db.add_alert("TCS", "above", 4000.0)
    assert db.list_alerts("TCS")
    db.add_snapshot("TCS", "t1", {"x": 1})
    assert db.list_snapshots("TCS")


def test_suggest_and_overview_with_imported_stock():
    db.init_db()
    rows = []
    price = 100.0
    for i in range(120):
        price *= 1.001
        d = f"2025-{(i // 28) + 1:02d}-{(i % 28) + 1:02d}"
        rows.append({
            "dataset": "market_daily", "symbol": "ZZTEST", "observation_date": d,
            "record_key": d, "source": "test_csv", "source_group": "csv_import",
            "quality_status": "single_source", "quality_flags": [],
            "licence_reference": "test",
            "payload": {"symbol": "ZZTEST", "session_date": d, "open": price,
                        "high": price * 1.01, "low": price * 0.99, "close": price,
                        "adj_close": price, "volume": 1000 + i},
        })
    db.save_records(rows)
    r = client.get("/api/suggest?q=ZZ", auth=AUTH)
    assert r.status_code == 200 and "ZZTEST" in r.json()["suggestions"]
    r = client.get("/api/overview", auth=AUTH)
    assert r.status_code == 200
    assert any(s["symbol"] == "ZZTEST" for s in r.json()["stocks"])
    r = client.get("/api/export/ZZTEST.csv", auth=AUTH)
    assert r.status_code == 200 and "session_date" in r.text


def test_watch_alert_note_snapshot_endpoints():
    r = client.post("/api/watchlist", json={"symbol": "INFY", "note": "test"}, auth=AUTH)
    assert r.status_code == 200
    r = client.get("/api/watchlist", auth=AUTH)
    assert any(w["symbol"] == "INFY" for w in r.json()["watchlist"])
    r = client.post("/api/alerts", json={"symbol": "ZZTEST", "condition": "above", "target": 1.0}, auth=AUTH)
    assert r.status_code == 200
    r = client.get("/api/alerts", auth=AUTH)
    assert r.json()["alerts"]
    r = client.post("/api/notes", json={"symbol": "ZZTEST", "note": "momentum building"}, auth=AUTH)
    assert r.status_code == 200
    r = client.get("/api/notes/ZZTEST", auth=AUTH)
    assert r.json()["notes"]
    r = client.post("/api/snapshots", json={"symbol": "ZZTEST", "title": "smoke"}, auth=AUTH)
    assert r.status_code == 200
    r = client.get("/api/snapshots?symbol=ZZTEST", auth=AUTH)
    assert r.json()["snapshots"]


def test_kronos_guards_and_catalog():
    from orbit.kronos_model import kronos_forecast, model_catalog
    cat = model_catalog()
    assert cat["recommended_optional"][0]["name"].startswith("Kronos")
    assert "MIT" in cat["recommended_optional"][0]["license"]
    # No history -> clean unavailable, never an exception
    r = kronos_forecast("NOSUCHSTOCK")
    assert r["available"] is False
    # Endpoint returns catalog without needing the package installed
    resp = client.get("/api/models/catalog", auth=AUTH)
    assert resp.status_code == 200
    resp = client.get("/api/models/kronos/NOSUCHSTOCK", auth=AUTH)
    assert resp.status_code == 200 and resp.json()["available"] is False


def test_screener_wide_import_melts_to_periods():
    csv_text = (
        "Metric,Mar 2022,Mar 2023,Mar 2024,Mar 2025\n"
        "Sales,1,00,000,1,20,000,1,50,000,1,80,000\n"
        "Operating Profit,20,000,24,000,30,000,36,000\n"
        "Net Profit,12,000,15,000,20,000,25,000\n"
        "Total Debt,40,000,35,000,30,000,25,000\n"
    )
    # Numbers with Indian-format commas arrive quoted in real CSVs; the
    # importer strips commas, so also test the plain quoted form.
    import io as _io
    buf = _io.StringIO()
    import csv as _csv
    w = _csv.writer(buf)
    w.writerow(["Metric", "Mar 2022", "Mar 2023", "Mar 2024", "Mar 2025"])
    w.writerow(["Sales", "1,00,000", "1,20,000", "1,50,000", "1,80,000"])
    w.writerow(["Operating Profit", "20,000", "24,000", "30,000", "36,000"])
    w.writerow(["Net Profit", "12,000", "15,000", "20,000", "25,000"])
    r = client.post("/api/import-csv",
                    data={"dataset": "screener_financials", "source": "Screener export SBIN",
                          "licence_reference": "personal research; Screener terms: viewing only",
                          "symbol": "SBIN"},
                    files={"file": ("screener.csv", buf.getvalue().encode(), "text/csv")},
                    auth=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["saved"] >= 4
    recs = db.get_records("financials", "SBIN", limit=20)
    periods = {x["payload"]["period_end"]: x["payload"] for x in recs}
    assert "2025-03-31" in periods
    assert periods["2025-03-31"]["revenue"] == 180000.0
    assert periods["2025-03-31"]["net_profit"] == 25000.0
    assert all(any("screener" in f.lower() for f in x["quality_flags"]) for x in recs)


def test_health_bars_benchmarked_and_honest():
    db.init_db()
    from orbit.healthbars import health_bars
    # ZZTEST financials were imported by the screener test above (if order
    # differs, import here idempotently via db directly).
    if not db.get_records("financials", "ZZTEST", limit=1):
        db.save_records([{
            "dataset": "financials", "symbol": "ZZTEST", "observation_date": "2025-03-31",
            "record_key": "2025-03-31", "source": "test", "source_group": "test",
            "quality_status": "imported_unverified", "quality_flags": [], "licence_reference": "test",
            "payload": {"symbol": "ZZTEST", "period_end": "2025-03-31", "revenue": 180000.0,
                        "operating_profit": 36000.0, "net_profit": 25000.0, "total_debt": 25000.0,
                        "operating_cash_flow": 27000.0},
        }])
    h = health_bars("ZZTEST")
    assert h["available"] is True
    bars = {b["key"]: b for b in h["bars"]}
    assert set(bars) == {"stock_health", "bankruptcy_risk", "cash_flow"}
    assert 0 <= bars["stock_health"]["score_0_100"] <= 100
    assert 0 <= bars["bankruptcy_risk"]["score_0_100"] <= 100
    assert bars["bankruptcy_risk"]["limits"]  # Altman caveat always present
    assert "Altman's Z-score" in bars["bankruptcy_risk"]["limits"]
    comps = bars["stock_health"]["components"]
    assert all("industry_average" in c and "own_history_median" in c and c["formula"] for c in comps)
    # No statements -> honest unavailable, never invented numbers
    h2 = health_bars("NOSUCHCO")
    assert h2["available"] is False
    r = client.get("/api/healthbars/ZZTEST", auth=AUTH)
    assert r.status_code == 200


def test_delete_symbol_clears_everything():
    r = client.delete("/api/data/ZZTEST", auth=AUTH)
    assert r.status_code == 200 and r.json()["records_deleted"] >= 120
    assert not db.get_records("market_daily", "ZZTEST", limit=5)
    r = client.get("/api/export/ZZTEST.csv", auth=AUTH)
    assert r.status_code == 404

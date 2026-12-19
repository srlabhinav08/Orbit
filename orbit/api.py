"""Private single-user ORBIT API and dashboard."""
import csv
import io
import os
import re
import json
import hashlib
import secrets
import logging
from fastapi import FastAPI, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field
from . import db
from .agent import RetrievalAgent
from .analysis import analyse
from .archive import sync_public_archive
from .features import discover_patterns, score_text, ai_model, explain_variable
from .kronos_model import kronos_forecast, model_catalog
from .healthbars import health_bars
from .quality import validate_rows

app=FastAPI(title="ORBIT Private Research",version="1.0.0")
security=HTTPBasic()
agent=RetrievalAgent()


@app.on_event("startup")
def startup():
    db.init_db()


def require_owner(credentials:HTTPBasicCredentials=Depends(security)):
    expected_user=os.getenv("ORBIT_USERNAME","owner")
    expected_password=os.getenv("ORBIT_PASSWORD","")
    if not expected_password:
        raise HTTPException(503,"ORBIT_PASSWORD is not configured on the server.")
    ok_user=secrets.compare_digest(credentials.username.encode(),expected_user.encode())
    ok_password=secrets.compare_digest(credentials.password.encode(),expected_password.encode())
    if not (ok_user and ok_password):
        raise HTTPException(401,"Incorrect ORBIT login.",headers={"WWW-Authenticate":"Basic"})
    return credentials.username


class AcquireRequest(BaseModel):
    symbols:list[str]=Field(min_length=1,max_length=30)
    exchange:str="nse"
    lookback_days:int=Field(default=1825,ge=30,le=3650)
    datasets:list[str]=Field(default_factory=lambda:["market_daily","financials","events","instruments","macro_context"])


@app.get("/health")
def health():
    return {"status":"ok","service":"orbit-private","version":"1.0.0"}


@app.get("/",response_class=HTMLResponse)
def dashboard(user:str=Depends(require_owner)):
    return HTML


@app.get("/api/status")
def status(user:str=Depends(require_owner)):
    return db.status_summary()


@app.get("/api/source-catalog")
def source_catalog(user: str = Depends(require_owner)):
    return {
        "market_data": [
            {"name": "TejHQ", "access": "keyless daily EOD; optional free key",
             "datasets": ["daily prices", "corporate actions", "delivery when keyed"],
             "terms": "https://tejhq.dev/data-terms",
             "note": "Personal-use data service; it does not hold an NSE/BSE exchange licence."},
            {"name": "Yahoo Finance via yfinance", "access": "no API key",
             "datasets": ["daily prices", "financial statement aggregates", "company metadata"],
             "terms": "https://github.com/ranaroussi/yfinance#legal-stuff",
             "note": "Unofficial client, intended for personal use; rate limits and missing fields can occur."},
            {"name": "GitHub Indian-market archive", "access": "public files",
             "datasets": ["company directory", "corporate actions", "FII/DII flows", "macro", "indices"],
             "terms": "https://github.com/aswinv90/indian-market-historical-data/blob/main/LICENSE",
             "note": "Personal/non-commercial licence; price and index history is Yahoo-derived, not independent corroboration."}
        ],
        "macro": [{"name": "World Bank WDI", "access": "public API", "terms": "https://datahelpdesk.worldbank.org/knowledgebase/articles/889392"}]
    }


@app.post("/api/sync-public")
async def sync_public(force: bool = Query(False), user: str = Depends(require_owner)):
    try:
        return await sync_public_archive(force=force)
    except Exception as exc:
        logging.exception("ORBIT public dataset sync failed")
        raise HTTPException(502, "Public dataset sync failed safely: " + type(exc).__name__)


@app.post("/api/acquire")
async def acquire(body:AcquireRequest,user:str=Depends(require_owner)):
    symbols=list(dict.fromkeys(s.strip().upper() for s in body.symbols if s.strip()))
    if not symbols:
        raise HTTPException(422,"Enter at least one ticker symbol.")
    if body.exchange.lower() not in ("nse","bse"):
        raise HTTPException(422,"Exchange must be nse or bse.")
    try:
        return await agent.acquire(symbols,body.exchange.lower(),body.lookback_days,body.datasets)
    except Exception as exc:
        logging.exception("ORBIT acquisition agent failed")
        raise HTTPException(502,"Acquisition agent failed safely: "+type(exc).__name__)


@app.get("/api/data")
def data(dataset:str=Query("market_daily"),symbol:str|None=None,source:str|None=None,
         limit:int=Query(5000,ge=1,le=20000),user:str=Depends(require_owner)):
    return db.get_records(dataset,symbol,limit,source)


@app.get("/api/analysis/{symbol}")
def analysis(symbol:str,user:str=Depends(require_owner)):
    return analyse(symbol)


class NewsletterItem(BaseModel):
    title:str=Field(default="",max_length=500)
    body:str=Field(min_length=1,max_length=200000)
    summary:str=Field(default="",max_length=20000)
    source:str=Field(default="pasted_newsletter",max_length=120)
    published_at:str=Field(default="",max_length=40)
    symbols:list[str]=Field(default_factory=list,max_length=20)


@app.post("/api/newsletters")
def add_newsletter(item:NewsletterItem,user:str=Depends(require_owner)):
    """Store newsletter/email text; the agent mines sentiment/topics/symbol mentions."""
    import hashlib as _h
    from datetime import date as _d
    published=item.published_at.strip()[:10] or _d.today().isoformat()
    text=(item.title+" "+item.body)[:200000]
    sentiment,topic,terms=score_text(text)
    mentions=sorted({s.strip().upper() for s in item.symbols if s.strip()}) or None
    payload={"title":item.title,"body":item.body[:200000],"summary":item.summary,
             "source":item.source,"published_at":published,
             "sentiment":sentiment,"topic":topic,"salient_terms":terms,
             "mentioned_symbols":mentions}
    key=_h.sha256((published+"|"+item.title+"|"+item.body[:2000]).encode()).hexdigest()[:24]
    targets=mentions or [""]
    saved=0
    for symbol in targets:
        saved+=db.save_records([{
            "dataset":"newsletters","symbol":symbol,"observation_date":published,
            "record_key":key,"source":item.source,"source_group":"newsletter_import",
            "quality_status":"imported_unverified",
            "quality_flags":["free_text_mined_by_lexicon_not_llm_verified"],
            "licence_reference":"operator-supplied newsletter text (personal research)",
            "payload":payload}])
    return {"saved":saved,"symbols":targets,"sentiment":sentiment,"topic":topic,
            "salient_terms":terms,
            "note":"Sentiment/topics are deterministic lexicon features, not an LLM opinion."}


@app.get("/api/agent/discover/{symbol}")
def agent_discover(symbol:str,user:str=Depends(require_owner)):
    return discover_patterns(symbol)


@app.get("/api/agent/model/{symbol}")
def agent_model(symbol:str,user:str=Depends(require_owner)):
    return ai_model(symbol)


@app.get("/api/healthbars/{symbol}")
def healthbars(symbol:str,user:str=Depends(require_owner)):
    return health_bars(symbol)


@app.get("/api/agent/explain/{variable}")
def agent_explain(variable:str,user:str=Depends(require_owner)):
    return explain_variable(variable)


@app.get("/api/models/catalog")
def models_catalog(user:str=Depends(require_owner)):
    return model_catalog()


@app.get("/api/models/kronos/{symbol}")
def models_kronos(symbol:str, variant:str=Query("mini"), horizon:int=Query(21,ge=1,le=126),
                  samples:int=Query(8,ge=1,le=32), user:str=Depends(require_owner)):
    return kronos_forecast(symbol, variant=variant, horizon=horizon, samples=samples)


# --- Everyday stock-app tools: suggest, overview, watchlist, alerts, notes, snapshots, export, delete ---

KNOWN_TICKERS = ["RELIANCE","TCS","INFY","HDFCBANK","ICICIBANK","SBIN","BHARTIARTL","ITC","HINDUNILVR","BAJFINANCE",
 "KOTAKBANK","LT","SUNPHARMA","TATASTEEL","AXISBANK","MARUTI","TITAN","ULTRACEMCO","WIPRO","NTPC","POWERGRID",
 "ADANIPORTS","ASIANPAINT","NESTLEIND","HCLTECH","INDUSINDBK","COALINDIA","ONGC","JSWSTEEL","GRASIM","M&M","TATAMOTORS",
 "BPCL","DIVISLAB","DRREDDY","EICHERMOT","HEROMOTOCO","HINDALCO","SBILIFE","BAJAJFINSV","BRITANNIA","CIPLA",
 "ADANIENT","TATACOMM","ZEEL","BANKBARODA","PNB","CANBK","IDFCFIRSTB","PAYTM","ZOMATO","NYKAA","POLICYBZR",
 "IDEA","SAIL","VEDL","NMDC","GAIL","IOC","HINDPETRO","MOTHERSON","BOSCHLTD","DABUR","MARICO","UBL","PAGEIND",
 "PIIND","ABBOTINDIA","ALKEM","APOLLOHOSP","AUROPHARMA","BALKRISIND","BANDHANBNK","BATAINDIA","BEL","BERGEPAINT",
 "BIOCON","CANFIN","CHOLAFIN","COLPAL","CONCOR","COROMANDEL","CUB","DALMIASUG","ESCORTS","FEDERALBNK","GLENMARK",
 "GODREJCP","HDFCLIFE","HAVELLS","ICICIPRULI","INDIGO","INDUSTOWER","INOX","IRCTC","JUBLFOOD","LAURUSLABS",
 "LICI","LUPIN","MANKIND","MAXHEALTH","MCDOWELL-N","MFSL","MOTHERSUMI","MRF","NAUKRI","NHPC","OBEROIRLTY",
 "OFSS","PETRONET","PFIZER","PIDILITIND","PRESTIGE","PVRINOX","RAMCOCEM","SAIL","SHREECEM","SIEMENS","SRTRANSFIN",
 "SUNTV","SYNGENE","TATACHEM","TITAGARH","TRENT","TTKPRESTIG","UPL","VEDL","VOLTAS","ZYDUSLIFE"]

def _overview_row(symbol):
    from .features import _series
    from .analysis import _technical_metrics
    rows = _series(symbol)
    if not rows:
        return None
    payloads = [dict(r) for r in rows]
    for r in payloads:
        r.setdefault("session_date", r.get("session_date") or "")
    metrics, _ = _technical_metrics(payloads)
    m = ai_model(symbol)
    last = payloads[-1]
    return {
        "symbol": symbol,
        "company": (db.get_records("instruments", symbol, limit=1) or [{}])[0].get("payload", {}).get("company_name", "") if db.get_records("instruments", symbol, limit=1) else "",
        "last_close": metrics.get("latest_close") or last.get("close"),
        "last_session": last.get("session_date"),
        "return_1m_pct": metrics.get("return_1m_pct"),
        "return_3m_pct": metrics.get("return_3m_pct"),
        "rsi_14": metrics.get("rsi_14"),
        "volatility_20d": metrics.get("volatility_20d_annual_pct"),
        "ai_score": (m.get("combined_score") if isinstance(m, dict) else None),
        "ai_verdict": (m.get("verdict") if isinstance(m, dict) else None),
        "sessions": len(rows),
        "source": "verified consensus" if rows and str(rows[0].get("_source") or "") == "ORBIT_CONSENSUS" else (rows[0].get("_source") if rows else ""),
    }

@app.get("/api/suggest")
def suggest(q: str = Query("", max_length=40), user: str = Depends(require_owner)):
    q = (q or "").strip().upper()
    pool = sorted(set(KNOWN_TICKERS) | set(db.distinct_symbols()) | {w["symbol"] for w in db.list_watchlist()})
    if not q:
        return {"suggestions": pool[:20]}
    starts = [s for s in pool if s.startswith(q)]
    contains = [s for s in pool if q in s and s not in starts]
    return {"suggestions": (starts + contains)[:15]}

@app.get("/api/overview")
def overview(user: str = Depends(require_owner)):
    symbols = db.distinct_symbols()
    # Only symbols that actually have price rows
    priced = []
    for s in symbols:
        if db.get_records("market_daily", s, limit=1):
            priced.append(s)
    rows = []
    for s in priced:
        try:
            r = _overview_row(s)
        except Exception:
            r = None
        if r:
            rows.append(r)
    return {"count": len(rows), "stocks": rows,
            "note": "One row per stock you have data for. AI score blends variables weighted by how reliably they predicted returns out-of-sample — a historical summary, not a forecast."}

@app.get("/api/export/{symbol}.csv")
def export_csv(symbol: str, user: str = Depends(require_owner)):
    symbol = symbol.strip().upper()
    recs = db.get_records("market_daily", symbol, limit=50000)
    if not recs:
        raise HTTPException(404, "No price data stored for " + symbol)
    from fastapi.responses import PlainTextResponse
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["session_date","symbol","open","high","low","close","adj_close","volume","source","quality_status"])
    for r in sorted(recs, key=lambda x: x.get("observation_date") or ""):
        p = r["payload"]
        w.writerow([p.get("session_date") or r.get("observation_date"), symbol, p.get("open"), p.get("high"), p.get("low"),
                    p.get("close"), p.get("adj_close"), p.get("volume"), r.get("source"), r.get("quality_status")])
    return PlainTextResponse(out.getvalue(), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{symbol}.csv"'})

@app.delete("/api/data/{symbol}")
def delete_symbol(symbol: str, user: str = Depends(require_owner)):
    deleted = db.delete_symbol_data(symbol)
    return {"symbol": symbol.strip().upper(), "records_deleted": deleted,
            "note": "All stored rows, watchlist entry, alerts, notes and snapshots for this symbol were removed. This cannot be undone — re-fetch or re-import to restore."}

class WatchIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    note: str = Field(default="", max_length=500)

@app.get("/api/watchlist")
def get_watch(user: str = Depends(require_owner)):
    return {"watchlist": db.list_watchlist()}

@app.post("/api/watchlist")
def post_watch(body: WatchIn, user: str = Depends(require_owner)):
    return db.add_watch(body.symbol, body.note)

@app.delete("/api/watchlist/{symbol}")
def del_watch(symbol: str, user: str = Depends(require_owner)):
    return {"deleted": db.remove_watch(symbol)}

class AlertIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    condition: str = Field(pattern="^(above|below)$")
    target: float = Field(gt=0)

@app.get("/api/alerts")
def get_alerts(user: str = Depends(require_owner)):
    from .features import _series
    out = []
    for a in db.list_alerts():
        rows = _series(a["symbol"])
        last = None
        if rows:
            last = rows[-1].get("adj_close") or rows[-1].get("close")
        triggered = False
        if last is not None:
            triggered = (a["condition"] == "above" and float(last) >= float(a["target"])) or \
                        (a["condition"] == "below" and float(last) <= float(a["target"]))
        out.append({**a, "last_close": last, "triggered_now": triggered})
    return {"alerts": out}

@app.post("/api/alerts")
def post_alert(body: AlertIn, user: str = Depends(require_owner)):
    return db.add_alert(body.symbol, body.condition, body.target)

@app.delete("/api/alerts/{alert_id}")
def del_alert(alert_id: int, user: str = Depends(require_owner)):
    return {"deleted": db.delete_alert(alert_id)}

class NoteIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    note: str = Field(min_length=1, max_length=5000)

@app.get("/api/notes/{symbol}")
def get_notes(symbol: str, user: str = Depends(require_owner)):
    return {"notes": db.list_notes(symbol)}

@app.post("/api/notes")
def post_note(body: NoteIn, user: str = Depends(require_owner)):
    return db.add_note(body.symbol, body.note)

@app.delete("/api/notes/{note_id}")
def del_note(note_id: int, user: str = Depends(require_owner)):
    return {"deleted": db.delete_note(note_id)}

class SnapshotIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    title: str = Field(default="", max_length=200)

@app.get("/api/snapshots")
def get_snaps(symbol: str | None = None, user: str = Depends(require_owner)):
    return {"snapshots": db.list_snapshots(symbol)}

@app.post("/api/snapshots")
def post_snap(body: SnapshotIn, user: str = Depends(require_owner)):
    sym = body.symbol.strip().upper()
    payload = {"analysis": analyse(sym), "ai_model": ai_model(sym)}
    title = body.title.strip() or ("Snapshot " + sym + " " + (payload["analysis"].get("last_session") or ""))
    db.add_snapshot(sym, title, payload)
    return {"saved": True, "symbol": sym, "title": title}

@app.delete("/api/snapshots/{snap_id}")
def del_snap(snap_id: int, user: str = Depends(require_owner)):
    return {"deleted": db.delete_snapshot(snap_id)}


@app.post("/api/import-csv")
async def import_csv(dataset:str=Form(...),source:str=Form(...),source_url:str=Form(""),
    licence_reference:str=Form(...),symbol:str=Form(""),file:UploadFile=File(...),user:str=Depends(require_owner)):
    allowed={"market_daily","financials","ownership","events","macro_context","newsletters","screener_financials"}
    if dataset not in allowed:
        raise HTTPException(422,"Unsupported dataset family.")
    source=source.strip()[:120]
    if not source or not licence_reference.strip():
        raise HTTPException(422,"Source and licence reference are required.")
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(422,"Upload a CSV file.")
    content=await file.read()
    if len(content)>20*1024*1024:
        raise HTTPException(413,"CSV must be 20 MB or smaller.")
    try:
        raw_rows=list(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    except Exception as exc:
        raise HTTPException(422,"CSV parse failed: "+type(exc).__name__)
    if not raw_rows:
        raise HTTPException(422,"CSV contains no data rows.")
    if len(raw_rows)>50000:
        raise HTTPException(413,"CSV is limited to 50,000 data rows.")

    aliases={
        "ticker":"symbol","trading_symbol":"symbol","date":"session_date",
        "quarter":"quarter_end","quarter_ending":"quarter_end",
        "promoter":"promoter_pct","promoter_holding":"promoter_pct",
        "promoter_shareholding":"promoter_pct","fii":"fpi_pct","fpi":"fpi_pct",
        "fii_holding":"fpi_pct","fpi_holding":"fpi_pct","dii":"dii_pct",
        "dii_holding":"dii_pct","public":"public_pct","public_holding":"public_pct",
        "public_shareholding":"public_pct","pledged":"pledged_promoter_pct",
        "promoter_pledged":"pledged_promoter_pct","total_revenue":"revenue",
        "total_income":"revenue","operating_income":"operating_profit",
        "net_income":"net_profit","cash_from_operations":"operating_cash_flow",
        "operating_cashflow":"operating_cash_flow","total_borrowings":"total_debt",
        "financial_year_end":"period_end","ex_date":"event_date",
        "purpose":"title","action_type":"event_type"
    }

    def norm_key(key):
        key=re.sub(r"[^a-z0-9]+","_",str(key).strip().lower()).strip("_")
        return aliases.get(key,key)

    def stable_key(row):
        raw=json.dumps(row,sort_keys=True,ensure_ascii=False,default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    rows=[{norm_key(k):v for k,v in row.items() if k is not None} for row in raw_rows]
    if symbol.strip():
        for row in rows:
            row.setdefault("symbol",symbol.strip().upper())
    writes=[]
    invalid_count=0

    if dataset=="market_daily":
        symbols={str(row.get("symbol") or "").upper() for row in rows}
        symbols.discard("")
        if not symbols:
            # Single-stock exports (Yahoo/NSE) often omit the symbol column.
            declared=str((next(iter(raw_rows),{}) or {}).get("_declared_symbol") or "").strip()
            fallback=(declared or (source or "").strip().upper().split()[-1] if source else "")
            if not fallback or not re.fullmatch(r"[A-Z0-9&.\-]{1,30}",fallback):
                raise HTTPException(422,"Market CSV needs a symbol column, or a source name ending in the ticker (e.g. 'My CSV import TCS').")
            symbols={fallback}
            for row in rows:
                row.setdefault("symbol",fallback)
        for symbol in symbols:
            subset=[row for row in rows if str(row.get("symbol") or "").upper()==symbol]
            valid,invalid=validate_rows(subset,symbol,source)
            invalid_count+=len(invalid)
            for row in valid:
                payload=dict(row,import_source_url=source_url,licence_reference=licence_reference)
                writes.append({
                    "dataset":dataset,"symbol":symbol,
                    "observation_date":row["session_date"],"record_key":row["session_date"],
                    "source":source,"source_group":"csv_import",
                    "quality_status":"single_source",
                    "quality_flags":["manual_csv_import_not_cross_verified"],
                    "licence_reference":licence_reference,"payload":payload
                })
            for item in invalid:
                raw=item["raw"] if isinstance(item["raw"],dict) else {"value":str(item["raw"])}
                obs=str(raw.get("session_date") or raw.get("date") or "")[:10]
                writes.append({
                    "dataset":dataset,"symbol":symbol,"observation_date":obs,
                    "record_key":obs+":"+stable_key(raw),
                    "source":source+"_quarantine","source_group":"csv_import",
                    "quality_status":"invalid","quality_flags":item["flags"],
                    "licence_reference":licence_reference,"payload":raw
                })
    elif dataset=="screener_financials":
        # User-exported Screener-style wide table: first column = metric name,
        # remaining columns = periods ("Mar 2023", "2024", "TTM"...). Melted
        # into one financials record per period. The file must come from the
        # operator's own Screener view/export — ORBIT never scrapes Screener
        # (its terms allow personal viewing only, no copying/mirroring).
        from .quality import parse_session_date as _psd
        if not rows or len(rows[0]) < 2:
            raise HTTPException(422,"Screener-style table needs a metric column plus at least one period column.")
        metric_col = next(iter(rows[0].keys()))
        sym = str(symbol.strip().upper() or "")
        if not sym:
            # Fall back to a symbol cell if present, else the source name's last token.
            cand = str(rows[0].get("symbol") or rows[0].get("ticker") or "").strip().upper()
            sym = cand or (source.strip().upper().split()[-1] if source.strip() else "")
            if not re.fullmatch(r"[A-Z0-9&.\-]{1,30}", sym or ""):
                raise HTTPException(422,"Screener import needs the ticker: set the default-symbol field (e.g. TCS).")
        period_cols = [c for c in rows[0].keys() if c != metric_col]
        by_period = {}
        for row in rows:
            metric = str(row.get(metric_col) or "").strip()
            if not metric:
                continue
            for col in period_cols:
                raw_val = row.get(col)
                val = None
                if raw_val not in (None, ""):
                    try:
                        val = float(str(raw_val).replace(",","").replace("₹","").replace("%","").strip())
                    except ValueError:
                        val = None
                if val is None:
                    continue
                # Period label -> period_end date
                label = str(col).strip()
                m4 = re.search(r"(19|20)\d{2}", label)
                year = int(m4.group(0)) if m4 else None
                if re.search(r"mar", label, re.I) or (year and not re.search(r"jun|sep|dec|TTM", label, re.I)):
                    period_end = f"{year}-03-31" if year else label
                elif re.search(r"jun", label, re.I):
                    period_end = f"{year}-06-30"
                elif re.search(r"sep", label, re.I):
                    period_end = f"{year}-09-30"
                elif re.search(r"dec", label, re.I):
                    period_end = f"{year}-12-31"
                else:
                    period_end = (_psd(label) or label)[:10]
                rec = by_period.setdefault(period_end, {"symbol": sym, "period_end": period_end,
                                                        "period_type": "quarterly" if re.search(r"jun|sep|dec", label, re.I) else "annual",
                                                        "statement_basis": "user_supplied_screener_export_unverified"})
                low = metric.lower()
                if any(k in low for k in ("sales", "revenue", "total income")) and "revenue" not in rec:
                    rec["revenue"] = val
                elif any(k in low for k in ("operating profit", "ebit")) and "operating_profit" not in rec:
                    rec["operating_profit"] = val
                elif any(k in low for k in ("net profit", "profit after tax", "pat")) and "net_profit" not in rec:
                    rec["net_profit"] = val
                elif any(k in low for k in ("total debt", "borrowings", "debt")) and "total_debt" not in rec:
                    rec["total_debt"] = val
                elif any(k in low for k in ("cash flow", "operating cash")) and "operating_cash_flow" not in rec:
                    rec["operating_cash_flow"] = val
                rec.setdefault("raw_metrics", {})[metric] = val
        if not by_period:
            raise HTTPException(422,"No numeric period values found in the Screener-style table.")
        for period_end, rec in sorted(by_period.items()):
            payload = dict(rec, import_source_url=source_url, licence_reference=licence_reference)
            writes.append({
                "dataset": "financials", "symbol": sym, "observation_date": period_end[:10],
                "record_key": period_end[:10], "source": source, "source_group": "screener_export",
                "quality_status": "imported_unverified",
                "quality_flags": ["user_supplied_screener_export_check_against_filing",
                                  "screener_terms_personal_viewing_only_no_mirroring_or_redistribution"],
                "licence_reference": licence_reference, "payload": payload
            })
    elif dataset=="newsletters":
        for row in rows:
            text=" ".join(str(row.get(k) or "") for k in ("title","body","summary","text","content"))
            if not text.strip():
                continue
            sentiment,topic,terms=score_text(text)
            row.update(sentiment=sentiment,topic=topic,salient_terms=terms)
            published=str(row.get("published_at") or row.get("date") or row.get("session_date") or "")[:10]
            symbol=str(row.get("symbol") or row.get("ticker") or "").upper()
            payload=dict(row,import_source_url=source_url,licence_reference=licence_reference)
            writes.append({
                "dataset":dataset,"symbol":symbol,"observation_date":published,
                "record_key":stable_key(row),"source":source,"source_group":"csv_import",
                "quality_status":"imported_unverified",
                "quality_flags":["free_text_mined_by_lexicon_not_llm_verified"],
                "licence_reference":licence_reference,"payload":payload
            })
    else:
        for row in rows:
            symbol=str(row.get("symbol") or "INDIA").upper()
            supplied_date=str(row.get("period_end") or row.get("quarter_end")
                               or row.get("event_date") or row.get("session_date")
                               or row.get("year") or "")
            if dataset=="financials":
                row.setdefault("period_end", supplied_date)
            elif dataset=="ownership":
                row.setdefault("quarter_end", supplied_date)
            elif dataset=="events":
                row.setdefault("event_date", supplied_date)
            obs=str(row.get("period_end") or row.get("quarter_end")
                    or row.get("event_date") or row.get("year") or supplied_date)
            if dataset=="events":
                key=stable_key(row)
            elif dataset=="macro_context":
                key=str(row.get("indicator_code") or row.get("indicator") or "macro")+":"+obs
            else:
                key=obs or stable_key(row)
            payload=dict(row,import_source_url=source_url,licence_reference=licence_reference)
            writes.append({
                "dataset":dataset,"symbol":symbol,"observation_date":obs[:10],
                "record_key":key,"source":source,"source_group":"csv_import",
                "quality_status":"imported_unverified",
                "quality_flags":["schema_imported_values_and_dataset_licence_need_review"],
                "licence_reference":licence_reference,"payload":payload
            })
    saved=db.save_records(writes)
    return {
        "saved":saved,"invalid_rows":invalid_count,"dataset":dataset,
        "source":source,"source_url":source_url,"licence_reference":licence_reference,
        "note":"Imported market prices stay source-labelled and are not inserted into the verified consensus series. Other imported records remain unverified until reviewed."
    }


HTML="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ORBIT | Private Research, Explained Simply</title>
<style>
/* Palette: black, dark blue, purple, white. Red reserved for negative/down signals only. */
:root{color-scheme:dark;--bg:#05070d;--panel:#0a0f1e;--panel2:#0d1328;--line:#1d2a4a;--ink:#ffffff;--muted:#9fb0d0;--faint:#64769c;--purple:#7c5cff;--purple-soft:#2a2150;--blue:#16264d;--red:#ff4d4d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px Inter,system-ui,-apple-system,sans-serif;line-height:1.5}
main{max-width:1240px;margin:auto;padding:30px 20px 60px}
.eyebrow{letter-spacing:.24em;color:var(--purple);font-size:11px;font-weight:700}
h1{font-size:36px;margin:8px 0 6px;letter-spacing:-.01em}h2{font-size:20px;margin:2px 0 8px}h3{font-size:15px;margin:20px 0 8px;color:var(--ink)}
.lead{color:var(--muted);max-width:760px}
.muted{color:var(--muted)}.small{font-size:12.5px}.tiny{font-size:11.5px;color:var(--faint)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:20px;margin:14px 0}
.controls{display:flex;gap:9px;flex-wrap:wrap;align-items:stretch}
.controls input,.controls select,textarea{background:var(--bg);color:var(--ink);border:1px solid var(--line);border-radius:10px;padding:12px;min-width:150px;flex:1;font-size:14px}
.controls input:focus,.controls select:focus,textarea:focus{outline:2px solid var(--purple);outline-offset:-1px}
button{border:1px solid var(--purple);background:var(--purple);color:#fff;font-weight:700;border-radius:10px;padding:12px 18px;cursor:pointer;font-size:14px;transition:background .15s,transform .05s}
button:hover{background:#6a4bf0}button:active{transform:translateY(1px)}button:disabled{opacity:.45;cursor:wait}
button.ghost{background:transparent;color:var(--ink);border-color:var(--line)}button.ghost:hover{border-color:var(--purple);background:var(--purple-soft)}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px}
.columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:10px}
.card{background:var(--panel2);border:1px solid var(--line);border-radius:12px;padding:15px}
.card .key{font-size:12px;color:var(--muted);font-weight:600}
.card .value{font-size:22px;font-weight:800;margin-top:5px}
.card .why{font-size:12.5px;color:var(--faint);margin-top:6px}
.pos{color:#fff}.neg{color:var(--red)}.accent{color:var(--purple)}
.bar{height:8px;background:var(--blue);border-radius:99px;overflow:hidden;margin-top:8px}
.bar>i{display:block;height:100%;background:var(--purple);border-radius:99px}
.bar.neg>i{background:var(--red)}
.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:var(--muted);font-weight:600;padding:9px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:top}
pre{white-space:pre-wrap;overflow-wrap:anywhere;color:var(--muted);font-size:12px;max-height:300px;overflow:auto;background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:10px}
label{display:block;color:var(--muted);font-size:12.5px;margin:12px 0 4px;font-weight:600}
.badge{display:inline-block;background:var(--purple-soft);color:#cfc3ff;border:1px solid var(--line);border-radius:99px;padding:3px 11px;font-size:11px;font-weight:700;letter-spacing:.04em}
.badge.new{background:var(--blue);color:#fff}
.section-title{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.steps{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin:12px 0}
.step{background:var(--panel2);border:1px solid var(--line);border-radius:12px;padding:13px 15px}
.step b{color:var(--purple)}
details{background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:10px 13px;margin-top:8px}
summary{cursor:pointer;font-weight:700;font-size:13px}summary:hover{color:var(--purple)}
.formula{font-family:ui-monospace,Menlo,monospace;font-size:12.5px;background:var(--blue);border-radius:8px;padding:9px 11px;margin-top:8px;color:#dbe4ff;overflow-wrap:anywhere}
.chart-tip{position:absolute;pointer-events:none;background:var(--purple-soft);border:1px solid var(--purple);color:#fff;border-radius:8px;padding:7px 10px;font-size:12px;display:none;white-space:nowrap;z-index:5}
.chartwrap{position:relative}
.score{font-size:44px;font-weight:900;line-height:1}
.suggest{position:relative;flex:1;min-width:150px}
.suggest-box{position:absolute;left:0;right:0;top:calc(100% + 6px);background:var(--panel2);border:1px solid var(--line);border-radius:12px;overflow:hidden;z-index:30;box-shadow:0 14px 34px rgba(0,0,0,.55)}
.suggest-box button{width:100%;text-align:left;background:transparent;border:0;border-bottom:1px solid var(--line);border-radius:0;padding:10px 14px;color:var(--ink);font-weight:600}
.suggest-box button:last-child{border-bottom:0}
.suggest-box button:hover,.suggest-box button:focus{background:var(--purple-soft)}
.rangebar{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
.rangebar button{padding:7px 13px;font-size:12.5px;border-radius:99px}
.rangebar button.active{background:var(--purple)}
table.stocks td:first-child{font-weight:800}
.chip{display:inline-block;background:var(--blue);border:1px solid var(--line);border-radius:99px;padding:3px 10px;font-size:11.5px;margin:2px 3px 2px 0}
.warnbox{border:1px solid var(--red);background:rgba(255,60,60,.08);border-radius:12px;padding:12px 15px;color:#ffd7d7;font-size:13px;margin:10px 0}
.iconbtn{padding:7px 12px;font-size:12.5px}
@media(max-width:640px){main{padding:18px 12px 50px}h1{font-size:28px}.panel{padding:15px}.score{font-size:34px}}
</style></head><body><main>
<div class="eyebrow">ORBIT / RESEARCH, EXPLAINED SIMPLY</div>
<h1>Stock data, in plain English.</h1>
<p class="lead">Every number here explains itself: what it means in everyday words, the exact maths behind it, and how much the AI trusts it — measured, not guessed. Fetch data, import your files or newsletters, then let the agent build and weigh its own variables.</p>

<section class="panel">
  <div class="section-title"><h2>Step 1 · Get stock data</h2><span class="badge">NSE / BSE · END OF DAY</span></div>
  <div class="controls">
    <input id="symbols" value="TCS, INFY, RELIANCE" placeholder="Tickers, separated by commas — e.g. TCS, INFY">
    <select id="exchange"><option value="nse">NSE</option><option value="bse">BSE</option></select>
    <select id="days"><option value="365">Last 1 year</option><option value="1825" selected>Last 5 years</option><option value="3650">Last 10 years</option></select>
    <button id="acquire">Fetch + verify</button>
    <button id="syncArchive" class="ghost">Sync free public datasets</button>
    <button id="refresh" class="ghost">Refresh</button>
  </div>
  <p class="muted small">Two independent sources are fetched and cross-checked. Bad rows are quarantined, never silently used. You can also skip this and import your own CSV lower down.</p>
  <pre id="acquireResult" style="display:none"></pre>
</section>

<section class="panel">
  <div class="section-title"><h2>🎯 At a glance — every stock you have data for</h2><button id="loadOverview" class="iconbtn">Load board</button></div>
  <p class="muted small">One row per stock. Last price, recent movement, whether it looks overheated, and the AI's weighted score — with the evidence limits stated, not hidden. Red means down or a warning, never decoration.</p>
  <div id="overview"><p class="muted">Press “Load board” after fetching or importing data. Click any stock name to open its full explanation.</p></div>
</section>

<section class="panel">
  <div class="section-title"><h2>⭐ My watchlist</h2><span class="badge">YOUR STOCKS TO FOLLOW</span></div>
  <div class="controls"><div class="suggest" data-suggest-for="watchSymbol"><input id="watchSymbol" placeholder="Ticker — start typing, e.g. REL" autocomplete="off"></div><input id="watchNote" placeholder="Why you are watching it (optional)"><button id="addWatch">Add to watchlist</button></div>
  <div id="watchlistBox"><p class="muted small">No stocks saved yet. Add a ticker above — it stays here even before you fetch its data.</p></div>
</section>

<section class="panel">
  <div class="section-title"><h2>🔔 Price alerts</h2><span class="badge">CHECKED AGAINST YOUR SAVED DATA</span></div>
  <p class="muted small">An alert fires when the <b>latest saved close</b> crosses your level. ORBIT is a research workspace with end-of-day data — it cannot watch prices tick-by-tick or send push notifications. Check the board after each fetch/import.</p>
  <div class="controls"><div class="suggest" data-suggest-for="alertSymbol"><input id="alertSymbol" placeholder="Ticker" autocomplete="off"></div>
  <select id="alertCond"><option value="above">rises above</option><option value="below">falls below</option></select>
  <input id="alertTarget" type="number" min="0" step="any" placeholder="Price level (₹)"><button id="addAlert">Set alert</button></div>
  <div id="alertsBox"><p class="muted small">No alerts set.</p></div>
</section>

<section class="panel">
  <div class="section-title"><h2>Step 2 · Understand one company</h2><span class="badge">EVERY NUMBER EXPLAINED</span></div>
  <div class="controls"><div class="suggest" data-suggest-for="analysisSymbol"><input id="analysisSymbol" value="TCS" placeholder="Start typing a ticker — e.g. REL" autocomplete="off"></div><button id="analyse">Explain this stock</button></div>
  <div class="controls" style="margin-top:9px">
    <button id="watchFromAnalysis" class="ghost iconbtn">⭐ Watch this stock</button>
    <button id="snapBtn" class="ghost iconbtn">💾 Save snapshot of this analysis</button>
    <a id="exportBtn" style="text-decoration:none;display:inline-flex;align-items:center;border:1px solid var(--line);border-radius:10px;padding:7px 12px;color:var(--ink);font-weight:700;font-size:12.5px" href="/api/export/TCS.csv">⬇ Export CSV (all saved days)</a>
    <button id="deleteBtn" class="ghost iconbtn" style="border-color:var(--red);color:#ffb3b3">🗑 Delete this stock's data</button>
  </div>
  <p class="tiny">Export downloads every saved trading day for the ticker in the box above. Delete removes its prices, alerts, notes and snapshots everywhere in ORBIT — you will be asked first, and it cannot be undone.</p>
  <div id="analysis"><p class="muted">Type a ticker (autofill helps) and press the button. Click any card's <b>“Show the maths”</b> to see exactly how it was calculated.</p></div>
  <h3>🩺 Three health bars — simple to read, serious underneath</h3>
  <p class="muted small">Each bar is 0–100 and benchmarked twice: against its <b>industry average</b> and against the company's <b>own history</b>. <span class="neg"><b>Careful:</b> on the bankruptcy-risk bar, higher means riskier — the opposite of the other two.</span> Press “Explain this stock” (or the button here) to load them for the ticker in the box.</p>
  <button id="healthBtn" class="ghost iconbtn">🩺 Load health bars for this stock</button>
  <div id="healthBars"><p class="muted small">Needs financial statements — they arrive with Step 1 when available, or import them / a Screener export in Step 5. If data is missing, the bars say “unknown” instead of guessing.</p></div>
  <h3>📝 My notes on this stock — your own reasoning, kept with the evidence</h3>
  <div class="controls"><div class="suggest" data-suggest-for="noteSymbol"><input id="noteSymbol" placeholder="Ticker for the note" autocomplete="off"></div>
  <input id="noteText" placeholder="What you noticed, what you doubt, what would change your mind…"><button id="addNote">Save note</button></div>
  <div id="notesBox"><p class="muted small">No notes yet for the ticker in the box. Good notes record doubt as well as conviction — future-you will thank you.</p></div>
  <h3>💾 Saved snapshots — freeze today's analysis to compare later</h3>
  <div id="snapsBox"><p class="muted small">None saved yet. A snapshot freezes the full analysis + AI model so you can audit whether today's story still holds.</p></div>
</section>

<section class="panel">
  <div class="section-title"><h2>Step 3 · Ask the AI what it believes — and why</h2><span class="badge">AI MODEL · VARIABLES · WEIGHTS</span></div>
  <p class="muted small">The agent invents its own variables from your data (prices, statements, ownership, newsletters), measures how reliably each one predicted returns in the past — tested on history it did <i>not</i> learn from — then weighs them into one score. New variables it creates from pure maths are marked <span class="badge new">NEW VARIABLE</span>.</p>
  <div class="controls">
    <div class="suggest" data-suggest-for="agentSymbol"><input id="agentSymbol" value="TCS" placeholder="Start typing a ticker" autocomplete="off"></div>
    <button id="modelBtn">Show the AI model</button>
    <button id="discover" class="ghost">Test every variable</button>
  </div>
  <div id="agentResult"><p class="muted">Run this after Step 1 or 2. The full reasoning — variables, weights, and maths — appears here.</p></div>
</section>

<div class="section-title"><h2>What data do I have?</h2><span id="dbBackend" class="badge"></span></div>
<div class="grid" id="sourceCards"></div>

<section class="panel">
  <h2>Step 4 · Browse the raw stored data</h2>
  <p class="muted small">The same records the AI learned from, exactly as stored — useful for checking its work.</p>
  <div class="controls">
    <select id="dataset">
      <option value="market_daily">Daily stock prices</option>
      <option value="financials">Financial statements</option>
      <option value="ownership">Ownership / shareholding</option>
      <option value="events">Corporate actions</option>
      <option value="instruments">Company directory</option>
      <option value="index_daily">Index history</option>
      <option value="index_catalog">Index catalogue</option>
      <option value="institutional_flows">Daily FII / DII flows</option>
      <option value="derivatives_positioning">FII derivatives positioning</option>
      <option value="foreign_flows">Monthly FPI flows</option>
      <option value="macro_daily">Daily macro indicators</option>
      <option value="macro_policy">RBI policy history</option>
      <option value="macro_inflation">CPI inflation history</option>
      <option value="macro_context">World Bank macro context</option>
      <option value="newsletters">Newsletters</option>
    </select>
    <div class="suggest" data-suggest-for="dataSymbol"><input id="dataSymbol" value="TCS" placeholder="Ticker (blank for all)" autocomplete="off"></div>
    <input id="dataSource" placeholder="Source filter (optional)">
    <button id="loadData">Load records</button>
  </div>
  <div class="tablewrap" id="data"></div>
</section>

<section class="panel">
  <div class="section-title"><h2>Data sources &amp; usage limits</h2><span class="badge">PERSONAL RESEARCH ONLY</span></div>
  <div id="sourceCatalog" class="columns"><p class="muted">Loading the source catalogue…</p></div>
</section>

<section class="panel">
  <h2>Step 5 · Import your own files</h2>
  <p class="muted small">Daily prices, statements, shareholding, events, macro — and newsletters (columns: title, body, date, symbol). NSE/Excel/Yahoo-style dates and numbers like <b>1,025.25</b> are accepted. Single-stock files without a symbol column? Put the ticker in the default-symbol box. Every import records its source and licence. Imported prices stay labelled with their own source — never silently merged into verified data.</p>
  <div class="warnbox"><b>About Screener:</b> Screener's terms allow personal, non-commercial <i>viewing</i> only — no copying, mirroring, or redistribution — so ORBIT never scrapes Screener.in. If you export a table from your own Screener view for your private research, choose “Screener export” above: it melts the wide layout (metrics × years) into dated financial periods, labels every record with that boundary, and keeps all other metrics in a raw dump for audit. Verify important numbers against company filings.</div>
  <form id="importForm">
    <div class="controls">
      <select name="dataset">
        <option value="newsletters">Newsletters (text columns)</option>
        <option value="screener_financials">Screener export (wide table you exported yourself)</option>
        <option value="financials">Financial statements</option>
        <option value="ownership">Ownership</option>
        <option value="events">Corporate events</option>
        <option value="macro_context">Macro context</option>
        <option value="market_daily">Daily prices (raw import)</option>
      </select>
      <input name="symbol" placeholder="Default symbol if CSV has none (e.g. TCS)">
      <input name="source" placeholder="Source name" required>
      <input name="licence_reference" placeholder="Licence / terms URL" required>
      <input name="source_url" placeholder="Dataset URL">
    </div>
    <label>CSV file <input type="file" name="file" accept=".csv" required></label>
    <button type="submit">Import CSV</button>
  </form>
  <pre id="importResult"></pre>
</section>

<section class="panel">
  <div class="section-title"><h2>🤖 External AI models — optional second opinions</h2><span class="badge">KRONOS · CHRONOS · TIMESFM · FINGPT</span></div>
  <p class="muted small">Beyond ORBIT's own built-in model, there are pretrained foundation models you can bolt on. The honest summary: <b>Kronos</b> (MIT licence) was trained specifically on stock candles from 45+ exchanges and can run on CPU; <b>Chronos/TimesFM</b> are general time-series models; <b>FinGPT</b> reads finance text but sits on licence-gated Llama-2 weights; <b>BloombergGPT</b> was never released. None of them knows your stock — independent tests put zero-shot direction calls near chance. Use them as <i>scenarios to compare against</i> ORBIT's auditable score, never as signals.</p>
  <div class="controls">
    <div class="suggest" data-suggest-for="kronosSymbol"><input id="kronosSymbol" placeholder="Ticker for Kronos" autocomplete="off"></div>
    <select id="kronosVariant"><option value="mini">Kronos-mini (fast, CPU)</option><option value="small">Kronos-small</option><option value="base">Kronos-base (heavier)</option></select>
    <select id="kronosHorizon"><option value="5">Next week (5 sessions)</option><option value="21" selected>Next month (21 sessions)</option><option value="63">Next quarter (63 sessions)</option></select>
    <button id="kronosBtn">Run Kronos scenarios</button>
    <button id="catalogBtn" class="ghost">Model catalogue &amp; licences</button>
  </div>
  <div id="kronosResult"><p class="muted small">Kronos is optional and off unless <b>ORBIT_KRONOS=on</b> is set on the server (needs the <b>kronos</b> package + torch, and one internet download of weights). If it is unavailable, this panel explains exactly what is missing — ORBIT's built-in model above always works.</p></div>
  <div id="catalogBox"></div>
</section>

<section class="panel">
  <div class="section-title"><h2>Add a newsletter (optional, makes the AI smarter)</h2><span class="badge">TEXT → VARIABLES</span></div>
  <p class="muted small">Paste any newsletter or email. The agent extracts how positive or negative it is, its main topic (earnings, orders, regulation, risk…), and key terms — each becomes a variable with a measurable weight.</p>
  <div class="controls">
    <input id="newsTitle" placeholder="Headline (optional)">
    <input id="newsSymbols" placeholder="Tickers it mentions, comma-separated">
    <input id="newsDate" type="date">
  </div>
  <label>Newsletter text<textarea id="newsBody" rows="6" placeholder="Paste the newsletter / email text here…"></textarea></label>
  <button id="addNews" class="ghost">Mine this newsletter</button>
  <pre id="newsResult" style="display:none"></pre>
</section>

<section class="panel">
  <h2>System health &amp; history</h2>
  <pre id="status">Loading…</pre>
</section>

<p class="muted small">Sources: TejHQ (personal research; no NSE/BSE licence), Yahoo via yfinance (unofficial, personal use), and a GitHub community archive (personal/non-commercial). Inputs can be missing, delayed or revised. Scores summarise historical patterns only — nothing here is a forecast, recommendation, or trade execution.</p>
</main>
<script>
async function api(url,options={}){const response=await fetch(url,options);if(!response.ok)throw Error((await response.text()).slice(0,600));return response.json()}
/* --- Ticker autofill: suggests tickers you own data for + well-known NSE names --- */
let suggestTimers={};
function attachSuggest(inputId){
  const input=document.getElementById(inputId);if(!input)return;
  const host=input.closest(".suggest")||input.parentElement;
  let box=null;
  function close(){if(box){box.remove();box=null}}
  async function open(){
    const q=input.value.trim().toUpperCase();
    if(q.length<1){close();return}
    try{
      const r=await api("/api/suggest?q="+encodeURIComponent(q));
      const items=r.suggestions||[];
      if(!items.length){close();return}
      close();
      box=document.createElement("div");box.className="suggest-box";
      items.forEach(function(s){
        const b=document.createElement("button");b.type="button";b.textContent=s;
        b.onclick=function(){input.value=s;close();input.dispatchEvent(new Event("change"));input.focus()};
        box.appendChild(b);
      });
      host.appendChild(box);
    }catch(e){/* suggestions are a convenience; typing still works without them */}
  }
  input.addEventListener("input",function(){clearTimeout(suggestTimers[inputId]);suggestTimers[inputId]=setTimeout(open,180)});
  input.addEventListener("focus",open);
  input.addEventListener("blur",function(){setTimeout(close,180)});
  input.addEventListener("keydown",function(e){if(e.key==="Enter"){const first=box&&box.querySelector("button");if(first){input.value=first.textContent;close()}}});
}
["analysisSymbol","agentSymbol","dataSymbol","watchSymbol","alertSymbol","noteSymbol","kronosSymbol"].forEach(attachSuggest);
function currentSymbol(){return (document.querySelector("#analysisSymbol").value||"").trim().toUpperCase()}
function syncExportLink(){const s=currentSymbol()||"TCS";document.querySelector("#exportBtn").setAttribute("href","/api/export/"+encodeURIComponent(s)+".csv")}
document.querySelector("#analysisSymbol").addEventListener("input",syncExportLink);
document.querySelector("#analysisSymbol").addEventListener("change",function(){loadNotes();loadSnaps()});
syncExportLink();
function esc(value){return String(value??"").replace(/[&<>"]/g,function(ch){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[ch]})}
function fmt(value,digits=2){if(value===null||value===undefined||!Number.isFinite(Number(value)))return "—";return Number(value).toLocaleString(undefined,{maximumFractionDigits:digits})}
function pretty(name){return name.replace(/^agent_/,"").replaceAll("_"," ")}
/* Plain-English meanings, mirrored from the server dictionary. */
const GUIDE={
 return_1m_pct:"How much the price moved in the last month",
 return_3m_pct:"How much the price moved in the last quarter",
 return_6m_pct:"How much the price moved in the last 6 months",
 return_1y_pct:"How much the price moved in the last year",
 rsi_14:"Is it overheated (>70) or oversold (<30) right now?",
 price_vs_sma_20_pct:"Above or below its recent (20-day) average?",
 price_vs_sma_50_pct:"Above or below its medium-term (50-day) average?",
 price_vs_sma_200_pct:"Above or below its long-term (200-day) average?",
 volatility_20d_annual_pct:"How jumpy has the price been? Higher = wilder swings.",
 volatility_60d_annual_pct:"How jumpy over 60 days? Higher = wilder swings.",
 volume_vs_20d_avg:"Trading volume vs its usual level (1.0 = normal).",
 average_delivery_pct_20d:"Share of trades ending in real delivery — conviction measure.",
 latest_delivery_pct:"Latest delivery percentage.",
 max_drawdown_1y_pct:"Worst peak-to-trough fall in the last year — how bad it got.",
 high_52w:"Highest price in the last year.",
 low_52w:"Lowest price in the last year.",
 latest_close:"Most recent closing price.",
 operating_margin_pct:"For every ₹100 of sales, operating profit kept.",
 net_margin_pct:"For every ₹100 of sales, final profit kept.",
 revenue_change_yoy_pct:"Sales growth vs the same quarter last year.",
 debt_to_revenue:"Years of sales needed to repay total debt.",
 operating_cashflow_to_net_profit:"Is profit backed by real cash? Near 1 or above = yes.",
 relative_3m_vs_nifty50_pp:"Beating or lagging the NIFTY 50 over 3 months?"
};
function metricCard(name,value,extra){
  const meaning=GUIDE[name]||"";
  const num=Number(value);
  const cls=Number.isFinite(num)&&num<0?"neg":"pos";
  let html="<div class='card'><div class='key'>"+esc(pretty(name))+"</div><div class='value "+cls+"'>"+esc(fmt(value))+"</div>";
  if(meaning)html+="<div class='why'>"+esc(meaning)+"</div>";
  if(extra)html+=extra;
  if(meaning)html+="<details><summary>Show the maths</summary><div class='formula'>"+esc(extraFormula(name))+"</div></details>";
  return html+"</div>";
}
function extraFormula(name){
  const F={
   rsi_14:"RSI = 100 − 100 ÷ (1 + avg gain ÷ avg loss) over the last 14 days.",
   return_1m_pct:"Latest close ÷ close 21 sessions ago − 1.",
   return_3m_pct:"Latest close ÷ close 63 sessions ago − 1.",
   return_6m_pct:"Latest close ÷ close 126 sessions ago − 1.",
   return_1y_pct:"Latest close ÷ close 252 sessions ago − 1.",
   price_vs_sma_20_pct:"Latest close ÷ average of last 20 closes − 1.",
   price_vs_sma_50_pct:"Latest close ÷ average of last 50 closes − 1.",
   price_vs_sma_200_pct:"Latest close ÷ average of last 200 closes − 1.",
   volatility_20d_annual_pct:"Std-dev of daily returns (20d) × √252.",
   volatility_60d_annual_pct:"Std-dev of daily returns (60d) × √252.",
   volume_vs_20d_avg:"Today's volume ÷ average volume of previous 20 days.",
   max_drawdown_1y_pct:"Largest (value ÷ running peak − 1) over the last 252 closes.",
   operating_margin_pct:"Operating profit ÷ revenue × 100.",
   net_margin_pct:"Net profit ÷ revenue × 100.",
   debt_to_revenue:"Total debt ÷ revenue.",
   operating_cashflow_to_net_profit:"Operating cash flow ÷ net profit.",
   revenue_change_yoy_pct:"Latest quarter revenue ÷ same quarter last year − 1."
  };
  return F[name]||"Computed from the stored daily bars for this stock (see formula in the AI model panel).";
}
/* Interactive price chart: hover (or tap) any point for date + price.
   Range buttons (1M/3M/6M/1Y/All) re-slice the SAME stored data — no new claims. */
let chartPointsAll=null, chartRange=252;
function drawChart(points,keepRange){
  if(!keepRange){chartRange=252}
  chartPointsAll=points||null;
  const ranged=(points&&chartRange&&points.length>chartRange)?points.slice(-chartRange):points;
  if(!ranged||ranged.length<2)return "<p class='muted small'>Not enough price history yet — fetch data in Step 1 or import a CSV in Step 5.</p>";
  const rangeHtml="<div class='rangebar'>"+[["1M",21],["3M",63],["6M",126],["1Y",252],["All",0]].map(function(r){
    const active=(r[1]===chartRange)?" active":"";
    return "<button type='button' class='ghost"+active+"' data-range='"+r[1]+"'>"+r[0]+"</button>"}).join("")+
    "<span class='tiny' style='align-self:center'>Different views of the same saved history — the underlying evidence does not change.</span></div>";
  setTimeout(function(){
    document.querySelectorAll("[data-range]").forEach(function(b){
      b.onclick=function(){chartRange=Number(b.getAttribute("data-range"));const host=b.closest("div").parentElement;if(host)host.innerHTML=drawChart(chartPointsAll,true)};
    });
  },0);
  return rangeHtml+chartSvg(ranged);
}
function chartSvg(points){
  const clean=points.filter(function(p){return Number.isFinite(Number(p.adjusted_close??p.close))});
  const values=clean.map(function(p){return Number(p.adjusted_close??p.close)});
  if(values.length<2)return "";
  const W=900,H=210,PAD=14;
  const low=Math.min.apply(null,values),high=Math.max.apply(null,values),span=(high-low)||1;
  const coords=values.map(function(v,i){const x=PAD+i*(W-2*PAD)/(values.length-1);const y=H-18-(v-low)*(H-44)/span;return [x,y]});
  const line=coords.map(function(c){return c[0].toFixed(1)+","+c[1].toFixed(1)}).join(" ");
  const id="ch"+Math.random().toString(36).slice(2,8);
  let dots="";
  const step=Math.max(1,Math.floor(coordStep(values.length)));
  clean.forEach(function(p,i){if(i%step===0||i===values.length-1){dots+="<circle cx='"+coords[i][0].toFixed(1)+"' cy='"+coords[i][1].toFixed(1)+"' r='3.5' fill='#7c5cff' stroke='#05070d' stroke-width='1.5'/>"}});
  const svg="<svg id='"+id+"' viewBox='0 0 "+W+" "+H+"' style='width:100%;height:210px;background:#0a0f1e;border:1px solid #1d2a4a;border-radius:12px' role='img' aria-label='Price history chart'>"
    +"<polyline fill='none' stroke='#7c5cff' stroke-width='2.5' points='"+line+"'/>"+dots+"</svg>";
  const tip="<div class='chart-tip' id='"+id+"tip'></div>";
  const first=clean[0],last=clean[clean.length-1];
  const chg=(values[values.length-1]/values[0]-1)*100;
  const caption="<p class='muted small'>"+esc(first.date)+" → "+esc(last.date)+" · "+values.length+" sessions · change <b class='"+(chg<0?"neg":"pos")+"'>"+fmt(chg)+"%</b>. Hover or tap a point for the exact date and price.</p>";
  setTimeout(function(){
    const el=document.getElementById(id),t=document.getElementById(id+"tip");
    if(!el||!t)return;
    function show(event){
      const rect=el.getBoundingClientRect();
      const clientX=event.touches?event.touches[0].clientX:event.clientX;
      const frac=Math.max(0,Math.min(1,(clientX-rect.left)/rect.width));
      const idx=Math.round(frac*(clean.length-1));
      const p=clean[idx],v=Number(p.adjusted_close??p.close);
      const prev=idx>0?Number(clean[idx-1].adjusted_close??clean[idx-1].close):v;
      const d=prev?(v/prev-1)*100:0;
      t.style.display="block";
      t.innerHTML="<b>"+esc(p.date)+"</b><br>₹"+fmt(v)+" <span class='"+(d<0?"neg":"")+"'>("+fmt(d)+"% day)</span>";
      const wrap=el.parentElement.getBoundingClientRect();
      t.style.left=Math.min(wrap.width-150,Math.max(4,(clientX-wrap.left)+10))+"px";
      t.style.top="8px";
    }
    el.addEventListener("mousemove",show);
    el.addEventListener("touchstart",show,{passive:true});
    el.addEventListener("mouseleave",function(){t.style.display="none"});
  },0);
  return "<div class='chartwrap'>"+tip+svg+"</div>"+caption;
}
function coordStep(n){return n>120?n/120:1}
async function refresh(){
  try{
    const status=await api("/api/status");
    document.querySelector("#status").textContent=JSON.stringify(status,null,2);
    document.querySelector("#dbBackend").textContent="Storage: "+status.database_backend;
    const counts=status.counts||[];
    document.querySelector("#sourceCards").innerHTML=counts.map(function(row){
      return "<article class='card'><div class='key'>"+esc(row.dataset.replaceAll("_"," "))+" · "+esc(row.quality_status)+"</div><div class='value'>"+Number(row.n).toLocaleString()+"</div></article>";
    }).join("")||"<p class='muted'>No data stored yet — fetch data in Step 1 or import a file in Step 5.</p>";
  }catch(error){document.querySelector("#status").textContent=error.message}
}
document.querySelector("#acquire").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Fetching…";
  try{
    const result=await api("/api/acquire",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({
      symbols:document.querySelector("#symbols").value.split(",").map(function(x){return x.trim()}).filter(Boolean),
      exchange:document.querySelector("#exchange").value,
      lookback_days:Number(document.querySelector("#days").value),
      datasets:["market_daily","financials","events","instruments"]
    })});
    const el=document.querySelector("#acquireResult");el.style.display="block";el.textContent=JSON.stringify(result,null,2);
    await refresh();
  }catch(error){const el=document.querySelector("#acquireResult");el.style.display="block";el.textContent=error.message}
  finally{button.disabled=false;button.textContent="Fetch + verify"}
};
document.querySelector("#syncArchive").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Syncing…";
  try{
    const result=await api("/api/sync-public",{method:"POST"});
    const el=document.querySelector("#acquireResult");el.style.display="block";el.textContent=JSON.stringify(result,null,2);
    await refresh();
  }catch(error){const el=document.querySelector("#acquireResult");el.style.display="block";el.textContent=error.message}
  finally{button.disabled=false;button.textContent="Sync free public datasets"}
};
document.querySelector("#refresh").onclick=refresh;
document.querySelector("#analyse").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Explaining…";
  try{
    const symbol=document.querySelector("#analysisSymbol").value.trim().toUpperCase();
    const report=await api("/api/analysis/"+encodeURIComponent(symbol));
    let cards="";
    Object.entries(report.metrics||{}).forEach(function(entry){cards+=metricCard(entry[0],entry[1])});
    const flags=(report.quality_flags||[]).map(function(flag){return "<li class='neg'>"+esc(flag)+"</li>"}).join("")||"<li>No data-quality warnings.</li>";
    const financial=(report.financial_findings||[]).map(function(item){
      const name=item.metric;
      const known=GUIDE[name]||"";
      return "<div class='card'><div class='key'>"+esc(pretty(name))+"</div><div class='value "+(Number(item.value)<0?"neg":"pos")+"'>"+esc(fmt(item.value))+"</div>"+
        (known?"<div class='why'>"+esc(known)+"</div>":"")+
        "<div class='why'>As of "+esc(item.basis||"latest statement")+"</div>"+
        "<details><summary>Show the maths</summary><div class='formula'>"+esc(extraFormula(name))+"</div></details></div>";
    }).join("")||"<p class='muted'>No financial statements stored yet — import them in Step 5, or they may arrive with Step 1.</p>";
    const ownership=(report.ownership_changes_percentage_points||{});
    let ownerCards="";
    Object.entries(ownership).forEach(function(entry){
      const field=entry[0].replace("_pct","")+"_pct_change_pp";
      ownerCards+="<div class='card'><div class='key'>"+esc(pretty(entry[0]))+" change</div><div class='value "+(Number(entry[1])<0?"neg":"pos")+"'>"+esc(fmt(entry[1]))+" pts</div><div class='why'>Change vs previous quarter, in percentage points.</div></div>";
    });
    if(!ownerCards)ownerCards="<p class='muted'>Ownership changes need at least two quarterly shareholding snapshots — import them in Step 5.</p>";
    const events=(report.recent_events||[]).map(function(item){
      return "<tr><td>"+esc(item.event_date)+"</td><td>"+esc(item.event_type)+"</td><td>"+esc(item.title||item.purpose)+"</td></tr>";
    }).join("");
    const contexts=report.market_context||{};
    const ctxLabels={institutional_flows:"Foreign + domestic buying/selling (latest)",derivatives_positioning:"Futures positioning snapshot",foreign_flows:"Monthly foreign flows",india_10y_bond_yield:"10-year bond yield — the market's borrowing cost",forex:"USD/INR rate",cpi:"Inflation (CPI)",rbi_policy:"RBI policy rate"};
    const contextCards=Object.entries(contexts).map(function(entry){
      if(entry[1]===null||entry[1]===undefined)return "";
      return "<div class='card'><div class='key'>"+esc(ctxLabels[entry[0]]||entry[0].replaceAll("_"," "))+"</div><pre>"+esc(JSON.stringify(entry[1],null,2))+"</pre></div>";
    }).join("");
    document.querySelector("#analysis").innerHTML=
      "<p class='muted'>"+esc(report.company.company_name||report.symbol)+" · "+esc(report.company.sector||"Sector not available")+
      " · last session "+esc(report.last_session||"—")+" · "+report.market_rows+" price observations ("+esc(report.series_source||"verified consensus")+")</p>"+
      "<h3>Price history — hover or tap any point</h3>"+drawChart(report.price_history)+
      "<h3>What the price is doing</h3><div class='grid'>"+cards+"</div>"+
      "<h3>Company health (from statements)</h3><div class='grid'>"+financial+"</div>"+
      "<p class='muted small'>Latest statement period: "+esc(report.latest_financial_period?.period_end||"—")+" · basis: "+esc(report.latest_financial_period?.statement_basis||"not specified")+"</p>"+
      "<h3>Who owns it — and what changed</h3><div class='grid'>"+ownerCards+"</div>"+
      "<h3>Can I trust this data?</h3><ul>"+flags+"</ul>"+
      "<p class='muted small'>Provider counts: "+esc(JSON.stringify(report.verification_counts))+"</p>"+
      "<h3>Recent company events</h3><div class='tablewrap'><table><thead><tr><th>Date</th><th>Type</th><th>What happened</th></tr></thead><tbody>"+events+"</tbody></table></div>"+
      (contextCards?"<h3>The wider market around it</h3><div class='columns'>"+contextCards+"</div>":"")+
      "<p class='muted small'>"+esc(report.analysis_scope)+"</p>";
  }catch(error){document.querySelector("#analysis").textContent=error.message}
  finally{button.disabled=false;button.textContent="Explain this stock"}
};
document.querySelector("#loadData").onclick=async function(){
  const button=this;button.disabled=true;
  try{
    const params=new URLSearchParams({dataset:document.querySelector("#dataset").value,limit:"500"});
    const symbol=document.querySelector("#dataSymbol").value.trim();
    const source=document.querySelector("#dataSource").value.trim();
    if(symbol)params.set("symbol",symbol);
    if(source)params.set("source",source);
    const records=await api("/api/data?"+params.toString());
    if(!records.length){document.querySelector("#data").innerHTML="<p class='muted'>No records for this selection.</p>";return}
    let html="<table><thead><tr><th>Date</th><th>Symbol</th><th>Source</th><th>Status</th><th>Record</th></tr></thead><tbody>";
    records.slice(0,250).forEach(function(row){
      html+="<tr><td>"+esc(row.observation_date||"—")+"</td><td>"+esc(row.symbol)+"</td><td>"+esc(row.source)+
      "</td><td class='"+(row.quality_status==="cross_verified"?"":"neg")+"'>"+esc(row.quality_status)+
      "</td><td><details><summary>View fields</summary><pre>"+esc(JSON.stringify(row.payload,null,2))+"</pre></details></td></tr>";
    });
    html+="</tbody></table><p class='muted small'>Showing "+Math.min(records.length,250)+" of "+records.length+" returned records.</p>";
    document.querySelector("#data").innerHTML=html;
  }catch(error){document.querySelector("#data").textContent=error.message}
  finally{button.disabled=false}
};
document.querySelector("#addNews").onclick=async function(){
  const button=this;button.disabled=true;
  try{
    const body={title:document.querySelector("#newsTitle").value,
      body:document.querySelector("#newsBody").value,
      published_at:document.querySelector("#newsDate").value,
      symbols:document.querySelector("#newsSymbols").value.split(",").map(function(x){return x.trim()}).filter(Boolean)};
    const result=await api("/api/newsletters",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify(body)});
    const el=document.querySelector("#newsResult");el.style.display="block";
    el.textContent="Saved. Sentiment: "+result.sentiment+" (−1 gloomy … +1 upbeat) · Main topic: "+(result.topic||"none detected")+" · Key terms: "+(result.salient_terms||[]).join(", ");
    await refresh();
  }catch(error){const el=document.querySelector("#newsResult");el.style.display="block";el.textContent=error.message}
  finally{button.disabled=false}
};
function weightBar(v){
  const w=v&&v.weight?Math.abs(v.weight):0;
  const pct=Math.min(100,w*300);
  return "<div class='bar"+(v.weight<0?" neg":"")+"'><i style='width:"+pct.toFixed(0)+"%'></i></div>";
}
document.querySelector("#modelBtn").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Thinking…";
  try{
    const symbol=document.querySelector("#agentSymbol").value.trim().toUpperCase();
    const m=await api("/api/agent/model/"+encodeURIComponent(symbol));
    if(!m.available){document.querySelector("#agentResult").innerHTML="<p class='muted'>"+esc(m.message||"No data yet.")+"</p>";return}
    const score=m.combined_score||0;
    let html="<div class='steps'>"+
      "<div class='step'><b>1 · Invent variables</b><br><span class='small muted'>The agent creates "+m.variables.length+" variables from prices, statements, ownership and newsletters.</span></div>"+
      "<div class='step'><b>2 · Measure each weight</b><br><span class='small muted'>How reliably did each variable predict returns 1w / 1m / 1q later — tested on history it did not learn from.</span></div>"+
      "<div class='step'><b>3 · Blend today's values</b><br><span class='small muted'>Variables with no proven link get weight ≈ 0 and barely move the score.</span></div>"+
      "<div class='step'><b>4 · One verdict</b><br><span class='small muted'>Positive score = its variables lean positive. A summary of history, not a prediction.</span></div></div>";
    html+="<div class='columns'><div class='card'><div class='key'>AI combined score for "+esc(m.symbol)+"</div><div class='score "+(score<0?"neg":"")+"'>"+fmt(score,3)+"</div><div class='"+(score<0?"neg":"")+"' style='font-weight:700'>"+esc(m.verdict)+"</div>"+
      "<div class='why'>Based on "+m.sessions+" sessions · "+(m.new_variables_created||[]).length+" new variables created by the agent from pure maths this run.</div>"+
      "<details><summary>How the score is calculated</summary><div class='formula'>score = Σ (variable value × weight) ÷ Σ |weights|</div><p class='small muted'>Weights come from out-of-sample rank correlation with future returns. See each card below.</p></details></div>"+
      "<div class='card'><div class='key'>How to read this panel</div><p class='small muted' style='margin:6px 0'>Purple bar = how strongly this variable historically predicted returns (its weight). Red text = the variable currently pushes the score down. <span class='badge new'>NEW VARIABLE</span> = created by the agent from maths on other variables. Click <b>Show the maths</b> on any card for the exact formula and a worked reading.</p>"+
      ((m.latest_newsletter_exemplars||[]).length?"<div class='key' style='margin-top:8px'>Latest newsletters mined</div><ul class='small'>"+m.latest_newsletter_exemplars.map(function(n){return "<li>"+esc(n.date)+" · "+esc(n.title||"(no headline)")+" · sentiment "+esc(n.sentiment)+"</li>"}).join("")+"</ul>":"")+
      "</div></div>";
    html+="<h3>The agent's variables, weights and maths</h3><div class='grid'>";
    (m.variables||[]).forEach(function(v){
      html+="<div class='card'>"+(v.new_variable?"<span class='badge new'>NEW VARIABLE</span> ":"")+"<span class='badge'>"+esc(v.category||"")+"</span>"+
        "<div class='key' style='margin-top:7px'>"+esc(pretty(v.name))+"</div>"+
        "<div class='value "+(Number(v.value)<0?"neg":"pos")+"'>"+esc(fmt(v.value))+"</div>"+
        "<div class='why'>"+esc(v.meaning||"")+"</div>"+
        weightBar(v)+
        "<div class='why'>Weight: <b>"+(v.weight===null||v.weight===undefined?"not enough history":fmt(v.weight,2))+"</b> · "+esc(v.direction||"")+"</div>"+
        "<details><summary>Show the maths</summary><div class='formula'>"+esc(v.formula||"")+"</div></details></div>";
    });
    html+="</div><p class='muted small'>"+esc(m.how_it_works||"")+"</p>";
    document.querySelector("#agentResult").innerHTML=html;
  }catch(error){document.querySelector("#agentResult").textContent=error.message}
  finally{button.disabled=false;button.textContent="Show the AI model"}
};
document.querySelector("#discover").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Testing…";
  try{
    const symbol=document.querySelector("#agentSymbol").value.trim().toUpperCase();
    const report=await api("/api/agent/discover/"+encodeURIComponent(symbol));
    let html="<p class='muted'>"+esc(report.symbol)+" · "+report.sessions+" sessions · "+(report.features_considered||[]).length+" variables tested against forward returns.</p>";
    const render=function(title,items,isGood){
      let out="<h3>"+title+"</h3>";
      if(!items.length)return out+"<p class='muted small'>None — the agent found no "+(isGood?"variable":"rejected signal")+" worth showing.</p>";
      items.forEach(function(item){
        out+="<div class='card' style='margin:8px 0'><b class='"+(isGood?"":"neg")+"'>"+esc(pretty(item.feature))+"</b> <span class='muted small'>· "+item.horizon_sessions+"-session horizon</span><br><span class='small'>❝"+esc(item.plain_english)+"❞</span></div>";
      });
      return out;
    };
    html+=render("Candidate patterns — survived the out-of-sample check",report.candidate_patterns||[],true);
    html+=render("Strongest rejected signals — shown so you can audit the agent",report.rejected_strongest||[],false);
    document.querySelector("#agentResult").innerHTML=html;
  }catch(error){document.querySelector("#agentResult").textContent=error.message}
  finally{button.disabled=false;button.textContent="Test every variable"}
};
document.querySelector("#importForm").onsubmit=async function(event){
  event.preventDefault();
  try{
    const result=await api("/api/import-csv",{method:"POST",body:new FormData(event.target)});
    document.querySelector("#importResult").textContent=JSON.stringify(result,null,2);
    await refresh();
  }catch(error){document.querySelector("#importResult").textContent=error.message}
};
async function loadSourceCatalog(){
  try{
    const catalog=await api("/api/source-catalog");
    const sources=(catalog.market_data||[]).concat(catalog.macro||[]);
    document.querySelector("#sourceCatalog").innerHTML=sources.map(function(item){
      return "<article class='card'><b>"+esc(item.name)+"</b><div class='key'>"+esc(item.access)+"</div><p class='muted small'>"+esc(item.note||(item.datasets||[]).join(", "))+"</p><a class='small accent' href='"+esc(item.terms)+"' target='_blank' rel='noopener'>Terms and source details →</a></article>";
    }).join("");
  }catch(error){document.querySelector("#sourceCatalog").textContent=error.message}
}
/* --- At a glance board --- */
async function loadOverview(){
  const box=document.querySelector("#overview");box.innerHTML="<p class='muted'>Loading saved stocks…</p>";
  try{
    const r=await api("/api/overview");
    if(!r.stocks.length){box.innerHTML="<p class='muted'>No prices saved yet. Fetch data in Step 1 or import a CSV in Step 5, then load the board.</p>";return}
    const overheated=function(v){return v!==null&&v!==undefined&&Number(v)>70};
    let html="<div class='tablewrap'><table class='stocks'><thead><tr><th>Stock (click to explain)</th><th>Last close</th><th>Last session</th><th>1-month move</th><th>3-month move</th><th>Heating check (RSI)</th><th>Jumpy? (volatility)</th><th>AI score + verdict</th><th>Data source</th></tr></thead><tbody>";
    r.stocks.forEach(function(s){
      const move=function(v){return v===null||v===undefined?"—":"<span class='"+(Number(v)<0?"neg":"")+"'>"+fmt(v)+"%</span>"};
      const rsi=s.rsi_14===null||s.rsi_14===undefined?"—":fmt(s.rsi_14,0)+(overheated(s.rsi_14)?" <span class='neg'>· possibly overheated</span>":"");
      html+="<tr><td><a href='#' class='accent stocklink' data-sym='"+esc(s.symbol)+"'>"+esc(s.symbol)+"</a></td><td>₹"+fmt(s.last_close)+"</td><td>"+esc(s.last_session||"—")+"</td><td>"+move(s.return_1m_pct)+"</td><td>"+move(s.return_3m_pct)+"</td><td>"+rsi+"</td><td>"+(s.volatility_20d===null||s.volatility_20d===undefined?"—":fmt(s.volatility_20d,1)+"% a year")+"</td><td>"+(s.ai_score===null||s.ai_score===undefined?"—":"<span class='"+(Number(s.ai_score)<0?"neg":"")+"'>"+fmt(s.ai_score,2)+" · "+esc(s.ai_verdict||"")+"</span>")+"</td><td class='small'>"+esc(s.source||"")+"</td></tr>";
    });
    html+="</tbody></table></div><p class='tiny'>RSI above 70 has coincided with extended moves before — it is a caution flag, not a sell signal. Volatility scales recent daily swings to a year; higher means rougher rides. AI score: variables weighted by out-of-sample reliability (see Step 3).<br>"+esc(r.note||"")+"</p>";
    box.innerHTML=html;
    box.querySelectorAll(".stocklink").forEach(function(a){a.onclick=function(e){e.preventDefault();const s=a.getAttribute("data-sym");document.querySelector("#analysisSymbol").value=s;document.querySelector("#agentSymbol").value=s;syncExportLink();loadNotes();loadSnaps();document.querySelector("#analyse").click();window.scrollTo({top:document.querySelector("#analyse").offsetTop-20,behavior:"smooth"})}});
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
}
document.querySelector("#loadOverview").onclick=loadOverview;
/* --- Watchlist --- */
async function loadWatch(){
  const box=document.querySelector("#watchlistBox");
  try{
    const r=await api("/api/watchlist");
    if(!r.watchlist.length){box.innerHTML="<p class='muted small'>No stocks saved yet. Add a ticker above — it stays here even before you fetch its data.</p>";return}
    box.innerHTML=r.watchlist.map(function(w){
      return "<span class='chip'><b>"+esc(w.symbol)+"</b>"+(w.note?" · "+esc(w.note):"")+" <a href='#' class='accent watchopen' data-sym='"+esc(w.symbol)+"'>explain</a> · <a href='#' class='neg watchdel' data-sym='"+esc(w.symbol)+"'>remove</a></span>";
    }).join("");
    box.querySelectorAll(".watchopen").forEach(function(a){a.onclick=function(e){e.preventDefault();document.querySelector("#analysisSymbol").value=a.getAttribute("data-sym");syncExportLink();loadNotes();loadSnaps();document.querySelector("#analyse").click()}});
    box.querySelectorAll(".watchdel").forEach(function(a){a.onclick=async function(e){e.preventDefault();await api("/api/watchlist/"+encodeURIComponent(a.getAttribute("data-sym")),{method:"DELETE"});loadWatch()}});
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
}
document.querySelector("#addWatch").onclick=async function(){
  const s=document.querySelector("#watchSymbol").value.trim().toUpperCase();if(!s){alert("Type a ticker first.");return}
  await api("/api/watchlist",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbol:s,note:document.querySelector("#watchNote").value})});
  document.querySelector("#watchSymbol").value="";document.querySelector("#watchNote").value="";loadWatch();
};
document.querySelector("#watchFromAnalysis").onclick=async function(){
  const s=currentSymbol();if(!s){alert("Type a ticker in the box above first.");return}
  await api("/api/watchlist",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbol:s,note:""})});loadWatch();
};
/* --- Alerts --- */
async function loadAlerts(){
  const box=document.querySelector("#alertsBox");
  try{
    const r=await api("/api/alerts");
    if(!r.alerts.length){box.innerHTML="<p class='muted small'>No alerts set.</p>";return}
    box.innerHTML="<div class='tablewrap'><table><thead><tr><th>Stock</th><th>Alert</th><th>Level</th><th>Latest saved close</th><th>Status now</th><th></th></tr></thead><tbody>"+
      r.alerts.map(function(a){
        const st=a.triggered_now?"<span class='neg'><b>⚠ Condition already met on saved data</b></span>":"Not met on latest saved close";
        return "<tr><td><b>"+esc(a.symbol)+"</b></td><td>"+esc(a.condition)+"</td><td>₹"+fmt(a.target)+"</td><td>"+(a.last_close===null||a.last_close===undefined?"no data saved yet":"₹"+fmt(a.last_close))+"</td><td>"+st+"</td><td><a href='#' class='neg alertdel' data-id='"+a.id+"'>delete</a></td></tr>";
      }).join("")+"</tbody></table></div><p class='tiny'>This checks the latest saved end-of-day close only — it is not live monitoring.</p>";
    box.querySelectorAll(".alertdel").forEach(function(a){a.onclick=async function(e){e.preventDefault();await api("/api/alerts/"+a.getAttribute("data-id"),{method:"DELETE"});loadAlerts()}});
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
}
document.querySelector("#addAlert").onclick=async function(){
  const s=document.querySelector("#alertSymbol").value.trim().toUpperCase();
  const t=Number(document.querySelector("#alertTarget").value);
  if(!s||!(t>0)){alert("Enter a ticker and a price level above zero.");return}
  await api("/api/alerts",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbol:s,condition:document.querySelector("#alertCond").value,target:t})});
  loadAlerts();
};
/* --- Notes --- */
async function loadNotes(){
  const s=(document.querySelector("#noteSymbol").value||currentSymbol()||"").trim().toUpperCase();
  const box=document.querySelector("#notesBox");if(!box)return;
  if(!s){box.innerHTML="<p class='muted small'>Type a ticker to see its notes.</p>";return}
  document.querySelector("#noteSymbol").value=s;
  try{
    const r=await api("/api/notes/"+encodeURIComponent(s));
    if(!r.notes.length){box.innerHTML="<p class='muted small'>No notes yet for <b>"+esc(s)+"</b>. Good notes record doubt as well as conviction.</p>";return}
    box.innerHTML=r.notes.map(function(n){
      return "<div class='card' style='margin:8px 0'><div class='small muted'>"+esc(n.updated_at||"")+"</div><div style='margin:5px 0'>"+esc(n.note)+"</div><a href='#' class='neg notedel' data-id='"+n.id+"'>delete note</a></div>";
    }).join("");
    box.querySelectorAll(".notedel").forEach(function(a){a.onclick=async function(e){e.preventDefault();await api("/api/notes/"+a.getAttribute("data-id"),{method:"DELETE"});loadNotes()}});
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
}
document.querySelector("#addNote").onclick=async function(){
  const s=(document.querySelector("#noteSymbol").value||currentSymbol()||"").trim().toUpperCase();
  const t=document.querySelector("#noteText").value.trim();
  if(!s||!t){alert("Add the ticker and the note text first.");return}
  await api("/api/notes",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbol:s,note:t})});
  document.querySelector("#noteText").value="";loadNotes();
};
/* --- Snapshots --- */
async function loadSnaps(){
  const s=currentSymbol();const box=document.querySelector("#snapsBox");if(!box)return;
  try{
    const r=await api("/api/snapshots"+(s?"?symbol="+encodeURIComponent(s):""));
    if(!r.snapshots.length){box.innerHTML="<p class='muted small'>None"+(s?" for <b>"+esc(s)+"</b>":"")+" yet. Freeze one today, then re-check it after new data arrives — that is how you audit whether a story still holds.</p>";return}
    box.innerHTML=r.snapshots.map(function(sn){
      const a=(sn.payload||{}).analysis||{};const m=(sn.payload||{}).ai_model||{};
      return "<div class='card' style='margin:8px 0'><b>"+esc(sn.title)+"</b> <span class='badge'>"+esc(sn.symbol)+"</span><div class='small muted' style='margin-top:5px'>Saved "+esc(sn.created_at||"")+" · last session "+esc(a.last_session||"—")+" · "+(a.market_rows||"—")+" sessions · AI score at save: "+(m.combined_score===null||m.combined_score===undefined?"—":fmt(m.combined_score,2)+" ("+esc(m.verdict||"")+")")+"</div><a href='#' class='neg snapdel' data-id='"+sn.id+"'>delete snapshot</a></div>";
    }).join("");
    box.querySelectorAll(".snapdel").forEach(function(a){a.onclick=async function(e){e.preventDefault();await api("/api/snapshots/"+a.getAttribute("data-id"),{method:"DELETE"});loadSnaps()}});
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
}
document.querySelector("#snapBtn").onclick=async function(){
  const s=currentSymbol();if(!s){alert("Type a ticker first — snapshots freeze that stock's current analysis.");return}
  const b=this;b.disabled=true;b.textContent="Freezing…";
  try{await api("/api/snapshots",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbol:s})});loadSnaps()}
  catch(e){alert(e.message)}
  finally{b.disabled=false;b.textContent="💾 Save snapshot of this analysis"}
};
/* --- Delete: always confirm, always explain the consequence first --- */
document.querySelector("#deleteBtn").onclick=async function(){
  const s=currentSymbol();if(!s){alert("Type the ticker whose data you want to delete.");return}
  if(!confirm("Delete ALL saved data for "+s+"?\n\nThis removes its prices, alerts, notes, snapshots and watchlist entry everywhere in ORBIT.\n\nThis cannot be undone. You can re-fetch or re-import afterwards.\n\nPress OK only if you are sure."))return;
  const r=await api("/api/data/"+encodeURIComponent(s),{method:"DELETE"});
  alert("Deleted "+r.records_deleted+" saved records for "+s+".");
  document.querySelector("#analysis").innerHTML="<p class='muted'>Data for "+esc(s)+" deleted. Re-fetch in Step 1 or re-import in Step 5 to rebuild it.</p>";
  loadOverview();loadWatch();loadAlerts();loadNotes();loadSnaps();refresh();
};
/* --- External models: Kronos scenarios + catalogue --- */
document.querySelector("#kronosBtn").onclick=async function(){
  const s=(document.querySelector("#kronosSymbol").value||currentSymbol()||"").trim().toUpperCase();
  const box=document.querySelector("#kronosResult");
  if(!s){box.innerHTML="<p class='muted'>Type a ticker first.</p>";return}
  const b=this;b.disabled=true;b.textContent="Sampling futures…";
  box.innerHTML="<p class='muted'>Running Kronos on "+esc(s)+" — sampling multiple possible futures. First-ever run also downloads weights, so it can take a minute.</p>";
  try{
    const v=document.querySelector("#kronosVariant").value,h=document.querySelector("#kronosHorizon").value;
    const r=await api("/api/models/kronos/"+encodeURIComponent(s)+"?variant="+v+"&horizon="+h+"&samples=8");
    if(!r.available){
      box.innerHTML="<div class='warnbox'><b>Kronos is not running yet — here is exactly why, and how to fix it.</b><br>"+esc(r.message||"Unavailable.")+"<br><br><span class='formula' style='display:block'>"+esc(r.install||"")+"</span><br>Nothing is broken: ORBIT's built-in weighted model (Step 3) needs none of this and keeps working.</div>";
      return;
    }
    const chg=r.median_change_pct;
    box.innerHTML="<div class='columns'><div class='card'><div class='key'>"+esc(r.model)+" · "+esc(r.symbol)+"</div>"+
      "<div class='value "+(chg<0?"neg":"")+"'>Median path ends ₹"+fmt(r.median_end_close)+" ("+fmt(chg)+"%)</div>"+
      "<div class='why'>From last close ₹"+fmt(r.last_close)+" over "+r.horizon_sessions+" sessions · "+r.samples+" sampled futures · "+r.context_sessions_used+" sessions of history used</div>"+
      "<div class='why'>Paths ending higher: <b>"+fmt(r.paths_ending_higher_pct,1)+"%</b> · Plausible range (10th–90th %ile): ₹"+fmt(r.p10_end_close)+" – ₹"+fmt(r.p90_end_close)+"</div></div>"+
      "<div class='card'><div class='key'>What this means — and what it does not</div><p class='small'>"+esc(r.plain_english)+"</p>"+
      "<ul class='small'>"+(r.limits||[]).map(function(x){return "<li>"+esc(x)+"</li>"}).join("")+"</ul></div></div>"+
      "<p class='tiny'>Median of sampled paths only (red region = uncertainty). Compare with ORBIT's built-in score in Step 3; agreement is weak confirmation, disagreement is a prompt to investigate — neither is a trade instruction.</p>"+
      "<svg viewBox='0 0 900 190' style='width:100%;height:190px;background:#0a0f1e;border:1px solid #1d2a4a;border-radius:12px'>"+
      (function(){const all=[r.last_close].concat(r.p10_path,r.p90_path,r.median_path);const lo=Math.min.apply(null,all),hi=Math.max.apply(null,all),sp=hi-lo||1;
        const pts=function(arr,off){return arr.map(function(v,i){return (12+(i+off)*860/Math.max(1,(r.horizon_sessions)))+","+(174-(v-lo)*154/sp).toFixed(1)}).join(" ")};
        const med=pts(r.median_path,1),hiL=pts(r.p90_path,1),loL=pts(r.p10_path,1).split(" ").reverse().join(" ");
        return "<polygon fill='#7c5cff' fill-opacity='0.18' points='"+hiL+" "+loL+"'/><polyline fill='none' stroke='#7c5cff' stroke-width='2.5' points='"+med+"'/><circle cx='12' cy='"+(174-(r.last_close-lo)*154/sp).toFixed(1)+"' r='4' fill='#ffffff'/>"})();
      "</svg>";
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
  finally{b.disabled=false;b.textContent="Run Kronos scenarios"}
};
document.querySelector("#catalogBtn").onclick=async function(){
  const box=document.querySelector("#catalogBox");
  try{
    const c=await api("/api/models/catalog");
    const card=function(m){return "<div class='card'><b>"+esc(m.name)+"</b><div class='why'>"+esc(m.what||m.note||"")+"</div>"+(m.license?"<div class='why'><b>Licence:</b> "+esc(m.license)+"</div>":"")+(m.runs_here?"<div class='why'><b>Runs here?</b> "+esc(m.runs_here)+"</div>":"")+(m.evidence_warning?"<div class='why'><b>Evidence:</b> "+esc(m.evidence_warning)+"</div>":"")+(m.why_keep?"<div class='why'>"+esc(m.why_keep)+"</div>":"")+(m.source?"<div class='why'><a class='accent' target='_blank' href='"+esc(m.source)+"'>Source →</a></div>":"")+"</div>"};
    box.innerHTML="<h3>Recommended optional import</h3><div class='grid'>"+(c.recommended_optional||[]).map(card).join("")+"</div>"+
      "<h3>General time-series models</h3><div class='grid'>"+(c.general_time_series||[]).map(card).join("")+"</div>"+
      "<h3>Finance-text models</h3><div class='grid'>"+(c.text_models||[]).map(card).join("")+"</div>"+
      "<h3>ORBIT's built-in model (always on, no downloads)</h3><div class='grid'>"+card({name:c.orbit_builtin.name,what:c.orbit_builtin.what,license:"Part of ORBIT",why_keep:c.orbit_builtin.why_keep_it})+"</div>";
  }catch(error){box.innerHTML="<p class='muted'>"+esc(error.message)+"</p>"}
};
/* --- Health bars: stock health / bankruptcy risk / cash flow, each vs industry + own history --- */
function benchText(c){
  const parts=[];
  if(c.industry_average!==null&&c.industry_average!==undefined)parts.push("Industry average: <b>"+fmt(c.industry_average)+"</b> ("+(c.industry_peers_used||0)+" peers with data)");
  else parts.push("Industry average: <b>not enough peer data stored yet</b>");
  if(c.own_history_median!==null&&c.own_history_median!==undefined)parts.push("Own-history median: <b>"+fmt(c.own_history_median)+"</b> ("+(c.own_periods_used||0)+" periods)");
  return parts.join(" · ");
}
function renderHealthBars(h){
  if(!h.available)return "<div class='warnbox'><b>Health bars unavailable — honestly.</b> "+esc(h.message||"No statements stored.")+"</div>";
  let html="<p class='muted small'>"+esc(h.symbol)+" · sector: "+esc(h.sector||"not stored")+" · latest statement period: "+esc(h.latest_period||"—")+" · "+(h.periods_used||0)+" periods used</p><div class='grid'>";
  (h.bars||[]).forEach(function(b){
    const risk=b.key==="bankruptcy_risk";
    const score=b.score_0_100;
    const pct=score===null||score===undefined?0:Math.max(0,Math.min(100,Number(score)));
    html+="<div class='card'"+(risk?" style='border:2px solid var(--red)'":"")+">"+
      "<div class='key' style='font-size:14px;color:var(--ink);font-weight:800'>"+esc(b.title)+"</div>"+
      "<div class='why'>"+esc(b.subtitle)+"</div>"+
      "<div class='score "+((risk&&score!==null&&Number(score)>=50)||(!risk&&score!==null&&Number(score)<35)?"neg":"")+"' style='font-size:40px;margin-top:6px'>"+(score===null||score===undefined?"—":fmt(score,0))+"<span style='font-size:16px;color:var(--muted)'> /100</span></div>"+
      "<div class='"+((risk&&score!==null&&Number(score)>=50)?"neg":"accent")+"' style='font-weight:800'>"+esc(b.band||"")+"</div>"+
      "<div class='bar"+(risk?" neg":"")+"'><i style='width:"+pct+"%'></i></div>"+
      "<div class='why'><b>"+esc(b.direction_note||"")+"</b> · "+esc(b.checks_available||"")+"</div>"+
      "<p class='small' style='margin:8px 0'>"+esc(b.plain_english||"")+"</p>"+
      (b.cashflow_growth_pct_vs_prior_period!==null&&b.cashflow_growth_pct_vs_prior_period!==undefined?"<div class='why'>Operating cash flow vs prior period: <b class='"+(Number(b.cashflow_growth_pct_vs_prior_period)<0?"neg":"")+"'>"+fmt(b.cashflow_growth_pct_vs_prior_period)+"%</b></div>":"")+
      "<details><summary>Show every check, its maths, industry average &amp; own history</summary>"+
      (b.components||[]).map(function(c){
        return "<div style='border-top:1px solid var(--line);padding:9px 0'><b>"+esc(c.label)+"</b>"+
        "<div class='why'>Value: <b>"+(c.value===null||c.value===undefined?"not in stored statements":fmt(c.value))+"</b> · Check score: <b>"+(c.score_0_100===null||c.score_0_100===undefined?"—":fmt(c.score_0_100,0)+"/100")+"</b> ("+(c.higher_is_better?"higher is better":"lower is better")+")</div>"+
        "<div class='formula'>"+esc(c.formula||"")+"</div>"+
        "<div class='why'>"+benchText(c)+"</div></div>";
      }).join("")+
      (b.limits?"<div class='warnbox' style='margin-top:10px'><b>Limits of this bar:</b> "+esc(b.limits)+"</div>":"")+
      "</details></div>";
  });
  html+="</div><p class='tiny'>"+esc(h.method||"")+"</p>";
  return html;
}
async function loadHealthBars(){
  const s=currentSymbol()||(document.querySelector("#agentSymbol").value||"").trim().toUpperCase();
  const box=document.querySelector("#healthBars");
  if(!s){box.innerHTML="<p class='muted'>Type a ticker above first.</p>";return}
  box.innerHTML="<p class='muted'>Calculating health bars for "+esc(s)+" from stored statements…</p>";
  try{box.innerHTML=renderHealthBars(await api("/api/healthbars/"+encodeURIComponent(s)))}
  catch(e){box.innerHTML="<p class='muted'>"+esc(e.message)+"</p>"}
}
document.querySelector("#healthBtn").onclick=loadHealthBars;
const _origAnalyse=document.querySelector("#analyse").onclick;
document.querySelector("#analyse").addEventListener("click",function(){setTimeout(loadHealthBars,50)});
loadSourceCatalog();
refresh();
loadWatch();
loadAlerts();
loadNotes();
loadSnaps();
</script></body></html>"""

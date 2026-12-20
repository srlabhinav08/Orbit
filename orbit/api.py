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


# Boot state: the DB schema is prepared in a BACKGROUND thread so uvicorn opens its
# port and answers /health immediately. A slow or unreachable database can never
# block the deploy's health check again; failures are reported in /health.
import threading as _threading
_boot = {"db": "starting", "error": None}
_boot_log = logging.getLogger("uvicorn.error")


def _init_db_bg():
    try:
        db.init_db()
        _boot["db"] = "ready"
        _boot_log.info("ORBIT: database ready")
    except Exception as exc:  # keep the app up; pages will show the error
        _boot["db"] = "failed"
        _boot["error"] = (type(exc).__name__ + ": " + str(exc))[:300]
        _boot_log.error("ORBIT: database init failed: %s", _boot["error"])


@app.on_event("startup")
def startup():
    _threading.Thread(target=_init_db_bg, name="orbit-db-init", daemon=True).start()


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
    persist:bool=True


@app.get("/health")
def health():
    return {"status":"ok","service":"orbit-private","version":"1.0.0",
            "db":_boot["db"],"db_error":_boot["error"]}


@app.get("/",response_class=HTMLResponse)
def dashboard(user:str=Depends(require_owner)):
    return HTML

@app.get("/stock/{symbol}",response_class=HTMLResponse)
def dashboard_stock(symbol:str,user:str=Depends(require_owner)):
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
        return await agent.acquire(symbols,body.exchange.lower(),body.lookback_days,body.datasets,persist=body.persist)
    except Exception as exc:
        logging.exception("ORBIT acquisition agent failed")
        raise HTTPException(502,"Acquisition agent failed safely: "+type(exc).__name__)


@app.post("/api/ensure-stock/{symbol}")
async def ensure_stock(symbol:str, force:bool=Query(False), persist:bool=Query(True), user:str=Depends(require_owner)):
    """OG flow: any ticker typed in ORBIT is resolved automatically.
    persist=True (Store button): fetch online/GitHub, analyse, SAVE to Neon.
    persist=False (just opening a stock): fetch live only, save NOTHING to Neon.
    Never scrapes Screener — Screener only via user-exported CSV import."""
    import re as _re
    from datetime import date as _date, timedelta as _td
    sym = symbol.strip().upper()
    if not _re.fullmatch(r"[A-Z0-9&.\-]{1,30}", sym or ""):
        raise HTTPException(422, "Enter a valid NSE ticker, e.g. RELIANCE, TCS, SBIN.")
    prices = db.get_records("market_daily", sym, limit=5)
    fin = db.get_records("financials", sym, limit=5)
    last_date = ""
    if prices:
        dates = sorted(str((r.get("payload") or {}).get("session_date") or r.get("observation_date") or "") for r in prices)
        last_date = dates[-1] if dates else ""
    stale = True
    if last_date:
        try:
            y, m, d = (int(x) for x in last_date[:10].split("-"))
            stale = (_date.today() - _date(y, m, d)) > _td(days=7).days
        except Exception:
            stale = True
    need = force or not prices or not fin or stale
    result = None
    if need:
        try:
            result = await agent.acquire(
                [sym], "nse", 1825,
                ["market_daily", "financials", "events", "instruments"], persist=persist)
        except Exception as exc:
            logging.exception("ORBIT ensure-stock failed")
            raise HTTPException(502, "Auto-fetch failed safely: " + type(exc).__name__)
        prices = db.get_records("market_daily", sym, limit=5)
        fin = db.get_records("financials", sym, limit=5)
    summary = (result or {}).get("symbols", [{}])[0] if result else {}
    return {
        "symbol": sym, "fetched": bool(need), "persisted": bool(persist and need), "was_stale": bool(stale),
        "structured_financials": (result or {}).get("structured_financials", {}).get(sym, []) if result else [],
        "prices_stored": len(db.get_records("market_daily", sym, limit=1)) and "\\u22651" or 0,
        "financial_periods_hint": len(fin),
        "source_summary": summary,
        "sources_used": ["TejHQ daily EOD", "Yahoo Finance (yfinance)", "GitHub Indian-market archive"],
        "note": "Online auto-fetch only. Screener is never scraped (personal viewing only) — use Block 6 import for your own Screener export.",
    }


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


# --- Block 1 peers / Block 3 heatmap+map / Block 4 live topic / Block 6 portfolio ---

def _peer_ratios(symbol):
    """Latest-period ratios for this stock and its same-sector peers (real stored data only)."""
    from statistics import median as _med
    from .healthbars import _financial_periods, _latest_ratios, _sector_of, _peer_symbols
    sym = symbol.strip().upper()
    sector = _sector_of(sym)
    def price_for(s):
        try:
            from .features import _series
            rows = _series(s)
        except Exception:
            rows = []
        if not rows:
            return None, None
        def px(r):
            if r is None:
                return None
            v = r.get("adj_close") if r.get("adj_close") is not None else r.get("close")
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None
        last, prev = px(rows[-1]), px(rows[-2]) if len(rows) > 1 else None
        chg = round((last / prev - 1) * 100, 2) if (last is not None and prev) else None
        return (round(last, 2) if last is not None else None), chg

    def _inr(v, p):
        """Statement amounts in rupees. Yahoo/GitHub rows carry amount_unit 'INR'
        (raw rupees); Screener exports and other rows without that tag are already crore."""
        try:
            v = float(v)
        except (TypeError, ValueError):
            return None
        unit = str((p or {}).get("amount_unit") or "").upper()
        return v if unit == "INR" else v * 1e7

    def _ttm_inr(periods, key):
        q = [p for p in periods if p.get("period_type") == "quarterly" and p.get(key) is not None]
        if len(q) >= 4:
            vals = [_inr(p.get(key), p) for p in q[-4:]]
            if all(v is not None for v in vals):
                return sum(vals)
        y = [p for p in periods if p.get("period_type") == "yearly" and p.get(key) is not None]
        if y:
            return _inr(y[-1].get(key), y[-1])
        if periods:
            return _inr(periods[-1].get(key), periods[-1])
        return None

    def row_for(s):
        periods = _financial_periods(s)
        lr = _latest_ratios(periods)
        px, chg = price_for(s)
        inst = db.get_records("instruments", s, limit=1)
        co = ""
        if inst:
            co = (inst[0].get("payload") or {}).get("company_name") or ""
        latest = periods[-1] if periods else {}
        rev_inr = _inr(latest.get("revenue"), latest)
        op_inr = _inr(latest.get("operating_profit"), latest)
        pat_ttm = _ttm_inr(periods, "net_profit")
        equity = _inr(latest.get("equity"), latest)
        debt = _inr(latest.get("total_debt"), latest)
        shares = None
        for p in reversed(periods):
            try:
                if p.get("shares_outstanding"):
                    shares = float(p.get("shares_outstanding"))
                    break
            except (TypeError, ValueError):
                continue
        mcap = (px * shares) if (px and shares) else None
        pe = round(mcap / pat_ttm, 2) if (mcap and pat_ttm and pat_ttm > 0) else None
        pb = round(mcap / equity, 2) if (mcap and equity and equity > 0) else None
        roe = round(pat_ttm / equity * 100, 2) if (pat_ttm is not None and equity and equity > 0) else None
        de = round(debt / equity, 2) if (debt is not None and equity and equity > 0) else None
        eps = round(pat_ttm / shares, 2) if (pat_ttm is not None and shares) else None
        return {"symbol": s, "period_end": lr.get("period_end"),
                "company": co, "last_close": px, "change_1d_pct": chg,
                "revenue": (round(rev_inr / 1e7, 2) if rev_inr is not None else None),
                "operating_profit": (round(op_inr / 1e7, 2) if op_inr is not None else None),
                "net_profit": (round(pat_ttm / 1e7, 2) if pat_ttm is not None else None),
                "operating_margin_pct": lr.get("operating_margin_pct"),
                "net_margin_pct": lr.get("net_margin_pct"),
                "debt_to_revenue": lr.get("debt_to_revenue"),
                "ocf_to_net_profit": lr.get("ocf_to_net_profit"),
                "roe_pct": roe, "debt_to_equity": de, "pe": pe, "pb": pb, "eps": eps,
                "periods": len(periods)}
    mine = row_for(sym)
    peers = [row_for(p) for p in _peer_symbols(sym, sector)[:40]] if sector else []
    with_data = [p for p in peers if p["revenue"] is not None or p["net_profit"] is not None]
    def med(key):
        vals = [p[key] for p in with_data if isinstance(p.get(key), (int, float))]
        return round(_med(vals), 4) if len(vals) >= 2 else None
    metrics = ["revenue", "operating_profit", "net_profit", "operating_margin_pct", "net_margin_pct",
               "debt_to_revenue", "ocf_to_net_profit", "roe_pct", "debt_to_equity", "pe", "pb", "eps"]
    return {"symbol": sym, "sector": sector, "mine": mine, "peers_with_data": len(with_data),
            "industry_median": {k: med(k) for k in metrics},
            "note": "Industry median = median of same-sector peers you have stored statements for (needs at least 2 peers with that figure). Amounts in ₹ crore. Missing stays null — never guessed.",
            "peers": peers[:12]}


@app.get("/api/peers/{symbol}")
def peers(symbol:str,user:str=Depends(require_owner)):
    return _peer_ratios(symbol)


# --- ORBIT v3 · across-stocks tools: filter (screen), compare, events radar ---

def _inr_amount(v, p):
    """Statement amounts in rupees. Rows tagged amount_unit='INR' are raw rupees
    (Yahoo/GitHub libraries); Screener exports and untagged rows are already crore."""
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if str((p or {}).get("amount_unit") or "").upper() == "INR" else v * 1e7


def _fund_row(symbol):
    """One compact fundamentals row for a stored stock, from stored statements +
    latest stored close only. Same formulas as /api/peers; anything missing stays
    None — never guessed."""
    from .healthbars import _financial_periods, _latest_ratios, _sector_of
    s = str(symbol or "").strip().upper()
    periods = _financial_periods(s)
    lr = _latest_ratios(periods) if periods else {}
    px = chg = None
    try:
        from .features import _series
        rows = _series(s)
    except Exception:
        rows = []
    if rows:
        def _px(r):
            v = r.get("adj_close") if r.get("adj_close") is not None else r.get("close")
            try:
                return float(v) if v is not None else None
            except (TypeError, ValueError):
                return None
        last = _px(rows[-1])
        prev = _px(rows[-2]) if len(rows) > 1 else None
        px = round(last, 2) if last is not None else None
        chg = round((last / prev - 1) * 100, 2) if (last is not None and prev) else None

    def _sum_inr(items, key):
        vals = [_inr_amount(p.get(key), p) for p in items]
        return sum(vals) if items and all(v is not None for v in vals) else None

    def _ttm(key):
        q = [p for p in periods if p.get("period_type") == "quarterly" and p.get(key) is not None][-4:]
        v = _sum_inr(q, key) if len(q) == 4 else None
        if v is not None:
            return v
        y = [p for p in periods if p.get("period_type") == "yearly" and p.get(key) is not None]
        if y:
            return _inr_amount(y[-1].get(key), y[-1])
        return _inr_amount(periods[-1].get(key), periods[-1]) if periods else None

    def _growth(key):
        """Latest 4 quarters vs the 4 before (needs 8 quarters), else last full year vs the year before."""
        q = [p for p in periods if p.get("period_type") == "quarterly" and _inr_amount(p.get(key), p) is not None]
        if len(q) >= 8:
            a = _sum_inr(q[-8:-4], key)
            b = _sum_inr(q[-4:], key)
            if a and b is not None and a > 0:
                return round((b / a - 1) * 100, 2)
        y = [p for p in periods if p.get("period_type") == "yearly" and _inr_amount(p.get(key), p) is not None]
        if len(y) >= 2:
            a = _inr_amount(y[-2].get(key), y[-2])
            b = _inr_amount(y[-1].get(key), y[-1])
            if a and b is not None and a > 0:
                return round((b / a - 1) * 100, 2)
        return None

    def _r2(v):
        try:
            return round(float(v), 2) if v is not None else None
        except (TypeError, ValueError):
            return None

    latest = periods[-1] if periods else {}
    rev = _inr_amount(latest.get("revenue"), latest)
    shares = None
    for p in reversed(periods):
        try:
            if p.get("shares_outstanding"):
                shares = float(p.get("shares_outstanding"))
                break
        except (TypeError, ValueError):
            continue
    pat_ttm = _ttm("net_profit")
    equity = _inr_amount(latest.get("equity"), latest)
    debt = _inr_amount(latest.get("total_debt"), latest)
    mcap = (px * shares) if (px and shares) else None
    co, sector = "", ""
    for item in db.get_records("instruments", s, limit=10):
        p = item.get("payload") or {}
        if not co and p.get("company_name"):
            co = p["company_name"]
        if not sector and p.get("sector"):
            sector = p["sector"]
    return {
        "symbol": s, "company": co, "sector": sector or (_sector_of(s) or ""),
        "period_end": lr.get("period_end"), "periods": len(periods),
        "has_financials": bool(periods),
        "last_close": px, "change_1d_pct": chg,
        "revenue_cr": _r2(rev / 1e7) if rev is not None else None,
        "net_profit_cr": _r2(pat_ttm / 1e7) if pat_ttm is not None else None,
        "revenue_growth_pct": _growth("revenue"),
        "pat_growth_pct": _growth("net_profit"),
        "operating_margin_pct": _r2(lr.get("operating_margin_pct")),
        "net_margin_pct": _r2(lr.get("net_margin_pct")),
        "debt_to_revenue": _r2(lr.get("debt_to_revenue")),
        "ocf_to_net_profit": _r2(lr.get("ocf_to_net_profit")),
        "roe_pct": _r2(pat_ttm / equity * 100) if (pat_ttm is not None and equity and equity > 0) else None,
        "debt_to_equity": _r2(debt / equity) if (debt is not None and equity and equity > 0) else None,
        "pe": _r2(mcap / pat_ttm) if (mcap and pat_ttm and pat_ttm > 0) else None,
        "pb": _r2(mcap / equity) if (mcap and equity and equity > 0) else None,
    }


def _fnum(v):
    try:
        x = float(str(v).strip())
        return x if x == x else None
    except (TypeError, ValueError):
        return None


# (query param, row field, wording, direction, unit)
_SCREEN_RULES = [
    ("roe_min", "roe_pct", "ROE at least", "min", "%"),
    ("opm_min", "operating_margin_pct", "Operating margin at least", "min", "%"),
    ("npm_min", "net_margin_pct", "Net margin at least", "min", "%"),
    ("rev_growth_min", "revenue_growth_pct", "Revenue growth at least", "min", "%"),
    ("pat_growth_min", "pat_growth_pct", "Profit growth at least", "min", "%"),
    ("ocfpat_min", "ocf_to_net_profit", "Cash backing (OCF÷PAT) at least", "min", "×"),
    ("dtr_max", "debt_to_revenue", "Debt ÷ revenue at most", "max", "×"),
    ("de_max", "debt_to_equity", "Debt ÷ equity at most", "max", "×"),
    ("pe_max", "pe", "P/E at most", "max", ""),
]


@app.get("/api/screen")
def screen(roe_min: str = Query(""), opm_min: str = Query(""), npm_min: str = Query(""),
           rev_growth_min: str = Query(""), pat_growth_min: str = Query(""), ocfpat_min: str = Query(""),
           dtr_max: str = Query(""), de_max: str = Query(""), pe_max: str = Query(""),
           sector: str = Query("", max_length=60), q: str = Query("", max_length=40),
           user: str = Depends(require_owner)):
    """Filter YOUR stored stocks by simple rules. Uses only stored statements/prices.
    A stock lacking a figure needed by an active rule is left out and counted —
    never guessed."""
    raw = {"roe_min": roe_min, "opm_min": opm_min, "npm_min": npm_min,
           "rev_growth_min": rev_growth_min, "pat_growth_min": pat_growth_min,
           "ocfpat_min": ocfpat_min, "dtr_max": dtr_max, "de_max": de_max, "pe_max": pe_max}
    active = []
    for param, field, wording, direction, unit in _SCREEN_RULES:
        x = _fnum(raw.get(param))
        if x is not None:
            active.append({"param": param, "field": field, "label": wording,
                           "direction": direction, "unit": unit, "value": x})
    sector_w = (sector or "").strip().casefold()
    text_w = (q or "").strip().upper()
    rows, missing, with_fin, sectors = [], 0, 0, set()
    for s in db.distinct_symbols():
        try:
            if not db.get_records("financials", s, limit=1):
                continue
            row = _fund_row(s)
        except Exception:
            continue
        if not row.get("has_financials"):
            continue
        with_fin += 1
        if row.get("sector"):
            sectors.add(row["sector"])
        if sector_w and sector_w not in (row.get("sector") or "").casefold():
            continue
        if text_w and text_w not in (row.get("symbol", "") + " " + (row.get("company") or "")).upper():
            continue
        ok, lacks = True, False
        for f in active:
            v = row.get(f["field"])
            if v is None:
                lacks = True
                ok = False
                break
            if f["direction"] == "min" and not (v >= f["value"]):
                ok = False
                break
            if f["direction"] == "max" and not (v <= f["value"]):
                ok = False
                break
        if ok:
            rows.append(row)
        elif lacks:
            missing += 1
    rows.sort(key=lambda r: (-(r.get("roe_pct") or -1e9), r["symbol"]))
    if not active and not sector_w and not text_w:
        rows.sort(key=lambda r: r["symbol"])
    return {"rows": rows, "count": len(rows), "with_financials": with_fin,
            "excluded_missing_data": missing, "filters": active,
            "sectors": sorted(sectors),
            "note": "Only stocks with statements stored in Neon are checked. A stock missing a figure for an active rule is left out and counted separately — nothing is estimated."}


@app.get("/api/compare")
def compare(symbols: str = Query(""), user: str = Depends(require_owner)):
    """Side-by-side figures for 2–4 stored stocks (fundamentals + stored price story).
    The screen only marks which side is higher/lower in each row — not a recommendation."""
    syms = []
    for part in re.split(r"[,\s]+", (symbols or "").strip()):
        p = part.strip().upper()
        if p and p not in syms:
            syms.append(p)
    if len(syms) < 2:
        raise HTTPException(400, "Pick at least two stocks to compare, e.g. ?symbols=TCS,INFY")
    syms = syms[:4]
    out = []
    for s in syms:
        try:
            row = _fund_row(s)
        except Exception as exc:
            row = {"symbol": s, "error": str(exc)[:200]}
        try:
            ov = _overview_row(s) if db.get_records("market_daily", s, limit=1) else None
        except Exception:
            ov = None
        if ov:
            for k in ("last_session", "return_1m_pct", "return_3m_pct", "rsi_14",
                      "volatility_20d", "ai_score", "ai_verdict", "sessions"):
                row[k] = ov.get(k)
            if row.get("last_close") is None:
                row["last_close"] = ov.get("last_close")
            if not row.get("company"):
                row["company"] = ov.get("company") or ""
        out.append(row)
    return {"symbols": [r["symbol"] for r in out], "stocks": out,
            "note": "Every figure comes from statements, prices and instruments already stored for these symbols. Missing stays “—” — nothing is estimated."}


@app.get("/api/abnormality/{symbol}")
def abnormality(symbol: str, user: str = Depends(require_owner)):
    """The “bubble”: transparent rules over stored statements/prices/peers that flag
    unusual readings. Not a prediction, not a probability of returns, not advice."""
    from .abnormality import abnormality_report
    return abnormality_report(symbol)


@app.get("/api/momentum-model/{symbol}")
def momentum_model_endpoint(symbol: str, horizon: int = Query(20, ge=5, le=60),
                            user: str = Depends(require_owner)):
    """ORBIT Momentum Model — logistic regression trained at request time on the price
    history stored in Neon, self-checked on later unseen dates. Research only."""
    from .momentum_model import momentum_model
    return momentum_model(symbol, horizon=horizon)


# --- Block 6 · Quant lab (awesome-quant libraries: empyrical-reloaded + backtesting) ---
@app.get("/api/quant/risk/{symbol}")
def quant_risk(symbol: str, user: str = Depends(require_owner)):
    from .quant import risk_stats
    return risk_stats(symbol)


@app.get("/api/quant/backtest/{symbol}")
def quant_backtest(symbol: str, rule: str = Query("sma_cross"), fast: int = Query(20, ge=2, le=120),
                   slow: int = Query(50, ge=3, le=250), cost_bps: float = Query(10.0, ge=0.0, le=100.0),
                   user: str = Depends(require_owner)):
    from .quant import backtest
    return backtest(symbol, rule=rule, fast=fast, slow=slow, cost_bps=cost_bps)


@app.get("/api/quant/kalman/{symbol}")
def quant_kalman(symbol: str, obs_noise: float = Query(None), trend_noise: float = Query(None),
                 user: str = Depends(require_owner)):
    from .quant import kalman_filter
    return kalman_filter(symbol, obs_noise=obs_noise, trend_noise=trend_noise)


@app.get("/api/quant/position-size")
def quant_position_size(portfolio_value: float = Query(0, ge=0), risk_pct: float = Query(1, ge=0, le=100),
                        entry: float = Query(0, ge=0), stop: float = Query(0, ge=0),
                        user: str = Depends(require_owner)):
    from .quant import position_size
    return position_size(portfolio_value, risk_pct, entry, stop)


# ORBIT's default "fit" rules for the suggestions shortlist: (row field, min/max, threshold, wording)
_SUGGESTION_RULES = [
    ("roe_pct", "min", 12.0, "ROE at least 12%"),
    ("operating_margin_pct", "min", 8.0, "Operating margin at least 8%"),
    ("debt_to_revenue", "max", 1.5, "Debt ÷ revenue at most 1.5×"),
    ("ocf_to_net_profit", "min", 0.7, "Cash backing (OCF÷PAT) at least 0.7×"),
    ("revenue_growth_pct", "min", 0.0, "Revenue growing"),
    ("pat_growth_pct", "min", 0.0, "Profit growing"),
]


@app.get("/api/suggestions")
def suggestions(limit: int = Query(8, ge=1, le=24), user: str = Depends(require_owner)):
    """Stocks that best fit ORBIT's default quality rules among those stored, each with
    its abnormality check attached. A shortlist to research — not a recommendation
    and not a prediction."""
    from .abnormality import abnormality_report
    out = []
    for s in db.distinct_symbols():
        try:
            if not db.get_records("financials", s, limit=1):
                continue
            row = _fund_row(s)
            if not row.get("has_financials"):
                continue
            rep = abnormality_report(s)
        except Exception:
            continue
        passed = checked = unknown = 0
        failed = []
        for field, direction, thr, wording in _SUGGESTION_RULES:
            v = row.get(field)
            if v is None:
                unknown += 1
                continue
            checked += 1
            ok = (v >= thr) if direction == "min" else (v <= thr)
            if ok:
                passed += 1
            else:
                failed.append(wording)
        row["rules_passed"] = passed
        row["rules_checked"] = checked
        row["rules_unknown"] = unknown
        row["rules_failed"] = failed
        row["fit_pct"] = (round(passed / checked * 100) if checked else None)
        mom = rep.get("momentum") or {}
        row["abnormality"] = {"score": rep.get("score"), "band": rep.get("band"), "flags": rep.get("flags"),
                              "ran": rep.get("ran"), "coverage_pct": rep.get("coverage_pct"),
                              "verdict": rep.get("verdict"), "flags_list": rep.get("flags_list"),
                              "momentum_score": mom.get("score"), "momentum_label": mom.get("label")}
        row["_rank"] = (-passed, rep.get("score") if rep.get("score") is not None else 50,
                        -(row.get("roe_pct") if row.get("roe_pct") is not None else -999))
        out.append(row)
    out.sort(key=lambda r: r["_rank"])
    for r in out:
        r.pop("_rank", None)
    return {"rows": out[:int(limit)], "considered": len(out),
            "rules": [{"field": f, "direction": d, "threshold": t, "label": l} for f, d, t, l in _SUGGESTION_RULES],
            "note": "Ranked by how many of ORBIT's default quality rules each stored stock passes, then by fewer flagged "
                    "abnormalities. A shortlist to research — not a recommendation and not a prediction."}


@app.get("/api/events/radar")
def events_radar(days_back: int = Query(120, ge=7, le=730), days_ahead: int = Query(180, ge=7, le=730),
                 user: str = Depends(require_owner)):
    """Corporate events stored for every stock in Neon: dated ahead (upcoming) and
    recent past. Free sources mostly store past dividends/splits only — ORBIT never
    invents future dates, so 'upcoming' can be empty."""
    from datetime import date, timedelta
    today = date.today()
    lo, hi = today - timedelta(days=int(days_back)), today + timedelta(days=int(days_ahead))
    known = set(db.distinct_symbols())
    names = {}
    try:
        for item in db.get_records("instruments", limit=50000):
            p = item.get("payload") or {}
            s = str(p.get("symbol") or item.get("symbol") or "").upper()
            if s and p.get("company_name") and s not in names:
                names[s] = p["company_name"]
    except Exception:
        names = {}
    upcoming, recent, undated = [], [], 0
    seen = set()
    for r in db.get_records("events", limit=5000):
        p = r.get("payload") or {}
        s = str(r.get("symbol") or p.get("symbol") or "").upper()
        if known and s not in known:
            continue
        d = str(p.get("event_date") or r.get("observation_date") or "")[:10]
        try:
            dd = date.fromisoformat(d)
        except Exception:
            undated += 1
            continue
        etype = str(p.get("event_type") or "corporate_action")
        title = str(p.get("title") or etype.replace("_", " ").capitalize())
        key = (s, d, etype, title)
        if key in seen:
            continue
        seen.add(key)
        item = {"symbol": s, "company": names.get(s, ""), "date": d, "type": etype, "title": title,
                "amount": p.get("amount"), "ratio": p.get("ratio"), "source": r.get("source") or "",
                "days": (dd - today).days}
        if lo <= dd <= hi:
            (upcoming if dd >= today else recent).append(item)
    upcoming.sort(key=lambda x: x["date"])
    recent.sort(key=lambda x: x["date"], reverse=True)
    return {"today": today.isoformat(), "upcoming": upcoming[:200], "recent": recent[:200],
            "counts": {"upcoming": len(upcoming), "recent": len(recent), "skipped_undated": undated},
            "window": {"days_back": int(days_back), "days_ahead": int(days_ahead)},
            "note": "Every event row stored for your stocks inside the window. Free sources usually carry past dividends/splits only — ORBIT does not invent future dates, so “Upcoming” stays empty when nothing dated ahead is stored."}


@app.get("/api/heatmap")
def heatmap(user:str=Depends(require_owner)):
    """Sector heatmap data: every priced stock, its sector and 3M return."""
    from .healthbars import _sector_of
    try:
        from .features import _series
        from .analysis import _technical_metrics
    except Exception:
        return {"stocks": [], "note": "Series helpers unavailable."}
    stocks = []
    for s in db.distinct_symbols():
        try:
            rows = _series(s)
            if len(rows) < 5:
                continue
            metrics, _ = _technical_metrics([dict(r) for r in rows])
            stocks.append({"symbol": s, "sector": _sector_of(s) or "Unknown",
                           "return_3m_pct": metrics.get("return_3m_pct"),
                           "return_1m_pct": metrics.get("return_1m_pct"),
                           "last_close": metrics.get("latest_close")})
        except Exception:
            continue
    return {"stocks": stocks, "count": len(stocks)}


# Illustrative HQ cities only as a locator aid. We do NOT have verified
# plant/office locations for companies, so the map says so honestly and
# only marks the city when an instrument record actually stores one.
_CITY_COORDS = {
    "mumbai": (19.08, 72.88), "delhi": (28.61, 77.21), "new delhi": (28.61, 77.21),
    "gurugram": (28.46, 77.03), "gurgaon": (28.46, 77.03), "noida": (28.57, 77.33),
    "bengaluru": (12.97, 77.59), "bangalore": (12.97, 77.59), "chennai": (13.08, 80.27),
    "hyderabad": (17.39, 78.49), "pune": (18.52, 73.86), "kolkata": (22.57, 88.36),
    "ahmedabad": (23.03, 72.58), "jaipur": (26.91, 75.79), "lucknow": (26.85, 80.92),
    "kochi": (9.93, 76.27), "indore": (22.72, 75.86), "nagpur": (21.15, 79.09),
    "surat": (21.17, 72.83), "vadodara": (22.31, 73.18), "jharsuguda": (21.82, 83.55),
    "jamshedpur": (22.80, 86.18), "haldia": (22.07, 88.06), "dahej": (22.01, 72.52),
}


@app.get("/api/operations/{symbol}")
def operations(symbol:str,user:str=Depends(require_owner)):
    sym = symbol.strip().upper()
    inst = db.get_records("instruments", sym, limit=5)
    payload = (inst[0].get("payload") or {}) if inst else {}
    city = str(payload.get("city") or payload.get("registered_city") or payload.get("location") or "").strip()
    coords = None
    for name, xy in _CITY_COORDS.items():
        if name in city.casefold():
            coords = {"city": city, "lat": xy[0], "lon": xy[1]}
            break
    return {"symbol": sym, "sector": payload.get("sector"), "city": city or None,
            "coords": coords,
            "note": ("HQ/registered city as stored in the instrument record." if coords else
                     "No verified operations location is stored for this company yet — ORBIT will not guess plant/office locations. The sector heatmap above uses real stored data.")}


@app.get("/api/topic-news")
def topic_news(symbol:str=Query(...), q:str=Query(...), user:str=Depends(require_owner)):
    """Block 4 live part: try a public web news search for '<symbol> <topic>'.
    Best-effort only — any failure is reported honestly, never invented."""
    import urllib.request, urllib.parse, xml.etree.ElementTree as ET
    sym = symbol.strip().upper()
    query = (sym + " " + q.strip())[:160]
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": query, "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    items = []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ORBIT personal research"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read(600000)
        root = ET.fromstring(data)
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            link = (it.findtext("link") or "").strip()
            pub = (it.findtext("pubDate") or "").strip()
            if title and link:
                items.append({"title": title, "link": link, "pubDate": pub, "source": "Google News RSS (live fetch)"})
            if len(items) >= 8:
                break
        return {"symbol": sym, "q": q, "live": items, "live_ok": True,
                "note": "Live headlines fetched just now. Open them to verify — headlines alone are not analysis."}
    except Exception as exc:
        return {"symbol": sym, "q": q, "live": [], "live_ok": False,
                "error": type(exc).__name__ + ": " + str(exc)[:160],
                "note": "Live fetch was blocked or unavailable right now (common for automated requests). Your stored newsletters below still work."}


class PortfolioIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=30)
    buy_price: float = Field(gt=0)
    quantity: float = Field(default=0, ge=0)
    note: str = Field(default="", max_length=500)


@app.get("/api/portfolio")
def get_portfolio(symbol:str|None=None,user:str=Depends(require_owner)):
    from .features import _series
    out = []
    for e in db.list_portfolio(symbol):
        rows = _series(e["symbol"])
        last = None
        if rows:
            v = rows[-1].get("adj_close") or rows[-1].get("close")
            last = float(v) if v is not None else None
        bp = float(e["buy_price"])
        pnl = round((last - bp) / bp * 100, 2) if (last is not None and bp) else None
        out.append({**e, "last_close": last, "pnl_pct": pnl})
    return {"entries": out, "note": "Practice only — no real trades. P&L vs the latest stored close."}


@app.post("/api/portfolio")
def post_portfolio(body:PortfolioIn,user:str=Depends(require_owner)):
    return db.add_portfolio(body.symbol, body.buy_price, body.quantity, body.note)


@app.delete("/api/portfolio/{entry_id}")
def del_portfolio(entry_id:int,user:str=Depends(require_owner)):
    return {"deleted": db.delete_portfolio(entry_id)}


@app.get("/api/agent/explain/{variable}")
def agent_explain(variable:str,user:str=Depends(require_owner)):
    return explain_variable(variable)


# --- Built-in explainer (the travelling "✦ Explain" popup): deterministic, offline,
#     explains the same stored data the screen shows — never invents facts. ---
from .explain import explain as explain_topic, list_topics


@app.get("/api/explain")
def explain_topics(user:str=Depends(require_owner)):
    return {"topics": list_topics()}


@app.get("/api/explain/{topic}")
def explain_one(topic:str, symbol:str=Query(""), user:str=Depends(require_owner)):
    return explain_topic(topic, (symbol or "").strip().upper() or None)


# --- Tappable data points: plain-English definition + industry median + good/bad health bar ---
@app.get("/api/term/{key}")
def term_lookup(key:str, symbol:str=Query(""), value:str=Query(""), label:str=Query(""),
                user:str=Depends(require_owner)):
    from .glossary import term_info
    return term_info(key, (symbol or "").strip().upper() or None, value or None, label or None)


@app.get("/api/ask")
def ask_helper(q:str=Query("", max_length=300), symbol:str=Query(""), term:str=Query(""),
               value:str=Query(""), user:str=Depends(require_owner)):
    """Mini explain-AI chat: deterministic answers from the glossary + stored data only."""
    from .glossary import answer_question
    return answer_question(q, (symbol or "").strip().upper() or None, term or None, value or None, None)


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
    change_1d_pct = None
    if len(payloads) >= 2:
        try:
            c1 = float(last.get("adj_close") or last.get("close"))
            c0 = float(payloads[-2].get("adj_close") or payloads[-2].get("close"))
            if c0:
                change_1d_pct = round((c1 / c0 - 1) * 100, 2)
        except Exception:
            change_1d_pct = None
    return {
        "symbol": symbol,
        "company": (db.get_records("instruments", symbol, limit=1) or [{}])[0].get("payload", {}).get("company_name", "") if db.get_records("instruments", symbol, limit=1) else "",
        "last_close": metrics.get("latest_close") or last.get("close"),
        "last_session": last.get("session_date"),
        "change_1d_pct": change_1d_pct,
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
async def suggest(q: str = Query("", max_length=60), user: str = Depends(require_owner)):
    """Autofill for EVERY listed NSE stock: full directory (symbol + company name)
    from the GitHub Indian-market archive, cached 12h in memory — nothing saved to Neon."""
    from .sources import github_stock_directory
    raw = (q or "").strip()
    qu = raw.upper().replace(" ", "")
    directory = []
    try:
        directory = await github_stock_directory("nse")
    except Exception:
        directory = []
    dir_names = {d["symbol"]: (d.get("name") or "") for d in directory}
    pool = sorted(set(KNOWN_TICKERS) | set(dir_names.keys()) | set(db.distinct_symbols())
                  | {w["symbol"] for w in db.list_watchlist()})
    if not qu:
        defaults = list(KNOWN_TICKERS[:12])
        return {"suggestions": defaults,
                "items": [{"s": s, "n": dir_names.get(s, "")} for s in defaults],
                "directory_symbols": len(dir_names), "can_open_any": True,
                "hint": "Type a stock symbol or company name — full NSE list loaded."}
    starts = [s for s in pool if s.startswith(qu)]
    contains = [s for s in pool if qu in s and s not in starts]
    name_hits = []
    if len(raw) >= 2 and len(starts) + len(contains) < 12:
        words = [w for w in re.split(r"[^a-z0-9]+", raw.lower()) if len(w) >= 2]
        if words:
            name_hits = [s for s in pool
                         if s not in starts and s not in contains
                         and all(w in (dir_names.get(s, "") or "").lower() for w in words)][:8]
    out = (starts + contains + name_hits)[:12]
    custom = qu if (len(qu) >= 2 and qu not in out and len(qu) <= 20
                    and all(c.isalnum() or c in "&.-" for c in qu)) else None
    return {"suggestions": out,
            "items": [{"s": s, "n": dir_names.get(s, "")} for s in out],
            "custom_ticker": custom, "directory_symbols": len(dir_names),
            "hint": ("Press Enter to open/autofetch " + custom + " online.") if custom else "Press Enter to open."}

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

@app.get("/api/storage")
def storage(user:str=Depends(require_owner)):
    return db.storage_stats()


@app.delete("/api/data")
def delete_all_data(confirm:str=Query(""), user:str=Depends(require_owner)):
    # Double safety: caller must send ?confirm=DELETE_ALL
    if confirm != "DELETE_ALL":
        raise HTTPException(400, "Send ?confirm=DELETE_ALL to clear ALL Neon data. This cannot be undone.")
    deleted = db.clear_all_data()
    return {"deleted_rows": deleted, "note": "ALL Neon records + user tables cleared. Re-fetch/re-import to restore. This cannot be undone."}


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

@app.get("/api/watchlist/quotes")
def watch_quotes(user: str = Depends(require_owner)):
    """Compact Kite-style watchlist: latest stored close + 1-day change for every
    watchlist stock, plus any bid/ask depth that a stored row actually carries
    (free sources usually don't — then depth is null and the UI says so honestly)."""
    from .features import _series
    out = []
    for w in db.list_watchlist():
        sym = w["symbol"]
        q = {"symbol": sym, "note": w.get("note") or "", "last_close": None,
             "change_1d_pct": None, "last_session": None, "depth": None}
        try:
            rows = _series(sym)
        except Exception:
            rows = []
        if rows:
            last = rows[-1]
            lc = last.get("adj_close") if last.get("adj_close") is not None else last.get("close")
            q["last_close"] = lc
            q["last_session"] = last.get("session_date")
            if len(rows) >= 2 and lc is not None:
                prev = rows[-2]
                pc = prev.get("adj_close") if prev.get("adj_close") is not None else prev.get("close")
                if pc:
                    try:
                        q["change_1d_pct"] = round((float(lc) / float(pc) - 1) * 100, 2)
                    except Exception:
                        pass
            bid = last.get("bid_price") if last.get("bid_price") is not None else last.get("bid")
            ask = last.get("ask_price") if last.get("ask_price") is not None else last.get("ask")
            bq = last.get("bid_quantity") if last.get("bid_quantity") is not None else last.get("bid_qty")
            aq = last.get("ask_quantity") if last.get("ask_quantity") is not None else last.get("ask_qty")
            if bid is not None or ask is not None:
                q["depth"] = {"bid": bid, "ask": ask, "bid_qty": bq, "ask_qty": aq,
                              "session_date": last.get("session_date")}
        out.append(q)
    return {"quotes": out,
            "note": "Prices are your latest stored closes. Bid/ask depth appears only when a stored row carries it — ORBIT's free sources give prices only, so it is usually null rather than invented."}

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


import pathlib as _pathlib
HTML=(_pathlib.Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8"))

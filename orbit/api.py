"""Private single-user ORBIT API and dashboard."""
import csv
import io
import os
import re
import json
import hashlib
import secrets
from fastapi import FastAPI, Depends, HTTPException, Query, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field
from . import db
from .agent import RetrievalAgent
from .analysis import analyse
from .archive import sync_public_archive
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
        raise HTTPException(502,"Acquisition agent failed safely: "+type(exc).__name__)


@app.get("/api/data")
def data(dataset:str=Query("market_daily"),symbol:str|None=None,source:str|None=None,
         limit:int=Query(5000,ge=1,le=20000),user:str=Depends(require_owner)):
    return db.get_records(dataset,symbol,limit,source)


@app.get("/api/analysis/{symbol}")
def analysis(symbol:str,user:str=Depends(require_owner)):
    return analyse(symbol)


@app.post("/api/import-csv")
async def import_csv(dataset:str=Form(...),source:str=Form(...),source_url:str=Form(""),
    licence_reference:str=Form(...),file:UploadFile=File(...),user:str=Depends(require_owner)):
    allowed={"market_daily","financials","ownership","events","macro_context"}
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
    writes=[]
    invalid_count=0

    if dataset=="market_daily":
        symbols={str(row.get("symbol") or "").upper() for row in rows}
        symbols.discard("")
        if not symbols:
            raise HTTPException(422,"Market CSV needs a symbol column.")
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
    else:
        for row in rows:
            symbol=str(row.get("symbol") or "INDIA").upper()
            obs=str(row.get("period_end") or row.get("quarter_end")
                    or row.get("event_date") or row.get("year") or "")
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

HTML="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ORBIT | Private Research</title><style>
:root{color-scheme:dark;--bg:#080b17;--panel:#111a2a;--line:#2b3852;--ink:#f2efe5;--muted:#a0aec3;--violet:#aa98ff;--gold:#d5be87}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 18% 0%,#302a50 0%,var(--bg) 55%);color:var(--ink);font:15px Inter,system-ui,sans-serif}
main{max-width:1260px;margin:auto;padding:32px 20px}.eyebrow{letter-spacing:.22em;color:var(--gold);font-size:11px}h1{font-size:36px;margin:8px 0}
.muted{color:var(--muted);line-height:1.55}.panel{background:#111a2aeb;border:1px solid var(--line);border-radius:14px;padding:17px;margin:12px 0}
.controls{display:flex;gap:9px;flex-wrap:wrap}.controls input,.controls select{background:#090f1d;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:12px;min-width:140px;flex:1}
button{border:0;background:var(--violet);color:#151124;font-weight:700;border-radius:8px;padding:12px 16px;cursor:pointer}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}
.status{font-size:12px;color:var(--gold)}.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:9px;border-bottom:1px solid var(--line);white-space:nowrap}
.good{color:#91d4ac}.warn{color:#e7c67d}.bad{color:#f18a8a}pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#cbd5e5;font-size:12px;max-height:320px;overflow:auto}
.small{font-size:12px}.section-title{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}label{display:block;color:var(--muted);font-size:12px;margin:8px 0}
</style></head><body><main>
<div class="eyebrow">ORBIT / PRIVATE RESEARCH ENGINE</div><h1>Data first. Evidence always.</h1>
<p class="muted">Single-user workspace · daily market data · independent-source checks · deterministic analysis. No broker login or paid API required.</p>
<section class="panel"><div class="section-title"><h2>Acquire research inputs</h2><span class="status">DAILY · NSE / BSE</span></div>
<div class="controls"><input id="symbols" value="TCS, INFY, RELIANCE" placeholder="Ticker symbols, comma separated">
<select id="exchange"><option value="nse">NSE</option><option value="bse">BSE</option></select>
<select id="days"><option value="365">1 year</option><option value="1825" selected>5 years</option><option value="3650">10 years</option></select>
<button id="acquire">Acquire + verify</button><button id="refresh">Refresh dashboard</button></div>
<p class="muted small">The agent tries TejHQ and Yahoo independently, checks daily OHLC values, and uses a GitHub archive mirror only as a recovery cache. Conflicting dates are quarantined.</p></section>
<div class="grid" id="sourceCards"></div>
<section class="panel"><div class="section-title"><h2>Stock analysis</h2><span class="status">RECONCILED INPUTS ONLY</span></div>
<div class="controls"><input id="analysisSymbol" value="TCS" placeholder="Symbol to analyse"><button id="analyse">Run analysis</button></div><div id="analysis"></div></section>
<section class="panel"><h2>Saved daily observations</h2><div class="controls"><input id="dataSymbol" value="TCS" placeholder="Symbol"><button id="loadData">Load prices</button></div><div class="tablewrap" id="data"></div></section>
<section class="panel"><h2>Import a licensed CSV dataset</h2>
<p class="muted small">Use only data whose individual dataset licence permits personal use. For Government Open Data, check the dataset metadata for GODL-India; third-party material may have different rights.</p>
<form id="importForm"><div class="controls"><select name="dataset"><option value="market_daily">Daily prices</option><option value="financials">Financial statements</option><option value="ownership">Ownership</option><option value="events">Corporate events</option><option value="macro_context">Macro context</option></select>
<input name="source" placeholder="Source name" required><input name="licence_reference" placeholder="Licence / terms URL" required><input name="source_url" placeholder="Dataset URL"></div>
<label>CSV file <input type="file" name="file" accept=".csv" required></label><button type="submit">Import CSV</button></form><pre id="importResult"></pre></section>
<section class="panel"><h2>Verification and acquisition log</h2><pre id="status">Loading…</pre></section>
<p class="muted small">Sources: TejHQ personal-use terms, Yahoo Finance personal-use access through yfinance, and a GitHub archive with a personal/non-commercial licence. Raw data is not redistributed. Inputs are not guaranteed accurate or complete. ORBIT does not scrape NSE/BSE websites.</p>
</main><script>
async function api(url,options={}){const r=await fetch(url,options);if(!r.ok){throw Error((await r.text()).slice(0,500))}return r.json()}
function esc(x){return String(x??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
async function refresh(){try{const s=await api("/api/status");document.querySelector("#status").textContent=JSON.stringify(s,null,2);document.querySelector("#sourceCards").innerHTML=(s.counts||[]).map(x=>"<article class='panel'><b>"+esc(x.dataset)+"</b><div class='status'>"+esc(x.quality_status)+"</div><div>"+Number(x.n).toLocaleString()+" records</div></article>").join("")||"<p class='muted'>No records stored yet.</p>"}catch(e){document.querySelector("#status").textContent=e.message}}
document.querySelector("#acquire").onclick=async()=>{const b=document.querySelector("#acquire");b.disabled=true;b.textContent="Acquiring…";try{const data=await api("/api/acquire",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({symbols:document.querySelector("#symbols").value.split(",").map(x=>x.trim()).filter(Boolean),exchange:document.querySelector("#exchange").value,lookback_days:Number(document.querySelector("#days").value)})});document.querySelector("#status").textContent=JSON.stringify(data,null,2);await refresh()}catch(e){alert(e.message)}finally{b.disabled=false;b.textContent="Acquire + verify"}};
document.querySelector("#refresh").onclick=refresh;
document.querySelector("#analyse").onclick=async()=>{try{const s=document.querySelector("#analysisSymbol").value.trim().toUpperCase();const x=await api("/api/analysis/"+encodeURIComponent(s));let cards="";for(const entry of Object.entries(x.metrics||{})){const k=entry[0],v=entry[1];cards+="<article class='panel'><div class='muted'>"+esc(k)+"</div><b>"+(v===null?"—":Number(v).toFixed(2))+"</b></article>"}let flags=(x.quality_flags||[]).map(v=>"<li class='warn'>"+esc(v)+"</li>").join("")||"<li class='good'>No quality warnings on reconciled records.</li>";document.querySelector("#analysis").innerHTML="<p class='muted'>Last session: "+esc(x.last_session)+" · "+x.market_rows+" consensus observations · "+x.financial_periods+" financial periods</p><div class='grid'>"+cards+"</div><h3>Quality flags</h3><ul>"+flags+"</ul><pre>"+esc(JSON.stringify(x.findings,null,2))+"</pre>"}catch(e){alert(e.message)}};
document.querySelector("#loadData").onclick=async()=>{try{const s=document.querySelector("#dataSymbol").value.trim().toUpperCase();const rows=await api("/api/data?dataset=market_daily&symbol="+encodeURIComponent(s)+"&limit=2000");const data=rows.filter(r=>r.source==="ORBIT_CONSENSUS");let html="<table><thead><tr><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th><th>Verification</th></tr></thead><tbody>";for(const r of data.slice(0,120)){const p=r.payload;html+="<tr><td>"+esc(p.session_date)+"</td><td>"+esc(p.open)+"</td><td>"+esc(p.high)+"</td><td>"+esc(p.low)+"</td><td>"+esc(p.close)+"</td><td>"+esc(p.volume)+"</td><td class='"+(r.quality_status==="cross_verified"?"good":"warn")+"'>"+esc(r.quality_status)+"</td></tr>"}html+="</tbody></table><p class='muted'>"+data.length+" consensus rows; newest first in storage.</p>";document.querySelector("#data").innerHTML=html}catch(e){alert(e.message)}};
document.querySelector("#importForm").onsubmit=async ev=>{ev.preventDefault();try{const result=await api("/api/import-csv",{method:"POST",body:new FormData(ev.target)});document.querySelector("#importResult").textContent=JSON.stringify(result,null,2);await refresh()}catch(e){document.querySelector("#importResult").textContent=e.message}};
refresh();
</script></body></html>"""

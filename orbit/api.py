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
<title>ORBIT | Private Research</title>
<style>
:root{color-scheme:dark;--bg:#080b17;--panel:#111a2a;--line:#2b3852;--ink:#f2efe5;--muted:#a0aec3;--violet:#aa98ff;--gold:#d5be87;--green:#91d4ac;--red:#f18a8a}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 18% 0%,#302a50 0%,var(--bg) 55%);color:var(--ink);font:15px Inter,system-ui,sans-serif}
main{max-width:1320px;margin:auto;padding:28px 20px}.eyebrow{letter-spacing:.22em;color:var(--gold);font-size:11px}h1{font-size:34px;margin:8px 0}h2{font-size:19px;margin:4px 0 14px}h3{font-size:14px;margin:18px 0 10px}
.muted{color:var(--muted);line-height:1.55}.small{font-size:12px}.panel{background:#111a2aeb;border:1px solid var(--line);border-radius:14px;padding:17px;margin:12px 0}
.controls{display:flex;gap:9px;flex-wrap:wrap}.controls input,.controls select{background:#090f1d;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:12px;min-width:140px;flex:1}
button{border:0;background:var(--violet);color:#151124;font-weight:700;border-radius:8px;padding:12px 16px;cursor:pointer}button:disabled{opacity:.5;cursor:wait}
.secondary{background:#202c42;color:var(--ink);border:1px solid var(--line)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(185px,1fr));gap:10px}.columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:10px}
.metric{background:#0c1424;border:1px solid var(--line);border-radius:10px;padding:13px}.metric .key{font-size:11px;color:var(--muted)}.metric .value{font-size:20px;font-weight:700;margin-top:7px}
.status{font-size:12px;color:var(--gold)}.good{color:var(--green)}.warn{color:#e7c67d}.bad{color:var(--red)}
.tablewrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px}th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);white-space:nowrap}
pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#cbd5e5;font-size:12px;max-height:300px;overflow:auto}
label{display:block;color:var(--muted);font-size:12px;margin:8px 0}.section-title{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
.badge{display:inline-block;background:#243047;color:#d6dcef;border-radius:99px;padding:4px 8px;font-size:11px}
svg{width:100%;height:190px;background:#0b1220;border-radius:10px}.tabs{display:flex;gap:8px;flex-wrap:wrap}
@media(max-width:600px){main{padding:16px 10px}h1{font-size:27px}.panel{padding:13px}}
</style></head><body><main>
<div class="eyebrow">ORBIT / PRIVATE RESEARCH ENGINE</div>
<h1>Data first. Evidence always.</h1>
<p class="muted">Single-user workspace · daily prices · source verification · company research · market context. No broker login, no order execution, and no paid data API required.</p>

<section class="panel">
  <div class="section-title"><h2>1 · Acquire daily stock history</h2><span class="badge">NSE / BSE · END OF DAY</span></div>
  <div class="controls">
    <input id="symbols" value="TCS, INFY, RELIANCE" placeholder="Symbols separated by commas">
    <select id="exchange"><option value="nse">NSE</option><option value="bse">BSE</option></select>
    <select id="days"><option value="365">1 year</option><option value="1825" selected>5 years</option><option value="3650">10 years</option></select>
    <button id="acquire">Acquire + verify</button>
    <button id="syncArchive" class="secondary">Sync free public datasets</button>
    <button id="refresh" class="secondary">Refresh</button>
  </div>
  <p class="muted small">TejHQ and Yahoo are queried separately. Invalid rows are quarantined. OHLC values are reconciled, while a GitHub Yahoo-derived mirror is a fallback only and never a second independent vote.</p>
  <pre id="acquireResult"></pre>
</section>

<div class="section-title"><h2>Data inventory</h2><span id="dbBackend" class="status"></span></div>
<div class="grid" id="sourceCards"></div>

<section class="panel">
  <div class="section-title"><h2>2 · Research a company</h2><span class="badge">DESCRIPTIVE ANALYSIS</span></div>
  <div class="controls"><input id="analysisSymbol" value="TCS" placeholder="NSE/BSE ticker"><button id="analyse">Run analysis</button></div>
  <div id="analysis"><p class="muted">Acquire data for a symbol, then run its research report here.</p></div>
</section>

<section class="panel">
  <h2>3 · Browse stored datasets</h2>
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
    </select>
    <input id="dataSymbol" value="TCS" placeholder="Symbol (blank for all)">
    <input id="dataSource" placeholder="Source filter (optional)">
    <button id="loadData">Load records</button>
  </div>
  <div class="tablewrap" id="data"></div>
</section>

<section class="panel">
  <div class="section-title"><h2>4 · Data sources and usage limits</h2><span class="badge">PERSONAL RESEARCH ONLY</span></div>
  <div id="sourceCatalog" class="columns"><p class="muted">Loading the source catalogue…</p></div>
</section>

<section class="panel">
  <h2>5 · Import a licensed CSV</h2>
  <p class="muted small">Daily prices, financial statements, shareholding, corporate events and macro observations can be imported. Every import records its source and licence reference. Imported prices remain source-labelled and do not enter the verified consensus series automatically.</p>
  <form id="importForm">
    <div class="controls">
      <select name="dataset">
        <option value="financials">Financial statements</option>
        <option value="ownership">Ownership</option>
        <option value="events">Corporate events</option>
        <option value="macro_context">Macro context</option>
        <option value="market_daily">Daily prices (raw import)</option>
      </select>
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
  <h2>6 · Source health and acquisition history</h2>
  <pre id="status">Loading…</pre>
</section>

<p class="muted small">TejHQ terms permit personal-use research but TejHQ does not hold NSE/BSE exchange licences. Yahoo Finance access through yfinance is unofficial and intended for personal use. The GitHub archive has a personal/non-commercial research licence and some data is Yahoo-derived. It is not exchange-authorised. ORBIT does not scrape NSE/BSE websites. Inputs can be missing, delayed or revised. No forecasts, buy/sell recommendations or trade execution.</p>
</main>
<script>
async function api(url,options={}){const response=await fetch(url,options);if(!response.ok)throw Error((await response.text()).slice(0,600));return response.json()}
function esc(value){return String(value??"").replace(/[&<>"]/g,function(ch){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[ch]})}
function fmt(value,digits=2){if(value===null||value===undefined||!Number.isFinite(Number(value)))return "—";return Number(value).toLocaleString(undefined,{maximumFractionDigits:digits})}
function metricCard(name,value){return "<div class='metric'><div class='key'>"+esc(name.replaceAll("_"," "))+"</div><div class='value'>"+esc(fmt(value))+"</div></div>"}
function drawChart(points){
  if(!points||points.length<2)return "<p class='muted small'>Not enough reconciled daily history to draw a price chart.</p>";
  const values=points.map(function(p){return Number(p.adjusted_close??p.close)}).filter(Number.isFinite);
  if(values.length<2)return "";
  const low=Math.min.apply(null,values),high=Math.max.apply(null,values),span=high-low||1;
  const coords=values.map(function(v,i){const x=12+i*876/(values.length-1);const y=174-(v-low)*154/span;return x.toFixed(1)+","+y.toFixed(1)}).join(" ");
  const svg="<svg viewBox='0 0 900 190' role='img' aria-label='Daily stock price history'><polyline fill='none' stroke='#aa98ff' stroke-width='2.5' points='"+coords+"'/></svg>";
  return svg+"<p class='muted small'>"+esc(points[0].date)+" → "+esc(points[points.length-1].date)+" · "+values.length+" sessions. Adjusted close is used where provided.</p>";
}
async function refresh(){
  try{
    const status=await api("/api/status");
    document.querySelector("#status").textContent=JSON.stringify(status,null,2);
    document.querySelector("#dbBackend").textContent="Storage: "+status.database_backend;
    const counts=status.counts||[];
    document.querySelector("#sourceCards").innerHTML=counts.map(function(row){
      return "<article class='metric'><div class='key'>"+esc(row.dataset)+" · "+esc(row.quality_status)+"</div><div class='value'>"+Number(row.n).toLocaleString()+"</div></article>";
    }).join("")||"<p class='muted'>No data stored yet. Acquire stock history or sync the public datasets.</p>";
  }catch(error){document.querySelector("#status").textContent=error.message}
}
document.querySelector("#acquire").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Acquiring…";
  try{
    const result=await api("/api/acquire",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({
      symbols:document.querySelector("#symbols").value.split(",").map(function(x){return x.trim()}).filter(Boolean),
      exchange:document.querySelector("#exchange").value,
      lookback_days:Number(document.querySelector("#days").value),
      datasets:["market_daily","financials","events","instruments"]
    })});
    document.querySelector("#acquireResult").textContent=JSON.stringify(result,null,2);
    await refresh();
  }catch(error){document.querySelector("#acquireResult").textContent=error.message}
  finally{button.disabled=false;button.textContent="Acquire + verify"}
};
document.querySelector("#syncArchive").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Syncing…";
  try{
    const result=await api("/api/sync-public",{method:"POST"});
    document.querySelector("#acquireResult").textContent=JSON.stringify(result,null,2);
    await refresh();
  }catch(error){document.querySelector("#acquireResult").textContent=error.message}
  finally{button.disabled=false;button.textContent="Sync free public datasets"}
};
document.querySelector("#refresh").onclick=refresh;
document.querySelector("#analyse").onclick=async function(){
  const button=this;button.disabled=true;button.textContent="Analysing…";
  try{
    const symbol=document.querySelector("#analysisSymbol").value.trim().toUpperCase();
    const report=await api("/api/analysis/"+encodeURIComponent(symbol));
    let cards="";
    Object.entries(report.metrics||{}).forEach(function(entry){cards+=metricCard(entry[0],entry[1])});
    const flags=(report.quality_flags||[]).map(function(flag){return "<li class='warn'>"+esc(flag)+"</li>"}).join("")||"<li class='good'>No stored price-quality warnings.</li>";
    const financial=(report.financial_findings||[]).map(function(item){return metricCard(item.metric,item.value)}).join("")||"<p class='muted'>No financial statements currently stored. Yahoo statements may be missing; CSV import is available.</p>";
    const ownership=(report.ownership_changes_percentage_points||{});
    let ownerCards="";
    Object.entries(ownership).forEach(function(entry){ownerCards+=metricCard(entry[0]+" change (percentage points)",entry[1])});
    if(!ownerCards)ownerCards="<p class='muted'>Ownership changes require at least two imported quarterly shareholding snapshots.</p>";
    const events=(report.recent_events||[]).map(function(item){
      return "<tr><td>"+esc(item.event_date)+"</td><td>"+esc(item.event_type)+"</td><td>"+esc(item.title||item.purpose)+"</td></tr>";
    }).join("");
    const contexts=report.market_context||{};
    const contextCards=Object.entries(contexts).map(function(entry){
      return "<div class='metric'><b>"+esc(entry[0].replaceAll("_"," "))+"</b><pre>"+esc(JSON.stringify(entry[1],null,2))+"</pre></div>";
    }).join("");
    document.querySelector("#analysis").innerHTML=
      "<p class='muted'>"+esc(report.company.company_name||report.symbol)+" · "+esc(report.company.sector||"Sector not available")+
      " · last session "+esc(report.last_session||"—")+" · "+report.market_rows+" consensus observations</p>"+
      "<h3>Daily price history</h3>"+drawChart(report.price_history)+
      "<h3>Market metrics</h3><div class='grid'>"+cards+"</div>"+
      "<h3>Financial observations</h3><div class='grid'>"+financial+"</div>"+
      "<p class='muted small'>Latest vendor statement period: "+esc(report.latest_financial_period?.period_end||"—")+
      " · basis: "+esc(report.latest_financial_period?.statement_basis||"not specified")+"</p>"+
      "<h3>Ownership changes</h3><div class='grid'>"+ownerCards+"</div>"+
      "<h3>Data quality</h3><ul>"+flags+"</ul>"+
      "<p class='muted small'>Provider row counts: "+esc(JSON.stringify(report.verification_counts))+
      " · source coverage: "+esc(JSON.stringify(report.provider_coverage))+"</p>"+
      "<h3>Recent company events</h3><div class='tablewrap'><table><thead><tr><th>Date</th><th>Type</th><th>Description</th></tr></thead><tbody>"+events+"</tbody></table></div>"+
      "<h3>Macro and institutional context</h3><div class='columns'>"+contextCards+"</div>"+
      "<p class='muted small'>"+esc(report.analysis_scope)+"</p>";
  }catch(error){document.querySelector("#analysis").textContent=error.message}
  finally{button.disabled=false;button.textContent="Run analysis"}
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
      "</td><td class='"+(row.quality_status==="cross_verified"?"good":"warn")+"'>"+esc(row.quality_status)+
      "</td><td><details><summary>View fields</summary><pre>"+esc(JSON.stringify(row.payload,null,2))+"</pre></details></td></tr>";
    });
    html+="</tbody></table><p class='muted small'>Showing "+Math.min(records.length,250)+" of "+records.length+" returned records.</p>";
    document.querySelector("#data").innerHTML=html;
  }catch(error){document.querySelector("#data").textContent=error.message}
  finally{button.disabled=false}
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
      return "<article class='metric'><b>"+esc(item.name)+"</b><div class='key'>"+esc(item.access)+"</div><p class='muted small'>"+esc(item.note||item.datasets||"")+"</p><a class='small' href='"+esc(item.terms)+"' target='_blank' rel='noopener'>Terms and source details</a></article>";
    }).join("");
  }catch(error){document.querySelector("#sourceCatalog").textContent=error.message}
}
loadSourceCatalog();
refresh();
</script></body></html>"""

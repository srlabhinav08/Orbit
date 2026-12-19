"""HTTP API and web dashboard for ORBIT's tenant-aware data service."""
import json, os
from datetime import datetime, timezone
from fastapi import FastAPI, Header, HTTPException, Depends, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from .models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus, Provenance
from .registry import ConnectorRegistry
from .agent import RetrievalAgent
from .research_agent import ResearchAgent
from .connectors.json_feed import ContractedJSONFeed
from .connectors.mospi import MospiCPIConnector
from .connectors.world_bank import WorldBankMacroConnector
from .connectors.tejhq import TejHQDailyConnector
from .importer import import_records
from .storage import read_envelopes, save_envelopes
from .features import calculate_price_features

app=FastAPI(title="ORBIT Data Intelligence",version="0.3.0")
registry=ConnectorRegistry()
registry.register(ContractedJSONFeed())
registry.register(MospiCPIConnector())
registry.register(WorldBankMacroConnector())
registry.register(TejHQDailyConnector())
agent=RetrievalAgent(registry)
research_agent=ResearchAgent()

def tenant_from_key(x_api_key: str|None=Header(default=None)):
    if not x_api_key: raise HTTPException(401,"API key required.")
    mapping=json.loads(os.getenv("ORBIT_TENANT_KEYS","{}"))
    if os.getenv("ORBIT_PRIVATE_PERSONAL_MODE","false").lower()=="true":
        tenant_ids={str(value) for value in mapping.values()}
        if os.getenv("ORBIT_API_KEY"):
            tenant_ids.add("default")
        if len(tenant_ids)>1:
            raise HTTPException(503,"Private personal mode permits exactly one tenant. Remove additional tenant keys.")
    tenant=mapping.get(x_api_key)
    if not tenant and os.getenv("ORBIT_API_KEY") and x_api_key==os.getenv("ORBIT_API_KEY"):
        tenant="default"
    if not tenant: raise HTTPException(403,"Invalid API key.")
    return str(tenant)

class ImportPayload(BaseModel):
    dataset: Dataset
    source: str=Field(min_length=2,max_length=120)
    source_url: str|None=None
    records: list[dict]=Field(min_length=1,max_length=20000)

@app.get("/health")
async def health(): return {"status":"ok","service":"orbit-data-service","version":"0.3.0"}

@app.get("/v1/datasets")
async def datasets():
    return [{"id":d.value,"label":d.name.replace("_"," ").title()} for d in Dataset]

@app.post("/v1/acquire",response_model=list[DataEnvelope])
async def acquire(body: AcquisitionRequest,tenant: str=Depends(tenant_from_key)):
    request=body.model_copy(update={"tenant_id":tenant})
    output=await agent.run(request)
    # Deterministic stock price features are calculated only from the tenant's
    # authorised, already-persisted daily market records.
    if Dataset.DERIVED in request.datasets:
      for symbol in request.symbols:
        history=read_envelopes(tenant,Dataset.MARKET_DAILY.value,symbol,5000)
        rows=[row for env in history for row in env.get("records",[])]
        metrics=calculate_price_features(rows)
        if metrics:
          output.append(DataEnvelope(dataset=Dataset.DERIVED,symbol=symbol,status=DataStatus.AVAILABLE,
            records=[{"symbol":symbol,"metric":key,"value":value,"window":"daily_history",
              "as_of":datetime.now(timezone.utc).date().isoformat(),"formula_version":"1.0",
              "inputs":["market_daily.close","market_daily.volume","market_daily.delivery_pct"]}
              for key,value in metrics.items()],
            provenance=[Provenance(source="ORBIT deterministic feature engine",
              retrieved_at=datetime.now(timezone.utc),permitted_use="derived_from_tenant_authorised_data")]))
      save_envelopes(tenant,[x for x in output if x.dataset==Dataset.DERIVED])
    return output

@app.post("/v1/import",response_model=list[DataEnvelope])
async def import_data(body: ImportPayload,tenant: str=Depends(tenant_from_key)):
    try: envelopes=import_records(body.dataset,body.records,body.source,body.source_url)
    except ValueError as exc: raise HTTPException(422,str(exc))
    save_envelopes(tenant,envelopes)
    return envelopes

@app.get("/v1/research/{symbol}")
async def research(symbol: str,tenant: str=Depends(tenant_from_key)):
    try:
        return await research_agent.analyze(tenant,symbol)
    except ValueError as exc:
        raise HTTPException(422,str(exc))

@app.get("/v1/data")
async def get_data(dataset: Dataset|None=None,symbol: str|None=None,limit: int=Query(500,ge=1,le=5000),
                   tenant: str=Depends(tenant_from_key)):
    return read_envelopes(tenant,dataset.value if dataset else None,symbol,limit)

@app.get("/",response_class=HTMLResponse)
async def dashboard(): return DASHBOARD

DASHBOARD="""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ORBIT | Data Intelligence</title><style>
:root{color-scheme:dark;--bg:#080c17;--panel:#111a2b;--line:#28334c;--ink:#f1eee3;--muted:#9aa8bd;--accent:#b39aff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 18% 0%,#29234b 0%,var(--bg) 52%);color:var(--ink);font:15px Inter,system-ui,sans-serif}
main{max-width:1200px;margin:auto;padding:34px 22px}.eyebrow{color:var(--accent);letter-spacing:.2em;font-size:11px}h1{font-size:36px;margin:9px 0}.sub{color:var(--muted);max-width:760px;line-height:1.6}
.panel{background:#111a2bdd;border:1px solid var(--line);border-radius:15px;padding:17px}.controls{display:flex;gap:10px;flex-wrap:wrap;margin:24px 0}.controls input{background:#0b1120;border:1px solid var(--line);color:var(--ink);padding:12px;border-radius:8px;min-width:190px;flex:1}
button{background:var(--accent);color:#100d1c;border:0;border-radius:8px;padding:12px 16px;font-weight:700;cursor:pointer}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(265px,1fr));gap:13px}.panel h2{font-size:15px;margin:0 0 9px}.status{font-size:11px;letter-spacing:.1em;color:#e9cf94}.muted{color:var(--muted);font-size:13px;line-height:1.5}.records{font-size:12px;max-height:210px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;color:#cbd6e8}.notice{margin-top:18px;color:var(--muted);font-size:12px}.hidden{display:none}.findings{font-size:13px;line-height:1.65;color:#cbd6e8;padding-left:20px}.findings li{margin:5px 0}.research-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:13px;margin-top:14px}
</style></head><body><main><div class="eyebrow">ORBIT / DATA INTELLIGENCE</div><h1>Research data, with provenance.</h1>
<p class="sub">Daily-frequency research for days to months. This private ORBIT instance retrieves daily end-of-day stock history and public India macro context, then analyses your stored datasets.</p>
<section class="panel"><div class="controls"><input id="key" type="password" placeholder="Your ORBIT API key"><input id="symbols" value="TCS, INFY" placeholder="Symbols"><button id="acquire">Acquire data + analyse</button><button id="history">Load saved data</button><button id="analyze">Analyse saved data</button></div><p class="muted">Your API key is used only in this browser session and is not stored by this page.</p></section>
<div class="grid" id="cards" style="margin-top:14px"></div>
<section class="panel hidden" id="researchPanel" style="margin-top:14px"><h2>Research agent output</h2><div id="researchResults"></div></section>
<p class="notice">No fabricated market values. Daily NSE EOD OHLCV is provided through the TejHQ personal-use connector for this single-user private instance. A free TejHQ key adds delivery data. Do not share raw data with other users; exchange terms apply independently.</p></main>
<script>
const names=[["instruments","Company directory"],["market_daily","Daily market data"],["financials","Financial statements"],["ownership","Ownership & pledges"],["events","Corporate events & filings"],["derived","Derived research variables"],["macro_context","India macro context"]];
const cards=document.querySelector('#cards'),key=document.querySelector('#key');
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function show(items){cards.innerHTML=items.map(x=>{const label=names.find(n=>n[0]===x.dataset)?.[1]||x.dataset;const records=x.records||[];return '<article class="panel"><h2>'+esc(label)+'</h2><div class="status">'+esc(x.status)+'</div><p class="muted">'+esc((x.warnings||[]).join(' ')||'Data returned with source provenance.')+'</p><p class="muted">Records: '+records.length+'</p><div class="records">'+esc(records.length?JSON.stringify(records.slice(0,8),null,2):'No records available')+'</div></article>'}).join('')}
async function call(url,options={}){const k=key.value.trim();if(!k)throw Error('Enter your API key first.');const r=await fetch(url,{...options,headers:{'x-api-key':k,...(options.headers||{})}});if(!r.ok)throw Error((await r.text()).slice(0,300));return r.json()}
async function analyseSymbols(symbols){const panel=document.querySelector('#researchPanel'),target=document.querySelector('#researchResults');panel.classList.remove('hidden');target.textContent='Analysing the tenant-stored data...';try{const reports=await Promise.all(symbols.map(s=>call('/v1/research/'+encodeURIComponent(s))));target.innerHTML='<div class="research-grid">'+reports.map(r=>'<article><h3>'+esc(r.company_name||r.symbol)+' ('+esc(r.symbol)+')</h3><p class="muted">Coverage: '+esc(r.coverage_families_available)+' / '+esc(r.coverage_families_total)+' data families · Mode: '+esc(r.analysis_mode||'deterministic')+'</p>'+(r.ai_summary?'<p>'+esc(r.ai_summary).replace(/\\n/g,'<br>')+'</p>':'')+'<h4>Evidence</h4><ul class="findings">'+(r.findings||[]).map(f=>'<li><b>'+esc(f.fact)+'</b>: '+esc(f.value)+' '+esc(f.unit)+' <span class="muted">('+esc(f.basis)+')</span></li>').join('')+'</ul><h4>Data quality and limitations</h4><ul class="findings">'+[...(r.quality_flags||[]),...(r.caveats||[])].map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></article>').join('')+'</div>';}catch(e){target.textContent=e.message;}}
show(names.map(n=>({dataset:n[0],status:'AWAITING REQUEST',records:[],warnings:['Enter your API key and request data.']})));
document.querySelector('#acquire').onclick=async()=>{try{const symbols=document.querySelector('#symbols').value.split(',').map(x=>x.trim().toUpperCase()).filter(Boolean);const data=await call('/v1/acquire',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({tenant_id:'ignored',symbols,datasets:names.map(x=>x[0]),lookback_days:365,frequency:'1d'})});show(data);await analyseSymbols(symbols);}catch(e){alert(e.message)}};
document.querySelector('#history').onclick=async()=>{try{const data=await call('/v1/data?limit=500');show(data)}catch(e){alert(e.message)}};
document.querySelector('#analyze').onclick=async()=>{try{const symbols=document.querySelector('#symbols').value.split(',').map(x=>x.trim().toUpperCase()).filter(Boolean);await analyseSymbols(symbols);}catch(e){alert(e.message)}};
</script></body></html>"""

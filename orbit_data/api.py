from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from .models import AcquisitionRequest, DataEnvelope, Dataset, DataStatus
from .registry import ConnectorRegistry
from .orchestrator import RetrievalOrchestrator
from .features import calculate_price_features

app = FastAPI(title="ORBIT Data Service", version="0.1.0")
registry = ConnectorRegistry()
orchestrator = RetrievalOrchestrator(registry)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "orbit-data-service"}


@app.post("/v1/acquire", response_model=list[DataEnvelope])
async def acquire(request: AcquisitionRequest):
    # Tenant ID is mandatory in the contract. Production deployment must authenticate
    # the caller and derive tenant_id from its verified identity, not trust request JSON.
    return await orchestrator.execute(request)


@app.get("/v1/datasets")
async def datasets():
    return [{"id": d.value, "label": d.name.replace("_", " ").title()} for d in Dataset]


@app.get("/", response_class=HTMLResponse)
async def dashboard():
    return DASHBOARD


DASHBOARD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ORBIT | Data Intelligence</title>
<style>
:root{color-scheme:dark;--bg:#090d18;--panel:#111a2b;--line:#27334b;--ink:#f1eee3;--muted:#9aa8bd;--accent:#a88cff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 20% 0%,#24234a 0%,var(--bg) 48%);color:var(--ink);font:15px Inter,system-ui,sans-serif}
main{max-width:1180px;margin:auto;padding:36px 22px}.eyebrow{color:var(--accent);letter-spacing:.18em;font-size:11px}
h1{font-size:34px;margin:8px 0}.sub{color:var(--muted);max-width:720px;line-height:1.6}
form,.panel{background:#111a2bdd;border:1px solid var(--line);border-radius:16px;padding:18px}
form{display:flex;gap:12px;flex-wrap:wrap;margin:26px 0}input{background:#0a1120;border:1px solid var(--line);color:var(--ink);padding:12px;border-radius:9px;flex:1;min-width:190px}
button{background:var(--accent);color:#100d1c;border:0;border-radius:9px;padding:12px 18px;font-weight:700;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}.panel h2{font-size:15px;margin:0 0 10px}.status{font-size:12px;color:#e6c987}.detail{color:var(--muted);font-size:13px;line-height:1.5}
pre{white-space:pre-wrap;overflow-wrap:anywhere;color:#c9d5e8}.foot{color:var(--muted);font-size:12px;margin-top:24px}
</style></head><body><main>
<div class="eyebrow">ORBIT / DATA INTELLIGENCE SERVICE</div><h1>Research data, with provenance.</h1>
<p class="sub">Daily-frequency acquisition for short-term research. The retrieval planner can use only approved connectors; every dataset reports its availability and source status.</p>
<form id="request"><input id="symbols" aria-label="Symbols" placeholder="Symbols, e.g. TCS, INFY" value="TCS, INFY"><button>Acquire datasets</button></form>
<section class="grid" id="cards"></section><p class="foot">No live market values are fabricated. Connectors remain disabled until access, storage and tenant-display rights are verified.</p>
</main><script>
const names=[["instruments","Company directory"],["market_daily","Daily market data"],["financials","Financial statements"],["ownership","Shareholding & pledges"],["events","Corporate events & filings"],["derived","Derived research variables"]];
const cards=document.querySelector('#cards');
function render(items){cards.innerHTML=items.map(x=>{const label=names.find(n=>n[0]===x.dataset)?.[1]||x.dataset;return '<article class="panel"><h2>'+label+'</h2><div class="status">'+x.status+'</div><p class="detail">'+((x.warnings||[]).join(' ')||'No records returned. Configure an authorised source to populate this dataset.')+'</p><p class="detail">Records: '+((x.records||[]).length)+'</p></article>'}).join('')}
render(names.map(n=>({dataset:n[0],status:'NOT CONFIGURED',records:[],warnings:[]})));
document.querySelector('#request').addEventListener('submit',async e=>{e.preventDefault();const symbols=document.querySelector('#symbols').value.split(',').map(s=>s.trim().toUpperCase()).filter(Boolean);if(!symbols.length)return;const button=e.target.querySelector('button');button.disabled=true;button.textContent='Requesting…';try{const r=await fetch('/v1/acquire',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({tenant_id:'local-demo',symbols,datasets:names.map(n=>n[0]),lookback_days:365,frequency:'1d'})});if(!r.ok)throw new Error('API returned '+r.status);render(await r.json())}catch(err){cards.innerHTML='<article class="panel"><h2>Request failed</h2><p class="detail">'+err.message+'</p></article>'}finally{button.disabled=false;button.textContent='Acquire datasets'}});
</script></body></html>"""

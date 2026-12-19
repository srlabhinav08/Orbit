"""Deterministic analysis over ORBIT's reconciled daily observations."""
from collections import defaultdict
from datetime import date, datetime, timezone
import math
from statistics import mean, stdev
from .db import get_records


def _num(value):
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError):
        return None


def analyse(symbol):
    symbol=symbol.strip().upper()
    stored=get_records("market_daily",symbol,limit=15000,source="ORBIT_CONSENSUS")
    rows=[]
    for item in stored:
        p=item["payload"]
        rows.append({**p,"quality_status":item["quality_status"],"quality_flags":item["quality_flags"]})
    rows.sort(key=lambda x:x.get("session_date",""))
    closes=[_num(r.get("close")) for r in rows]
    closes=[x for x in closes if x is not None]
    volumes=[_num(r.get("volume")) for r in rows]
    findings=[]
    def ret(n):
        return (closes[-1]/closes[-n-1]-1)*100 if len(closes)>n and closes[-n-1] else None
    metrics={
        "return_1m_pct":ret(21),"return_3m_pct":ret(63),
        "return_6m_pct":ret(126),"return_1y_pct":ret(252),
    }
    for n in (20,60):
        sample=closes[-(n+1):]
        returns=[sample[i]/sample[i-1]-1 for i in range(1,len(sample)) if sample[i-1]]
        metrics[f"volatility_{n}d_annual_pct"]=stdev(returns)*math.sqrt(252)*100 if len(returns)>1 else None
    peak=0.0
    drawdowns=[]
    for value in closes[-252:]:
        peak=max(peak,value)
        if peak:
            drawdowns.append((value/peak-1)*100)
    metrics["max_drawdown_1y_pct"]=min(drawdowns) if drawdowns else None
    usable_volumes=[x for x in volumes if x is not None]
    baseline=mean(usable_volumes[-21:-1]) if len(usable_volumes)>=21 else 0
    metrics["volume_vs_20d_avg"]=usable_volumes[-1]/baseline if baseline else None
    latest_delivery=next((_num(r.get("delivery_pct")) for r in reversed(rows) if r.get("delivery_pct") is not None),None)
    metrics["latest_delivery_pct"]=latest_delivery
    for key,value in metrics.items():
        if value is not None:
            findings.append({"metric":key,"value":round(value,4),
                "unit":"percent" if key.endswith("_pct") else "ratio",
                "basis":"ORBIT reconciled daily bars"})
    financial_rows=get_records("financials",symbol,limit=200)
    periods=[x["payload"] for x in financial_rows]
    periods.sort(key=lambda x:x.get("period_end",""))
    if periods:
        latest=periods[-1]
        revenue=_num(latest.get("revenue"))
        operating=_num(latest.get("operating_profit"))
        net=_num(latest.get("net_profit"))
        if revenue not in (None,0):
            if operating is not None:
                findings.append({"metric":"operating_margin_pct","value":round(operating/revenue*100,4),
                    "unit":"percent","basis":latest.get("period_end")})
            if net is not None:
                findings.append({"metric":"net_margin_pct","value":round(net/revenue*100,4),
                    "unit":"percent","basis":latest.get("period_end")})
        previous=next((p for p in reversed(periods[:-1])
            if p.get("period_end","")[:4] < latest.get("period_end","")[:4]
            and p.get("period_end","")[5:7] == latest.get("period_end","")[5:7]),None)
        if previous:
            old=_num(previous.get("revenue"))
            if old not in (None,0) and revenue is not None:
                findings.append({"metric":"revenue_change_yoy_pct",
                    "value":round((revenue/old-1)*100,4),"unit":"percent",
                    "basis":str(previous.get("period_end"))+" to "+str(latest.get("period_end"))})
    # Counts are computed from every provider row, not only the consensus table.
    all_prices=get_records("market_daily",symbol,limit=30000)
    verification=defaultdict(int)
    for row in all_prices:
        if row["source"] != "ORBIT_CONSENSUS":
            verification[row["quality_status"]]+=1
    flags=[]
    if verification.get("conflict"):
        flags.append(str(verification["conflict"])+" provider rows are involved in close conflicts and were excluded from consensus.")
    if verification.get("single_source"):
        flags.append(str(verification["single_source"])+" provider rows are single-source and not cross-verified.")
    if verification.get("invalid"):
        flags.append(str(verification["invalid"])+" invalid price rows were quarantined.")
    if not rows:
        flags.append("No reconciled daily price history is stored yet.")
    latest_date=rows[-1].get("session_date") if rows else None
    if latest_date:
        try:
            age=(date.today()-date.fromisoformat(latest_date)).days
            if age>7:
                flags.append("Latest daily price observation is "+str(age)+" calendar days old.")
        except ValueError:
            flags.append("Latest price date could not be parsed.")
    events=get_records("events",symbol,limit=500)
    instruments=get_records("instruments",symbol,limit=5)
    return {
        "symbol":symbol,"generated_at":datetime.now(timezone.utc).isoformat(),
        "company":instruments[0]["payload"] if instruments else {"symbol":symbol},
        "last_session":latest_date,"market_rows":len(rows),
        "verification_counts":dict(verification),"metrics":metrics,
        "findings":findings,"quality_flags":flags,
        "financial_periods":len(periods),"latest_financial_period":periods[-1] if periods else None,
        "corporate_events":len(events),
        "macro_context_available":bool(get_records("macro_context","INDIA",limit=20)),
        "analysis_scope":"Descriptive research only. No forecasts or buy/sell recommendations.",
    }

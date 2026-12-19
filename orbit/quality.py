"""Price validation and independent-source reconciliation."""
from datetime import date
import math

NUMERIC=("open","high","low","close")


def _number(value):
    if value in (None,""):
        return None
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (TypeError,ValueError):
        return None


def normalize_bar(row,symbol,source):
    raw_date=row.get("session_date") or row.get("date") or row.get("Date") or row.get("Datetime")
    if raw_date is None:
        return None,["missing_session_date"]
    try:
        session=str(raw_date)[:10]
        date.fromisoformat(session)
    except ValueError:
        return None,["invalid_session_date"]
    out={"symbol":symbol.upper(),"session_date":session,
        "open":_number(row.get("open",row.get("Open"))),
        "high":_number(row.get("high",row.get("High"))),
        "low":_number(row.get("low",row.get("Low"))),
        "close":_number(row.get("close",row.get("Close"))),
        "adj_close":_number(row.get("adj_close",row.get("Adj Close",row.get("Adj_Close")))),
        "volume":_number(row.get("volume",row.get("Volume"))),
        "dividend":_number(row.get("dividend",row.get("Dividends"))),
        "stock_splits":_number(row.get("stock_splits",row.get("Stock Splits"))),
        "delivery_quantity":_number(row.get("delivery_quantity",row.get("delivery_qty"))),
        "delivery_pct":_number(row.get("delivery_pct"))}
    flags=[]
    if out["close"] is None or out["close"]<=0:
        flags.append("missing_or_nonpositive_close")
    if any(out[k] is None for k in NUMERIC):
        flags.append("missing_ohlc_field")
    elif (out["high"]<out["low"] or out["high"]<max(out["open"],out["close"])
          or out["low"]>min(out["open"],out["close"])):
        flags.append("invalid_ohlc_range")
    if out["volume"] is not None and out["volume"]<0:
        flags.append("negative_volume")
    if out["volume"] is not None and not out["volume"].is_integer():
        flags.append("non_integer_volume")
    if out["delivery_quantity"] is not None and out["delivery_quantity"] < 0:
        flags.append("negative_delivery_quantity")
    if out["delivery_pct"] is not None and not 0 <= out["delivery_pct"] <= 100:
        flags.append("delivery_pct_out_of_range")
    out["volume"]=int(out["volume"]) if out["volume"] is not None and out["volume"]>=0 else None
    out["delivery_quantity"]=int(out["delivery_quantity"]) if out["delivery_quantity"] is not None and out["delivery_quantity"]>=0 else None
    return out,flags


def validate_rows(rows,symbol,source):
    valid,invalid={},[]
    for raw in rows or []:
        row,flags=normalize_bar(raw,symbol,source)
        if row is None or flags:
            invalid.append({"raw":raw,"flags":flags})
            continue
        if row["session_date"] in valid:
            invalid.append({"raw":raw,"flags":["duplicate_session_date"]})
            continue
        valid[row["session_date"]]=row
    return list(valid.values()),invalid


def reconcile(primary_rows,secondary_rows,primary_name="tejhq",secondary_name="yahoo",tolerance_pct=1.0):
    """Compare independent source groups; never count a Yahoo mirror as a second vote."""
    a={r["session_date"]:r for r in primary_rows}
    b={r["session_date"]:r for r in secondary_rows}
    consensus=[]
    status_map={primary_name:{},secondary_name:{}}
    for session in sorted(set(a)|set(b)):
        left,right=a.get(session),b.get(session)
        if left and right:
            x,y=left["close"],right["close"]
            diff=abs(x-y)/max((abs(x)+abs(y))/2,1e-9)*100
            if diff<=tolerance_pct:
                flags=[f"close_difference_pct={diff:.4f}"]
                chosen=dict(left,verification_sources=[primary_name,secondary_name])
                consensus.append((chosen,"cross_verified",flags))
                status_map[primary_name][session]=("cross_verified",flags)
                status_map[secondary_name][session]=("cross_verified",flags)
            else:
                flags=[f"close_mismatch_pct={diff:.4f}","quarantined_no_consensus"]
                status_map[primary_name][session]=("conflict",flags)
                status_map[secondary_name][session]=("conflict",flags)
        else:
            row=left or right
            name=primary_name if left else secondary_name
            flags=["only_one_independent_source_available"]
            consensus.append((dict(row,verification_sources=[name]),"single_source",flags))
            status_map[name][session]=("single_source",flags)
    return consensus,status_map

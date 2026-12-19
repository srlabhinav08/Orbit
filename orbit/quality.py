"""Price validation and independent-source reconciliation."""
from datetime import date, datetime
import math
import re

PRICE_FIELDS = ("open", "high", "low", "close")


def _number(value):
    if value in (None, ""):
        return None
    if isinstance(value, str):
        # Real-world exports use thousands separators, currency signs and %.
        value = value.strip().replace(",", "").replace("₹", "").replace("$", "").rstrip("%")
        value = re.sub(r"^-$", "", value)
        if value in (None, ""):
            return None
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


_DATE_FORMATS = (
    "%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%m-%y", "%d/%m/%y",
    "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%b %d, %Y", "%Y-%m-%d %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
)


def parse_session_date(raw):
    """Accept ISO, NSE-style DD-MM-YYYY, Excel and Yahoo-style dates."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def normalize_bar(row, symbol, source):
    lowered = {str(k).strip().lower(): v for k, v in (row or {}).items()}
    raw_date = (row.get("session_date") or row.get("date") or row.get("Date")
                or row.get("Datetime") or lowered.get("timestamp"))
    session = parse_session_date(raw_date)
    if session is None:
        return None, ["missing_or_unparseable_session_date"]
    def pick(*names):
        for name in names:
            if name in row and row[name] not in (None, ""):
                return row[name]
            if name.lower() in lowered and lowered[name.lower()] not in (None, ""):
                return lowered[name.lower()]
        return None

    out = {
        "symbol": symbol.upper(), "session_date": session,
        "open": _number(pick("open", "Open")),
        "high": _number(pick("high", "High")),
        "low": _number(pick("low", "Low")),
        "close": _number(pick("close", "Close", "adj_close_px", "last_price", "closing_price")),
        "adj_close": _number(pick("adj_close", "Adj Close", "Adj_Close", "adjusted_close")),
        "volume": _number(pick("volume", "Volume", "vol", "quantity", "qty", "shares_traded")),
        "dividend": _number(pick("dividend", "Dividends")),
        "stock_splits": _number(pick("stock_splits", "Stock Splits")),
        "delivery_quantity": _number(pick("delivery_quantity", "delivery_qty")),
        "delivery_pct": _number(pick("delivery_pct")),
    }
    flags = []
    if out["close"] is None or out["close"] <= 0:
        flags.append("missing_or_nonpositive_close")
    if any(out[k] is None for k in PRICE_FIELDS):
        flags.append("missing_ohlc_field")
    elif any(out[k] <= 0 for k in PRICE_FIELDS):
        flags.append("nonpositive_ohlc_value")
    else:
        if (out["high"] < out["low"] or out["high"] < max(out["open"], out["close"])
                or out["low"] > min(out["open"], out["close"])):
            flags.append("invalid_ohlc_range")
    if out["volume"] is None:
        flags.append("missing_volume")
    elif out["volume"] < 0:
        flags.append("negative_volume")
    elif not out["volume"].is_integer():
        flags.append("non_integer_volume")
    if out["delivery_quantity"] is not None and out["delivery_quantity"] < 0:
        flags.append("negative_delivery_quantity")
    if (out["delivery_quantity"] is not None and out["volume"] is not None
            and out["delivery_quantity"] > out["volume"]):
        flags.append("delivery_quantity_exceeds_volume")
    if out["delivery_pct"] is not None and not 0 <= out["delivery_pct"] <= 100:
        flags.append("delivery_pct_out_of_range")
    out["volume"] = int(out["volume"]) if out["volume"] is not None and out["volume"] >= 0 else None
    out["delivery_quantity"] = (int(out["delivery_quantity"])
                                if out["delivery_quantity"] is not None and out["delivery_quantity"] >= 0
                                else None)
    return out, flags


def validate_rows(rows, symbol, source):
    valid, invalid = {}, []
    for raw in rows or []:
        row, flags = normalize_bar(raw, symbol, source)
        if row is None or flags:
            invalid.append({"raw": raw, "flags": flags})
            continue
        if row["session_date"] in valid:
            invalid.append({"raw": raw, "flags": ["duplicate_session_date"]})
            continue
        valid[row["session_date"]] = row
    return list(valid.values()), invalid


def _pct_difference(left, right):
    if left is None or right is None:
        return None
    return abs(left - right) / max((abs(left) + abs(right)) / 2, 1e-9) * 100


def reconcile(primary_rows, secondary_rows, primary_name="tejhq", secondary_name="yahoo",
              price_tolerance_pct=1.0, volume_tolerance_pct=15.0):
    """Cross-check all OHLC prices and volume; quarantine price conflicts."""
    a = {r["session_date"]: r for r in primary_rows}
    b = {r["session_date"]: r for r in secondary_rows}
    consensus = []
    status_map = {primary_name: {}, secondary_name: {}}
    for session in sorted(set(a) | set(b)):
        left, right = a.get(session), b.get(session)
        if left and right:
            price_diffs = {field: _pct_difference(left.get(field), right.get(field))
                           for field in PRICE_FIELDS}
            failed_prices = [field for field, diff in price_diffs.items()
                             if diff is None or diff > price_tolerance_pct]
            volume_diff = _pct_difference(left.get("volume"), right.get("volume"))
            if failed_prices:
                flags = ["quarantined_no_consensus"] + [
                    f"{field}_difference_pct={price_diffs[field]:.4f}"
                    for field in failed_prices if price_diffs[field] is not None
                ]
                status = "conflict"
            elif volume_diff is not None and volume_diff > volume_tolerance_pct:
                status = "partial_verification"
                flags = ["ohlc_cross_verified", f"volume_difference_pct={volume_diff:.4f}",
                         "volume_not_cross_verified"]
            else:
                status = "cross_verified"
                flags = ["ohlc_cross_verified"]
                if volume_diff is not None:
                    flags.append(f"volume_difference_pct={volume_diff:.4f}")
            if status != "conflict":
                chosen = dict(left, verification_sources=[primary_name, secondary_name],
                              volume_comparison_pct=volume_diff,
                              price_comparison_pct=price_diffs)
                consensus.append((chosen, status, flags))
            status_map[primary_name][session] = (status, flags)
            status_map[secondary_name][session] = (status, flags)
        else:
            row = left or right
            name = primary_name if left else secondary_name
            flags = ["only_one_independent_source_available"]
            consensus.append((dict(row, verification_sources=[name]), "single_source", flags))
            status_map[name][session] = ("single_source", flags)
    return consensus, status_map

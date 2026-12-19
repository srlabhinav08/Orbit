"""Deterministic daily-frequency feature calculations; no LLM-generated arithmetic."""
from collections.abc import Sequence
import math
import pandas as pd


def calculate_price_features(rows: Sequence[dict]) -> dict[str, float | None]:
    if not rows:
        return {}
    frame = pd.DataFrame(rows).sort_values("session_date")
    close = pd.to_numeric(frame.get("close"), errors="coerce").dropna()
    volume = pd.to_numeric(frame.get("volume"), errors="coerce").dropna()
    result: dict[str, float | None] = {}
    if len(close) >= 21:
        result["return_1m_pct"] = float((close.iloc[-1] / close.iloc[-21] - 1) * 100)
    if len(close) >= 63:
        result["return_3m_pct"] = float((close.iloc[-1] / close.iloc[-63] - 1) * 100)
    if len(close) >= 2:
        daily_returns = close.pct_change().dropna()
        result["volatility_annualised_pct"] = float(daily_returns.std() * math.sqrt(252) * 100) if len(daily_returns) > 1 else None
        drawdown = close / close.cummax() - 1
        result["max_drawdown_pct"] = float(drawdown.min() * 100)
    if len(volume) >= 21 and volume.iloc[-21:-1].mean() != 0:
        result["volume_vs_20d_avg"] = float(volume.iloc[-1] / volume.iloc[-21:-1].mean())
    if "delivery_pct" in frame and frame["delivery_pct"].notna().any():
        result["latest_delivery_pct"] = float(frame["delivery_pct"].dropna().iloc[-1])
    if "traded_value" in frame and frame["traded_value"].notna().any():
        result["latest_traded_value"] = float(frame["traded_value"].dropna().iloc[-1])
    return result

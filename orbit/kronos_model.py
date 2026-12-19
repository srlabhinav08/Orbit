"""Optional external foundation model: Kronos (MIT-licensed, shiyu-coder/Kronos).

Kronos is a pretrained autoregressive model built specifically for financial
candlestick (OHLCV) sequences, trained on 12B+ K-lines from 45+ exchanges.
It can be used zero-shot: feed it a stock's recent daily candles, sample
several possible futures, and look at the distribution.

Honest limits (stated in every response):
- Forecasts are RANDOM SAMPLES from the model's learned distribution, then
  rescaled to the input price scale. Run-to-run variation is expected.
- Independent evaluations put zero-shot directional accuracy near chance on
  many assets. Treat any single sampled path as a scenario, not a prediction.
- NOT a buy/sell signal. ORBIT's own weighted-variable model remains the
  primary, auditable engine; Kronos is an optional second opinion whose
  disagreement with ORBIT is itself information.

This module is deliberately lazy and optional:
- `kronos` package is NOT a core dependency (heavy: torch + transformers).
- Weights download from Hugging Face on first use (needs internet once,
  ~100-500 MB depending on variant) and are cached locally.
- If anything is missing, `kronos_forecast()` returns available=False with
  plain instructions instead of failing the request.
"""
import os

MODEL_VARIANTS = {
    "mini": "NeoQuasar/Kronos-mini",    # 4.1M params — fast, CPU-friendly
    "small": "NeoQuasar/Kronos-small",  # 24.7M
    "base": "NeoQuasar/Kronos-base",    # 102M
}
DEFAULT_VARIANT = "mini"
DEFAULT_CONTEXT = 252   # sessions of history fed to the model
DEFAULT_HORIZON = 21    # sessions forecast (~1 month)
DEFAULT_SAMPLES = 8     # Monte Carlo paths; output is the median of samples


def _load_predictor(variant):
    """Import and build the Kronos predictor. Raises ImportError if absent."""
    from kronos import Kronos, KronosTokenizer, KronosPredictor  # noqa: F401  (optional dep)

    model_id = MODEL_VARIANTS.get(variant, MODEL_VARIANTS[DEFAULT_VARIANT])
    tokenizer = KronosTokenizer.from_pretrained(model_id)
    model = Kronos.from_pretrained(model_id)
    return KronosPredictor(model, tokenizer, device="cpu", max_context=2048)


def install_instructions():
    return (
        "pip install kronos-model  # plus torch (CPU build is enough for mini/small)\n"
        "Then set ORBIT_KRONOS=on if you want it auto-loaded. "
        "First forecast downloads weights from Hugging Face (~100 MB for mini) — needs internet once."
    )


def kronos_forecast(symbol, variant=None, horizon=None, context=None, samples=None):
    symbol = symbol.strip().upper()
    variant = (variant or os.getenv("ORBIT_KRONOS_MODEL") or DEFAULT_VARIANT).lower()
    if variant not in MODEL_VARIANTS:
        variant = DEFAULT_VARIANT
    horizon = int(horizon or DEFAULT_HORIZON)
    horizon = max(1, min(horizon, 126))
    context = int(context or DEFAULT_CONTEXT)
    context = max(10, min(context, 512))
    samples = int(samples or DEFAULT_SAMPLES)
    samples = max(1, min(samples, 32))

    from .features import _series
    rows = _series(symbol)
    if len(rows) < 10:
        return {"symbol": symbol, "available": False,
                "message": f"Not enough saved history for {symbol} (found {len(rows)} sessions, need at least 10). Fetch or import data first.",
                "install": install_instructions()}

    enabled = os.getenv("ORBIT_KRONOS", "").strip().lower() in ("1", "on", "true", "yes")
    if not enabled:
        return {"symbol": symbol, "available": False, "installed_but_disabled": True,
                "message": "Kronos is installed-or-available but switched off. Set ORBIT_KRONOS=on to enable it.",
                "install": install_instructions()}

    try:
        predictor = _load_predictor(variant)
    except ImportError:
        return {"symbol": symbol, "available": False,
                "message": "The Kronos package is not installed in this environment, so the external model cannot run. ORBIT's built-in weighted model still works.",
                "install": install_instructions()}
    except Exception as exc:  # network while downloading weights, bad hub id, OOM…
        return {"symbol": symbol, "available": False,
                "message": f"Kronos could not load ({type(exc).__name__}). Check internet access for the one-time weight download, then retry.",
                "install": install_instructions()}

    import numpy as np
    import pandas as pd

    frame_rows = rows[-context:]
    frame = pd.DataFrame({
        "open": [float(r.get("open") or r.get("close")) for r in frame_rows],
        "high": [float(r.get("high") or r.get("close")) for r in frame_rows],
        "low": [float(r.get("low") or r.get("close")) for r in frame_rows],
        "close": [float(r.get("close")) for r in frame_rows],
        "volume": [float(r.get("volume") or 0) for r in frame_rows],
        "amount": [float(r.get("volume") or 0) * float(r.get("close") or 0) for r in frame_rows],
    })
    timestamps = pd.to_datetime([str(r.get("session_date")) for r in frame_rows])

    paths = []
    for _ in range(samples):
        try:
            pred = predictor.predict(
                df=frame, x_timestamp=timestamps,
                y_timestamp=pd.date_range(timestamps[-1] + pd.Timedelta(days=1), periods=horizon, freq="B"),
                pred_len=horizon, T=1.0, top_k=0, sample_count=1,
            )
            paths.append(np.asarray(pred["close"], dtype=float))
        except Exception:
            continue
    if not paths:
        return {"symbol": symbol, "available": False,
                "message": "Kronos loaded but every sampled path failed. Try the mini variant or a shorter horizon.",
                "install": install_instructions()}

    arr = np.vstack(paths)
    last_close = float(frame_rows[-1].get("close"))
    median_path = np.median(arr, axis=0)
    p10 = np.percentile(arr, 10, axis=0)
    p90 = np.percentile(arr, 90, axis=0)
    med_end = float(median_path[-1])
    return {
        "symbol": symbol, "available": True,
        "model": f"Kronos-{variant} (MIT licence, shiyu-coder/Kronos)",
        "hf_id": MODEL_VARIANTS[variant],
        "context_sessions_used": len(frame_rows),
        "horizon_sessions": horizon,
        "samples": len(paths),
        "last_close": last_close,
        "median_end_close": round(med_end, 2),
        "median_change_pct": round((med_end / last_close - 1) * 100, 2) if last_close else None,
        "p10_end_close": round(float(p10[-1]), 2),
        "p90_end_close": round(float(p90[-1]), 2),
        "paths_ending_higher_pct": round(float((arr[:, -1] > last_close).mean() * 100), 1),
        "median_path": [round(float(x), 2) for x in median_path],
        "p10_path": [round(float(x), 2) for x in p10],
        "p90_path": [round(float(x), 2) for x in p90],
        "plain_english": (
            f"Kronos sampled {len(paths)} possible futures for {symbol} over the next {horizon} sessions. "
            f"In {round(float((arr[:, -1] > last_close).mean() * 100), 1)}% of those paths the price ended higher than today's close. "
            f"The middle path ends at ₹{med_end:,.2f} ({round((med_end/last_close-1)*100,2) if last_close else '?'}%), "
            f"but the plausible range is wide (₹{float(p10[-1]):,.2f} to ₹{float(p90[-1]):,.2f}) — that width IS the model's honesty: "
            "it does not know. These are random samples from patterns learned on other markets, rescaled to this stock. "
            "Independent tests find its directional calls near chance on many assets. Compare with ORBIT's own weighted score; "
            "where they agree, note it; where they disagree, investigate why. Never trade on this alone."),
        "limits": [
            "Random sampled scenarios, not a point prediction — re-running gives different numbers.",
            "Zero-shot: not trained on this stock; directional accuracy near chance in independent tests.",
            "Trained mostly on global K-lines; Indian small/mid-caps may be under-represented.",
            "End-of-day data only; no news, fundamentals, or events are inputs.",
        ],
    }


def model_catalog():
    """What external models exist, their licences, and whether ORBIT can run them."""
    return {
        "recommended_optional": [{
            "name": "Kronos (mini/small/base)",
            "what": "Foundation model pretrained specifically on financial candlesticks (12B+ K-lines, 45+ exchanges). Zero-shot OHLCV forecasting.",
            "license": "MIT (NeoQuasar/Kronos-mini, -small, -base on Hugging Face)",
            "params": {"mini": "4.1M", "small": "24.7M", "base": "102M"},
            "runs_here": "CPU-feasible (mini/small). Needs the optional `kronos` package + torch and a one-time weight download. Enable with ORBIT_KRONOS=on.",
            "evidence_warning": "Vendor benchmarks claim large RankIC gains; independent zero-shot direction tests are near chance. Treat outputs as scenarios.",
            "source": "https://github.com/shiyu-coder/Kronos",
        }],
        "general_time_series": [
            {"name": "Chronos (Amazon)", "license": "Apache-2.0 (weights on HF: amazon/chronos-t5-small/base)",
             "note": "General time-series, not finance-specific. CPU-runnable small variants. Good cross-check, weaker prior for candles.", "source": "https://huggingface.co/amazon"},
            {"name": "TimesFM (Google)", "license": "Code Apache-2.0; newer weights (timesfm-3.0) under a non-commercial licence — check before any commercial use",
             "note": "200M-param general forecaster. Heavier; univariate only (no OHLCV structure).", "source": "https://huggingface.co/google/timesfm-1.0-200m"},
        ],
        "text_models": [
            {"name": "FinGPT / FinLlama sentiment", "license": "Mixed; Llama-2 base weights are licence-gated (Meta community licence). Do not bundle redistributable weights without checking.",
             "note": "Finance-tuned sentiment for news text. ORBIT's built-in lexicon is transparent and dependency-free; swap in FinGPT only if you accept the Llama-2 licence and GPU/CPU cost.",
             "source": "https://github.com/AI4Finance-Foundation/FinGPT"},
            {"name": "BloombergGPT", "license": "Closed — not available at any price to download.",
             "note": "50B finance LLM; only training logs were released. Cannot be imported."},
        ],
        "orbit_builtin": {
            "name": "ORBIT weighted-variable model (built in, always on)",
            "what": "Creates its own variables from prices/statements/ownership/newsletters, measures each one's out-of-sample predictive weight, blends them into one auditable score.",
            "why_keep_it": "Every number is explainable and testable on YOUR data — the thing pretrained models cannot give you for a specific Indian stock.",
        },
    }

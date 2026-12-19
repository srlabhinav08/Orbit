# ORBIT

Open-source financial intelligence and stock research platform.

## Data service foundation

This repository now contains the initial ORBIT Data Intelligence Service. It is designed for daily-frequency, short-term research (not intraday trading) and preserves a tenant-aware request contract.

### Six dataset families

1. Instrument/company directory
2. Daily market data (OHLCV, traded value, delivery)
3. Quarterly/annual financial statements
4. Shareholding and pledge data
5. Corporate events, announcements and filings
6. Deterministic derived research metrics

### Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e .
uvicorn orbit_data.api:app --reload
```

Open http://127.0.0.1:8000. API health: /health. Dataset request: POST /v1/acquire.

### Important data-access boundary

A software-library licence is not a market-data licence. NSE's published website terms restrict automated collection, and its market-data policy requires the relevant agreements for applicable market-data use, including storage and onward display. Therefore this service deliberately has no unauthorised NSE website scraper enabled. Add a connector only after documenting source authorisation, permitted retention, derived use and tenant display/redistribution rights in its SourcePolicy.

Public macroeconomic datasets and licensed vendor feeds can be added as separate connectors. The retrieval orchestrator is bounded: an LLM planner may eventually choose among eligible connectors, but cannot change their permissions or execute arbitrary URLs/code.

### Current implementation status

- Implemented: canonical Pydantic data classes, dataset taxonomy, permission-gated connector registry, daily-frequency retrieval orchestration contract, deterministic price-feature calculations, FastAPI endpoints and a six-panel dashboard.
- Not yet implemented: live connectors, persistent database/object store, authentication/tenant identity enforcement, LLM provider integration, full filing/XBRL parsers, integration into a pre-existing ORBIT frontend (the repository previously contained only README/LICENSE/.gitignore).
- No market values are mocked or represented as live data. Unconfigured sources return an explicit status.

Before production, add authentication and obtain tenant identity from verified credentials; the demo tenant field is not an authentication mechanism.

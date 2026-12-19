# ORBIT

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/srlabhinav08/Orbit)

Open-source financial intelligence and stock research platform.

## ORBIT Data Intelligence Service

The repository contains a FastAPI service and browser dashboard for daily-frequency research (days to months, not intraday). It supports the six stock-data families plus a separate macroeconomic context feed:

1. Company/instrument directory
2. Daily market data: OHLCV, traded value, delivery quantity and percentage
3. Quarterly and annual financials
4. Shareholding and pledge data
5. Corporate events, announcements and filings
6. Deterministic derived metrics
7. India macroeconomic context (World Bank WDI)

### Run locally

Create a Python virtual environment, then run:

    pip install -e ".[dev]"
    uvicorn orbit_data.api:app --reload
    pytest -q

Open http://127.0.0.1:8000. Health endpoint: /health. API docs: /docs.

### Data access and tenant separation

- Configure ORBIT_TENANT_KEYS as a JSON object mapping unique API keys to tenant IDs. Store it as a server secret, never in Git.
- POST /v1/acquire requests datasets for the authenticated tenant.
- POST /v1/import accepts validated JSON records from user-provided or licensed files.
- GET /v1/data returns only the authenticated tenant's stored records.
- GET /v1/research/{symbol} runs the research agent on that tenant's saved records.
- Use DATABASE_URL for PostgreSQL persistence. SQLite is the local-development fallback.
- For a single-user private deployment only, set ORBIT_PRIVATE_PERSONAL_MODE=true to enable the TejHQ daily EOD connector. Its keyless endpoint supplies daily OHLCV; set TEJHQ_API_KEY to a free TejHQ key to also request delivery quantity and percentage. Do not enable this connector on a multi-user instance or expose its raw data to anyone else. TejHQ's own terms describe personal-use permissions, and its terms explicitly state it has no NSE/BSE exchange licence; exchange terms apply independently.\n- Configure ORBIT_FEED_URL, ORBIT_FEED_TOKEN and set ORBIT_FEED_AUTHORISED=true only for a provider contract that explicitly permits storage, derived use and display to the relevant tenant.
- The optional retrieval planner and LLM research narration reuse ORBIT_LLM_API_KEY, ORBIT_LLM_BASE_URL and ORBIT_LLM_MODEL. No LLM key is required for acquisition, calculations or deterministic research. The model receives calculated findings only, not raw filing contents.
- The World Bank connector calls the public Indicators API v2 without a user API key. It retrieves annual country-level India indicators, adds attribution, and stores them under macro_context. These observations are context only and may be lagged.
- The MoSPI CPI connector uses the official /api/cpi/getCPIIndex endpoint but remains disabled unless a short-lived MOSPI_ACCESS_TOKEN and explicit storage/derived-use/tenant-display flags are configured.

### Research agent

The agent audits imported data, calculates daily-price trends and volatility, compares like-for-like financial periods, computes margins and cash conversion where inputs permit, measures changes in ownership percentage points, summarises event-record coverage, adds India macro context, and attempts same-sector peer comparison only when the tenant has enough classified peers and price histories.

All calculations are deterministic and evidence-linked. Missing values are not treated as zero. Peer statistics are withheld when fewer than five comparable peer histories exist. ORBIT does not infer sector factor weights from a tiny sample; any future learned weighting model must use a sufficiently broad, validated historical universe and out-of-sample testing. The optional LLM can narrate supplied facts but cannot create metrics, forecasts or investment signals.

### Data rights and limitations

A package's open-source licence is not a market-data licence. NSE website terms prohibit systematic or automated collection. NSE's market-data policy requires relevant agreements for intended use and restricts redistribution unless agreed. This service does not scrape NSE/BSE websites.

The public GitHub libraries previously reviewed are useful code and parser references, but are not automatically authorised data feeds. We do not activate nselib/FinanceIndia scraping paths as a live feed. The TejHQ connector is disabled by default and is deliberately restricted to a single-user private deployment. It supplies daily NSE OHLCV, and with a free key, delivery data. It does not supply quarterly financials, ownership or filings. TejHQ states it has no exchange data licence; its personal-use terms do not replace exchange terms. Multi-user use requires a separately rights-cleared provider and must not reuse this personal connector.

World Bank Open Data is generally provided under CC BY 4.0 unless a dataset or indicator-specific notice says otherwise. Attribute the World Bank and retain source provenance. Review any indicator-specific notice before redistribution.

### Hosting

A Render Blueprint is included in render.yaml. Use the Deploy to Render button in the repository README or create a Blueprint from the repository. Render requires you to connect your GitHub account, review the Blueprint, and approve deployment. Set secrets during deployment. For persistent hosted data, provide a PostgreSQL DATABASE_URL; the free web-service filesystem should not be treated as durable storage.

### Status and limitations

Implemented in this repository: tenant-key authentication, dataset contracts, source-policy registry, bounded retrieval agent, generic contracted JSON feed, disabled-unless-authorised MoSPI connector, no-key World Bank macro connector, validated data import API, tenant-scoped SQLite/PostgreSQL storage, deterministic daily price features, evidence-first research agent, dashboard, deployment blueprint and CI tests.

Not supplied automatically: a market-data licence, provider API credentials, a database service, or an LLM API key. The World Bank connector can populate macro context without additional user credentials. Indian stock market/fundamental/ownership/event datasets remain unpopulated until an authorised provider is configured or the tenant imports authorised data. The optional LLM narration is inactive unless the existing server-side ORBIT_LLM_API_KEY is configured.

The current hosted blueprint uses the free web tier; durable multi-user storage requires a separately provisioned PostgreSQL database. A free hosting tier may sleep when idle and is not a production availability guarantee.

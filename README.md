# ORBIT

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/srlabhinav08/Orbit)

Open-source financial intelligence and stock research platform.

## ORBIT Data Intelligence Service

The repository contains a FastAPI service and browser dashboard for daily-frequency research (days to months, not intraday). It supports six dataset families:

1. Company/instrument directory
2. Daily market data: OHLCV, traded value, delivery quantity and percentage
3. Quarterly and annual financials
4. Shareholding and pledge data
5. Corporate events, announcements and filings
6. Deterministic derived metrics

### Run locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn orbit_data.api:app --reload
pytest -q
```

Open http://127.0.0.1:8000. Health endpoint: /health. API docs: /docs.

### Data access and tenant separation

- Configure `ORBIT_TENANT_KEYS` as a JSON object mapping unique API keys to tenant IDs, for example `{"key-for-tenant-a":"tenant-a","key-for-tenant-b":"tenant-b"}`. Store it as a server secret, never in Git.
- `POST /v1/acquire` requests datasets for the authenticated tenant.
- `POST /v1/import` accepts validated JSON records from user-provided or licensed files.
- `GET /v1/data` returns only the authenticated tenant's stored records.
- Use `DATABASE_URL` for PostgreSQL persistence. SQLite is the local-development fallback.
- Configure `ORBIT_FEED_URL`, `ORBIT_FEED_TOKEN` and set `ORBIT_FEED_AUTHORISED=true` only for a provider contract that explicitly permits storage, derived use and display to the relevant tenant.
- The optional LLM planner uses an OpenAI-compatible Chat Completions endpoint when `ORBIT_LLM_API_KEY` is configured. It can select only connectors already approved by the source-policy registry. Without a key, a deterministic planner is used.
- The MoSPI CPI connector uses the current official `/api/cpi/getCPIIndex` endpoint and requires `MOSPI_ENABLED=true`, a valid short-lived `MOSPI_ACCESS_TOKEN`, and `MOSPI_CPI_YEAR`. Optional query settings are `MOSPI_CPI_BASE_YEAR` (default `2012`), `MOSPI_CPI_SERIES` (default `Current`) and `MOSPI_CPI_STATE_CODE` (default `99`, All India). The CPI API token is time-limited; refresh it through MoSPI's documented login flow when it expires.

### Data rights

A package's open-source licence is not a market-data licence. NSE website terms restrict automated collection; the exchange data policy governs applicable storage, derived use and onward display. This service does not scrape NSE/BSE websites. Use a licensed feed or import files you are authorised to use. Do not enable a connector until the source's rights for each tenant and intended use have been verified.

The public GitHub libraries previously reviewed are useful as code references and parser candidates, but they are not automatically authorised data feeds. In particular, scraping restrictions and parser limitations mean they must not be blindly activated as production connectors.

### Hosting

A Render Blueprint is included in `render.yaml`. Use the Deploy to Render button in the repository README or create a Blueprint from the repository. Render requires you to connect your GitHub account, review the Blueprint, and approve deployment. Set secrets during deployment. For persistent hosted data, provide a PostgreSQL `DATABASE_URL`; the free web-service filesystem should not be treated as durable storage.

### Status and limitations

Implemented in this repository: tenant-key authentication, six dataset contracts, source-policy registry, bounded retrieval agent with optional LLM planning, generic contracted JSON feed, MoSPI CPI connector, validated data import API, tenant-scoped SQLite/PostgreSQL storage, deterministic daily price features, dashboard, deployment blueprint and CI tests.

Not supplied automatically: a market-data licence, provider API credentials, a database service, or an LLM API key. No live NSE/BSE market data is fabricated or scraped. Market/financial/ownership/event datasets remain unpopulated until an authorised provider is configured or the tenant imports authorised data. The LLM planner is inactive until its server-side key is configured.

The current hosted blueprint uses the free web tier; durable multi-user storage requires a separately provisioned PostgreSQL database. A free hosting tier may sleep when idle and is not a production availability guarantee.

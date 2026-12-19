# ORBIT — Private Research

ORBIT is rebuilt as a single-user, private, cloud-hostable research workspace. It is not a broker terminal, does not place orders, and does not require a paid market-data subscription.

## What it imports

| Source | Free access used | Data families | Important limitation |
|---|---|---|---|
| TejHQ API + Python SDK | Keyless; optional free key | Daily NSE/BSE OHLCV, corporate actions; delivery with free key | Personal-use terms; no exchange licence, and exchange terms apply independently |
| Yahoo Finance through yfinance | No API key | Daily prices, quarterly financial statement aggregates, dividends/splits, company metadata | Unofficial community wrapper; Yahoo API intended for personal use; rate limits and missing fields occur |
| GitHub Indian-market archive | Public raw Parquet files | Historical NSE/BSE daily prices | Personal/non-commercial licence; update scripts use yfinance, so it is a Yahoo-derived fallback, not an independent verifier |
| World Bank WDI | Public API, no key | India macroeconomic context | Annual country-level series; not stock-specific |
| Government Open Data CSV import | Download/API where dataset permits | Financial, ownership, event and macro files, depending on dataset | Check each dataset's licence metadata; GODL-India only applies where the dataset is actually marked with it |

No Groww or Zerodha market-data subscription is required. Their free broker API tiers do not provide the historical market-data service ORBIT needs, so they are not in the acquisition path.

## How the no-cost retrieval agent works

1. Requests daily rows from TejHQ and Yahoo independently.
2. Normalises both sources into a common OHLCV schema.
3. Rejects invalid dates, non-positive closes, missing OHLC values, impossible high/low ranges, negative volume and non-integer share volume.
4. Compares same-session closing prices. A difference within 1% is labelled cross_verified; a larger difference is labelled conflict and that date is excluded from the consensus series.
5. If only one independent source succeeds, rows are labelled single_source. They remain usable for exploratory analysis, but the dashboard marks them as not cross-verified.
6. Only ORBIT_CONSENSUS rows feed analysis. Source-specific records, conflicts and invalid rows remain visible for audit.
7. The GitHub archive is attempted only when both primary retrievals fail. Because that archive is updated using yfinance, it is never counted as an independent vote.

This is an automated retrieval and verification agent, not a paid hosted LLM. Its source selection, fallback, retry behaviour and data checks run locally in the service. It does not fabricate data to fill gaps.

## Analysis currently displayed

- 1-, 3-, 6- and 12-month price returns
- 20- and 60-session annualised volatility
- 1-year maximum drawdown
- Current volume versus the preceding 20-session average
- Latest delivery percentage when the free TejHQ key endpoint supplies it
- Quarterly revenue, operating margin, net margin and year-over-year revenue change where Yahoo provides the values
- Data freshness, provider disagreement, invalid observations and source coverage

Yahoo financial statement figures are vendor aggregates, not a replacement for reading the company's filed financial statements. Cross-check important figures against official company filings. Ownership/shareholding does not have a verified free automatic connector in this release; import a licensed CSV instead.

## CSV data entry

The dashboard accepts CSV files for these dataset families:
- market_daily: symbol, session_date, open, high, low, close, volume
- financials: symbol, period_end, period_type, revenue, operating_profit, net_profit, total_debt, operating_cash_flow
- ownership: symbol, quarter_end, promoter_pct, fpi_pct, dii_pct, public_pct, pledged_promoter_pct
- events: symbol, event_date, event_type, title
- macro_context: columns defined by the particular source

The uploader records the source name and licence URL supplied with the file. It does not certify the licence on your behalf. For Government of India OGD downloads, check the individual dataset's licence metadata; GODL-India allows reuse of shareable datasets with attribution, but third-party material can have separate rights.

## Data-rights boundaries

- TejHQ states that its terms allow personal research, personal storage, private dashboards and derived calculations without charge. It also explicitly states that it has no NSE/BSE data licence and cannot grant exchange rights; exchange terms apply independently. Data is supplied without an accuracy warranty.
- The yfinance project says it is not affiliated with Yahoo and that the Yahoo Finance API is intended for personal use. Its code licence is not a licence for Yahoo's underlying data.
- The GitHub fallback archive uses a non-commercial/personal research licence. Its stock archive is updated through yfinance and is not an independent data source.
- India OGD datasets marked GODL-India may be reused under that licence with attribution; do not assume every file linked from the portal is GODL.
- ORBIT does not scrape NSE/BSE websites or reverse-engineer undocumented endpoints. Open-source scraper code does not create data rights.

This configuration is for one person's private, non-commercial research only. It must not be exposed as a public feed, used to redistribute raw market data, or repurposed into a multi-user service without checking the relevant source and exchange rights. Source terms can change; ORBIT records a source reference for each import.

## Run locally

    python -m venv .venv
    # Windows: .venv\Scripts\activate
    # macOS/Linux: source .venv/bin/activate
    pip install -e ".[dev]"
    uvicorn orbit.api:app --reload

Open http://127.0.0.1:8000. The default username is owner; set ORBIT_PASSWORD before opening the app. Set ORBIT_USERNAME to change the username. Use a long, unique password.

Optional free TejHQ key: set TEJHQ_API_KEY to unlock delivery quantity and delivery percentage endpoints. A key is not required for daily OHLCV or corporate actions.

## Database and deployment

SQLite is stored at data/orbit.sqlite3 by default for local development. For durable private cloud storage, set DATABASE_URL to a PostgreSQL connection string (for example a free Neon Postgres project). ORBIT uses PostgreSQL automatically when DATABASE_URL is present; otherwise it uses SQLite. The current Neon Free tier includes 1 GB of storage, 100 compute-hours per project per month and 5 GB of monthly egress; compute scales to zero after five minutes idle. Quotas can suspend database access until the next billing cycle if exceeded. Check current terms before relying on the free tier. Keep the connection string secret and never commit it to this public Git repository.

The included Render Blueprint keeps the existing service name and changes its start command to orbit.api:app. Set ORBIT_USERNAME and ORBIT_PASSWORD in Render; TEJHQ_API_KEY is optional. For persistent cloud storage, add DATABASE_URL as a secret containing your private Postgres connection string. Without DATABASE_URL, Render uses a SQLite file on its ephemeral free filesystem and saved data may be lost when the service is replaced or reset.

Important hosting limitation: Render's free web-service filesystem is ephemeral. This SQLite database can be lost when the service is replaced or its filesystem is reset. A durable cloud database or persistent disk must be separately configured; ORBIT does not pretend that a free ephemeral filesystem is durable storage. Until durable storage is attached, export/back up your private database before redeployments.

## Tests

    pytest -q

The tests cover price-field validation, independent-source agreement, disagreement quarantine and single-source labelling. CI compiles the package and imports the FastAPI application.

# ORBIT — Private Research Workspace

ORBIT is a single-user, private stock-research workspace for daily and multi-week/month analysis. It does not place orders, connect to a brokerage account, or require a paid market-data subscription.

## Free data sources

| Source | How ORBIT uses it | Access / limitations |
|---|---|---|
| TejHQ EOD API + Python SDK | Daily NSE/BSE OHLCV, corporate actions; adjusted close and delivery data when a free key is configured | Keyless price/action endpoints; free key adds adjusted prices and delivery. TejHQ explicitly says it has no NSE/BSE exchange data licence. Exchange terms apply independently. Personal-use terms only. |
| Yahoo Finance through yfinance | Daily price history, vendor-aggregated quarterly statements, company profile and corporate actions | No API key. Unofficial community wrapper; the Yahoo Finance API is intended for personal use. Availability, coverage and rate limits can change. |
| GitHub Indian-market archive | NSE/BSE instrument masters, corporate-action history, FII/DII cash flows, participant derivative positioning, monthly FPI flows, forex, 10Y yield, RBI policy rates, CPI, index catalogue and daily index Parquet files | Public repository with a non-commercial/personal research licence. Its stock and index history is Yahoo-derived; ORBIT never counts it as independent confirmation of Yahoo. |
| World Bank WDI API | Annual India macroeconomic context | Public API without an API key. Country-level context, not company data. |
| CSV import | Financials, quarterly shareholding, corporate filings/events, macro and additional licensed data | Import only files whose individual terms permit your personal research use. ORBIT stores the source and licence reference you provide. |

No paid Groww or Zerodha market-data plan is required. Broker account integration is deliberately not part of the research acquisition path.

### Important data-rights boundaries

- TejHQ's own terms permit personal research, local storage and private dashboards, but TejHQ expressly says it does not hold NSE/BSE data licences. Those terms do not override exchange rights.
- yfinance is an unofficial client and does not grant rights to Yahoo's underlying data.
- The community GitHub archive carries its own personal/non-commercial research licence. Its files are not an official exchange feed.
- Government Open Data reuse depends on the individual dataset's licence metadata. Do not assume every file linked from a portal is under GODL-India.
- ORBIT does not scrape NSE/BSE websites or reverse-engineer undocumented endpoints.

This build is for one person's private, non-commercial research only. It must not be republished as a market-data feed, used to redistribute raw data, or converted into a multi-user service without checking the source and exchange permissions.

## Retrieval and verification agent

When you request a symbol, ORBIT:
1. Requests daily bars from TejHQ and Yahoo independently.
2. Normalises both responses into the same OHLCV fields.
3. Rejects non-finite or non-positive OHLC values, impossible high/low ranges, missing/negative/non-integer volume, invalid delivery amounts and duplicate dates.
4. Compares all four OHLC fields. If they agree within the configured 1% tolerance, the record is marked cross_verified.
5. If OHLC agrees but volume differs by more than 15%, the record is marked partial_verification.
6. If OHLC conflicts, the date is quarantined and excluded from the consensus history.
7. If only one primary provider supplies valid rows, the record is labelled single_source, not cross-verified.
8. The GitHub archive price mirror is a recovery fallback only; since it mirrors Yahoo/yfinance, it is never used as a second independent verification vote.

Raw provider rows, invalid rows, conflicts and the consensus history are stored separately with source identity and licence references. A refreshed date window clears stale consensus before new results are saved.

The acquisition agent is deterministic and runs inside ORBIT; no paid hosted LLM is required for retrieval or data checks. It never fabricates missing records.

## Analysis dashboard

The research view currently includes:
- 1-, 3-, 6- and 12-month returns where history is sufficient
- 20-, 50- and 200-session moving averages and price-vs-average
- RSI-14, 20-/60-session annualised volatility
- 1-year maximum drawdown and 52-week high/low (only after 252 observations)
- Volume relative to the previous 20 sessions
- Latest and average delivery percentage when free TejHQ key data is available
- NIFTY 50-relative 3-month return when the benchmark and company dates overlap sufficiently
- Yahoo-supplied financial aggregates: operating/net margin, revenue change, debt/revenue and operating cash-flow conversion where inputs exist
- Imported promoter/FPI/DII/public shareholding and pledge changes when at least two quarterly snapshots exist
- Corporate actions, daily institutional flows, participant derivatives positioning, FPI monthly flows and macro context
- Source freshness, provider coverage and verification warnings

Yahoo's financial statement values are vendor aggregates and can omit or reinterpret fields. They are not a substitute for issuer-filed financial statements. Check important numbers against company filings. Ownership/pledge data needs a properly licensed/imported dataset in this build; it is not silently invented.

## Public archive datasets

Use the Sync free public datasets button in the dashboard. It fetches and stores the archive's CSV reference/context files and seven small daily index Parquet histories (NIFTY 50, SENSEX, NIFTY BANK, NIFTY IT, NIFTY PHARMA, NIFTY 500 and INDIA VIX). A 12-hour cache avoids repeated downloads. Each archive record is explicitly labelled community-assembled, personal-use and not independently cross-verified.

## CSV import format

The CSV importer accepts:
- market_daily: symbol, session_date, open, high, low, close, volume
- financials: symbol, period_end, period_type, revenue, operating_profit, net_profit, total_debt, operating_cash_flow
- ownership: symbol, quarter_end, promoter_pct, fpi_pct, dii_pct, public_pct, pledged_promoter_pct
- events: symbol, event_date, event_type, title
- macro_context: include year, indicator_code or indicator, and value with the source's units.

The importer accepts common alternate headers such as Ticker, Date, Promoter Holding, FII Holding, DII Holding, Revenue, Net Income and Ex Date. Imported price rows stay in their own source set; they do not become consensus automatically. Other imported families remain imported_unverified until reviewed.

## Run locally

Python 3.11 or newer is required.

    python -m venv .venv
    # Windows PowerShell:
    .venv\Scripts\Activate.ps1
    # macOS/Linux:
    source .venv/bin/activate
    pip install -e ".[dev]"
    # PowerShell:
    $env:ORBIT_PASSWORD="use-a-long-private-password"
    # macOS/Linux:
    export ORBIT_PASSWORD="use-a-long-private-password"
    uvicorn orbit.api:app --reload

Open http://127.0.0.1:8000. The username defaults to owner; set ORBIT_USERNAME to change it.

Optional free TejHQ key:
- Set TEJHQ_API_KEY to unlock adjusted close, delivery quantity and delivery percentage. A key is not required for daily OHLCV or corporate actions.

## Private cloud deployment

The Render Blueprint deploys orbit.api:app as a single-user service. Configure these secrets in Render:
- ORBIT_PASSWORD — required to access the dashboard.
- DATABASE_URL — optional private PostgreSQL connection string.
- TEJHQ_API_KEY — optional free TejHQ key.

### Persistent storage warning

Render's free web-service filesystem is ephemeral. A SQLite database stored there can be lost when the instance sleeps, restarts or redeploys. For persistent cloud data, attach a private PostgreSQL database using DATABASE_URL.

A free Neon PostgreSQL plan is one possible $0 option. The plan currently documents 1 GB storage, 100 compute-hours per project/month and 5 GB monthly egress, with scale-to-zero after inactivity. Quotas and plan terms can change; exceeding limits can interrupt availability. Do not rely on Render's temporary filesystem as long-term storage. Keep a private backup.

Do not put ORBIT_PASSWORD, DATABASE_URL or TEJHQ_API_KEY in GitHub source files or public issues. This repository is public.

## API routes

- GET /health — health check (public)
- GET / — private research dashboard
- GET /api/status — private dataset counts, sync status and acquisition history
- GET /api/source-catalog — private data-source catalogue and terms references
- POST /api/acquire — retrieve a list of stock symbols
- POST /api/sync-public — refresh public archive CSV and index files
- GET /api/data — browse saved dataset records
- GET /api/analysis/{symbol} — deterministic descriptive analysis
- POST /api/import-csv — import a provenance-labelled CSV

## Agentic pattern discovery & newsletters

- **Import any export:** CSV parsing now accepts NSE/Excel/Yahoo-style dates (DD-MM-YYYY, DD/MM/YYYY, timestamps), thousands separators (`1,025.25`), currency signs, and single-stock files with no symbol column (pass the ticker in the default-symbol field). Imported prices are analysed from their own labelled source; they are never silently merged into verified consensus.
- **Newsletters:** paste newsletter/email text (or import a newsletters CSV with title/body/date/symbol columns). ORBIT mines deterministic lexicon sentiment, topic (earnings, orders, regulation, …) and salient terms — auditable features, not hidden LLM opinions.
- **Pattern agent:** `GET /api/agent/discover/{symbol}` invents its own variables from prices, volumes, statements, ownership and newsletter features, then tests each against forward 5/21/63-session returns. A variable is promoted only if its rank correlation keeps the same sign in both halves of history and the top-vs-bottom quintile spread is positive out-of-sample (second half). Rejected signals are returned transparently. Historical association only — not a forecast or recommendation.

## Tests

    pytest -q

GitHub Actions installs dependencies, compiles the package, imports the FastAPI application and runs the test suite.

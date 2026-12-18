# ORBIT

**Open-source financial research and company-intelligence platform.**

ORBIT aims to make listed-company information understandable through reliable financial statements, reproducible calculations, clear visualisations, peer context, and evidence-linked research.

## Development status

The repository is being organised for the v0.6 fundamental-analysis foundation. The initial design documents are available under docs/:

- docs/V0.6_FUNDAMENTAL_FOUNDATION.md
- docs/DATA_MODEL.md
- docs/METRIC_CATALOGUE.md

The current local prototype is ORBIT v0.5. Its test suite has been run against the combined v0.4 base package and v0.5 update: **17 tests passed**. This is a local verification result, not yet a CI result for this repository.

## Product principles

1. Raw reported facts, normalised metrics, calculated values, and AI explanations stay separate.
2. Every value should be traceable to its source and reporting period.
3. Consolidated and standalone financial statements remain distinct; consolidated is the default view, with standalone and side-by-side comparison available.
4. Missing information is never silently represented as zero.
5. Every metric should explain what it measures, its formula and inputs, when peer comparison is meaningful, and its historical movement.
6. Source licences govern retrieval, storage, transformation, display, and redistribution independently of the software licence.
7. Predictions require leakage-safe historical testing and calibration; no invented probabilities.

## Repository safety

Never commit:
- .env, access tokens, API keys, OAuth secrets, passwords, or private keys.
- .venv/, local databases, personal research history, or private reports.
- Restricted market-data files or other third-party data without redistribution rights.

Use .env.example for variable names only, with blank placeholder values.

## Planned technical direction

- Python / FastAPI backend.
- PostgreSQL for structured shared data and application metadata.
- Parquet for eligible bulk data distribution.
- Deterministic, unit-tested metric calculations.
- Separate source connectors with a documented rights register.

## Contribution workflow

All feature work should happen on a branch and be reviewed before merging to main. See CONTRIBUTING.md.

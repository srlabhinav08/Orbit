# ORBIT v0.6 implementation status

Last updated: 2026-12-18

## GitHub development branch

Branch: v0.6-fundamental-foundation

Added to this branch:
- v0.6 product and delivery plan.
- Canonical financial data model.
- Initial financial metric catalogue and rights policy.
- Contributor guidance and approval-before-merge workflow.
- Decimal-based metric core with source observation IDs and formula versions.
- Additional deterministic calculations: free cash flow, debt/equity, cash conversion, interest coverage, and return on average balances.
- Provider-history adapter for operating margin, net profit margin, and comparable year-over-year revenue growth.
- Plain-language metric catalogue.
- Tests for the provider metric adapter.
- GitHub Actions test workflow.

No changes have been merged into main.

## Local v0.6 application package

A full in-place update archive has been prepared locally as orbit-v0.6-update.zip. It contains the complete v0.5 application source plus v0.6 changes and preserves the user's existing .env, .venv, and data directories by omitting them from the patch.

Local application improvements:
- Consolidated, standalone, and compare-both selector.
- Compare-both calls the provider separately for each accounting basis and combines only the rendered outputs; calculations are performed within each basis separately.
- Offline bundled filing supports consolidated only; unsupported standalone or compare-both requests return an explicit availability error rather than fabricating data.
- Provider-derived operating margin, net profit margin, and comparable-year revenue growth now use the Decimal-based calculation layer.
- Metric cards show plain-language explanation, formula, and input values.
- Added GET /api/metrics/catalogue.
- Added a local-file filing parser; removed the automated direct NSE archive fetch helper from the local v0.6 package.

## Verification

The full local v0.6 suite passed: **40 tests, 0 failures**, on Python 3.13.

Additional checks:
- Python compileall passed.
- Node JavaScript syntax check passed.
- FastAPI health endpoint returned version 0.6.0.
- Metric catalogue endpoint returned 9 definitions.
- Compare-both without a live provider returned HTTP 503 and a clear explanation because the offline snapshot contains consolidated data only.

Limitations of verification:
- No live authenticated Upstox request was performed.
- Browser automation screenshots could not be completed because local Chromium navigation is blocked in the build environment.
- GitHub Actions has not yet been confirmed green.

## Still incomplete in GitHub

- The complete FastAPI application, static frontend, launchers, and existing v0.5 research workflow have not yet been transferred into this repository.
- No cloud deployment exists.
- No full financial-statement ingestion pipeline exists in the public repository.
- No full company-page integration exists in GitHub yet, although the local v0.6 update contains the selector and metric explanation integration.
- No public licensed financial-data source has been deployed.

## Data safety

The public repository intentionally excludes the local Swiggy filing snapshot, local instrument directory, API credentials, private databases, and provider cache files. Public source code is not a licence to redistribute provider data.

## Next steps

1. Transfer the complete application source after a secret and source-rights audit.
2. Add a synthetic test fixture so CI does not depend on a real-company local filing snapshot.
3. Integrate the company page with the metric catalogue and reporting-basis selector in the repository.
4. Verify GitHub Actions.
5. Open a review pull request; do not merge or deploy without explicit owner approval.

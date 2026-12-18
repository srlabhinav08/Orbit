# ORBIT v0.6 implementation status

Last updated: 2026-12-18

## Work completed on branch v0.6-fundamental-foundation

- Added the v0.6 product and delivery plan.
- Added a canonical financial data model specification.
- Added an initial metric catalogue with formula definitions and caveats.
- Added source-rights and connector-isolation policy.
- Added contributor guidance and an approval-before-merge workflow.
- Added a provenance-aware Python metric core:
  - FinancialObservation input model.
  - MetricResult output model with formula version and input observation IDs.
  - Margin calculation.
  - Comparable-period growth calculation.
  - Net debt (including negative net debt / net cash).
  - Current ratio.
  - Free cash flow (requires capex normalised as positive spend).
  - Debt/equity with negative-equity guard.
  - Operating cash-flow conversion.
  - Interest coverage.
  - Return on average balance, requiring adjacent opening and closing dates.
- Added unit tests for calculation correctness, provenance, missing data, unit/basis/period mismatches, and misleading denominator cases.
- Added a GitHub Actions workflow targeting Python 3.11, 3.12 and 3.13.
- Expanded .gitignore to exclude local environment files, credentials, SQLite stores and private research folders.

## Verification

The integrated local application suite plus the new financial metric tests passed: **37 tests** on Python 3.13.

Breakdown:
- Existing v0.5 application suite: 17 tests.
- Initial metric core: 11 tests.
- Additional cash-flow, leverage, coverage and return tests: 9 tests.

This verification was run locally against the staged v0.5 application plus the v0.6 metric package. It is not yet a GitHub Actions result. The hosted workflow has been added, but no completed CI run has yet been verified.

## Not yet completed

- The full v0.5 application source has not yet been transferred into this GitHub repository.
- No changes have been merged into main.
- No cloud deployment has been created.
- No public or licensed live financial data connector has been deployed.
- No full quarterly/annual statement importer has been completed.
- No consolidated/standalone company-page UI has been implemented in this repository.
- No company-wide ratios are enabled until all required inputs and period-alignment rules are available.

## Data-source caution

The local v0.5 archive includes a Swiggy filing snapshot and an NSE instrument directory. They are intentionally excluded from this public repository branch until their publication and redistribution rights are verified. The current repository contains specifications and calculation software, not a redistributable financial dataset.

The local prototype also includes an NSE archive fetch helper and an automated NSE directory refresh script. Those are not being transferred into the public branch because NSE's terms restrict automated collection. An offline parser can be retained separately from any prohibited automated retrieval.

## Next implementation steps

1. Finish a source and secret review of the v0.5 application.
2. Transfer the application source without local data, credentials, cache files or unreviewed automated exchange-scraping utilities.
3. Integrate the metric core into the FastAPI application.
4. Expand calculation coverage and tests before exposing ratios in the UI.
5. Add reporting-basis and period controls to the company page.
6. Add source-linked metric explanations in the interface.
7. Verify GitHub Actions and fix failures before opening a review pull request.
8. Merge or deploy only after explicit owner approval.

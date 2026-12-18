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
  - Period-aligned growth calculation.
  - Net debt (including negative net debt / net cash).
  - Current ratio.
  - Compatibility checks for company, accounting basis, currency, unit, period, context and missing-data status.
- Added focused unit tests for the metric core.
- Added a GitHub Actions workflow for Python 3.11, 3.12 and 3.13.
- Expanded .gitignore to exclude local environment files, credentials, SQLite stores and private research folders.

## Verification

The 11 focused metric-core unit tests passed locally on Python 3.13.

The earlier ORBIT v0.5 application suite also passed 17 tests when the v0.5 update archive was correctly layered over its v0.4 base archive. The v0.5 update archive is a patch and is not standalone.

The GitHub Actions workflow has been added, but no hosted workflow run has yet been verified. Do not describe CI as green until GitHub reports a completed successful run.

## Not yet completed

- The full v0.5 application source has not yet been transferred into this GitHub repository.
- No changes have been merged into main.
- No cloud deployment has been created.
- No public or licensed live financial data connector has been deployed.
- No full quarterly/annual statement importer has been completed.
- No consolidated/standalone company-page UI has been implemented in this repository.
- No company-wide ratios are enabled until all required inputs and period-alignment rules are available.

## Next implementation steps

1. Transfer the tested v0.5 application source to this repository, after secret and private-data review.
2. Integrate the metric core into the existing FastAPI application.
3. Expand calculation coverage and tests before exposing ratios in the UI.
4. Add reporting-basis and period controls to the company page.
5. Add source-linked metric explanations in the interface.
6. Run GitHub Actions and fix all failures before opening a review pull request.
7. Merge/deploy only after explicit owner approval.

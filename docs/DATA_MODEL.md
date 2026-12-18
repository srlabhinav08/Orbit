# ORBIT Canonical Financial Data Model

## Design goal

Keep reported facts, normalised mappings, calculations, and interpretations separate. Every displayed value must be traceable and reproducible.

## Core entities

### Company
- Stable internal company ID.
- Legal name and common display name.
- CIN, ISIN, NSE symbol, BSE code, and source-specific identifiers where available.
- Sector and industry classifications, each with source and effective dates.
- Identifier history so symbol changes and corporate actions do not break history.

### Reporting period
- Period start and end dates.
- Period kind: quarter, half-year, nine-month, financial year, trailing twelve months, or point-in-time.
- Fiscal year label and fiscal quarter label.
- Publication / filing timestamp.
- Original filing timestamp and any restatement timestamp.

### Reported observation
- Company ID and reporting-period ID.
- Statement type: income statement, balance sheet, cash flow, segment, ownership, or other disclosure.
- Original source line-item label and original taxonomy / XBRL concept where available.
- Normalised metric key, nullable until mapped.
- Numeric value stored without display rounding.
- Currency and scale / unit (INR, INR thousands, INR lakhs, INR crores, shares, percentage, days, etc.).
- Accounting basis: consolidated or standalone.
- Duration or instant context.
- Source document URL / filing reference, page or XBRL context, retrieval timestamp.
- Source-rights record ID and permitted use category.
- Validation status, mapping confidence, and reviewer note.
- Revision / restatement lineage.

### Derived metric
- Company ID, period, accounting basis, and metric key.
- Numeric result and display unit.
- Formula identifier and formula version.
- Explicit source observation IDs / dependencies.
- Period-alignment policy and assumptions.
- Calculation timestamp and code version.
- Availability status and a machine-readable reason when unavailable.

### Source rights
For every source connector, record:
- Automated retrieval permitted?
- Local storage permitted?
- Transformation permitted?
- Public display permitted?
- Redistribution permitted?
- Commercial use permitted?
- Attribution requirements.
- Retention limits, rate limits, and terms URL.
- Verification date and review notes.

## Important modelling rules

1. Missing, zero, not applicable, not disclosed, and not yet reported are separate states.
2. Never mix consolidated and standalone values in one calculation.
3. Do not compare a quarterly flow with an annual flow without an explicit conversion.
4. Balance-sheet values are point-in-time; income and cash-flow values cover a duration.
5. Quarterly, half-year, nine-month and annual cumulative cash-flow disclosures must be labelled and reconciled carefully.
6. Preserve original values and original labels even when mapping to a common metric.
7. Keep restated values as new revisions; never erase the previously published observation.
8. Use as-of dates for historical tests to prevent look-ahead bias.
9. Apply display rounding only at the presentation layer.
10. A derived metric inherits the strictest applicable rights of its source inputs unless the source licence explicitly provides otherwise.

## Suggested storage layout

- PostgreSQL: companies, identifiers, source-rights records, periods, observations, formula registry, calculation results, research metadata.
- Parquet: bulk exports of only redistributable datasets.
- Object storage: source documents only where caching and redistribution are permitted.
- Local/private store: personal credentials and restricted datasets, never in public tables or public exports.

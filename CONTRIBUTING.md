# Contributing to ORBIT

Thanks for helping make financial research more understandable and reproducible.

## Working agreement
- Do not push unfinished changes directly to main.
- Work on a focused feature branch.
- Open a pull request with a plain-language explanation of the problem and proposed change.
- Keep tests and documentation with the code.
- Do not merge or deploy without explicit project-owner approval.

## Before changing financial calculations
1. Identify the source observations and exact reporting periods.
2. State the accounting basis (consolidated or standalone).
3. State units, currency, and formula convention.
4. Add tests for normal cases, missing values, negative values, and zero/near-zero denominators.
5. Keep display rounding separate from stored values.
6. Explain cases where a metric is not meaningful.

## Data and licensing
A public repository does not make third-party data freely redistributable. Before adding a connector or dataset, document whether automated retrieval, storage, transformation, public display, redistribution, and commercial use are permitted. Preserve attribution and provenance.

Do not add restricted raw data, API credentials, local database files, or personal reports to the repository.

## User-facing explanations
Each important metric should explain:
- What it measures in ordinary language.
- The formula and actual input values.
- Whether competitor comparison is meaningful.
- How it has changed over time.
- Important limitations and alternative interpretations.

## Review checklist
- [ ] Tests pass.
- [ ] Documentation updated.
- [ ] No credentials or restricted datasets added.
- [ ] Consolidated/standalone and period alignment are explicit.
- [ ] Source and calculation provenance is preserved.
- [ ] No unsupported probability, causal claim, or recommendation is presented as fact.

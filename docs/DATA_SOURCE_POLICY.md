# Data source rights and connector policy

Every source connector must have a reviewed rights record before automated ingestion.

## Required permission fields
- Automated retrieval permitted?
- Local storage permitted?
- Transformation / derived calculations permitted?
- Public display permitted?
- Bulk redistribution permitted?
- Commercial use permitted?
- Attribution / notice requirements.
- Rate limits and retention restrictions.
- Terms URL, review date, and reviewer notes.

## Data lanes

### Open-public
The source terms permit the intended collection, transformation, public display, and redistribution. Only this lane may feed public database exports.

### Licensed-display
A contract permits specified application display or analysis but not bulk redistribution. Apply the contract's scope, user limits, storage and retention rules.

### Private-local
A provider permits use only by an individual subscriber for their own research. Keep credentials, source data, derived reports where required, and caches in a private local environment. Do not expose through shared hosting or public APIs.

### Link-only
The source can be referenced as an external source, but ORBIT does not automatically collect or republish the content.

## Inheritance rule
Derived values should inherit restrictions from their inputs unless the licence clearly permits publication of the derived result. Combining multiple sources does not remove the restrictions of any input.

## Safe defaults
If rights are unclear, set the source to link-only and do not ingest it automatically. Re-review terms periodically because provider policies can change.

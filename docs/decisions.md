# Engineering decisions, edge cases and trade-offs

## Business questions and assumptions

Questions to confirm with procurement:
1. Is the baseline price approved and frozen per item and round?
2. Are FX rates fixed at RFP launch, bid submission, award date, or finance close?
3. Does offered quantity mean firm capacity for the delivery period?
4. Is the 40% supplier cap a hard constraint or a warning? Is it based on spend, volume, category, or project?
5. For custom mix, are shares defined by spend, quantity, item, or overall supplier allocation?
6. What exact inputs and weights define TCO and ESG scoring?
7. How should taxes, rebates, MOQ, lead time, quality and payment terms be represented?
8. Who can approve a scenario and who can release an award?

Assumptions used in this MVP:
- FX rates are reporting-currency units per one unit of source currency.
- Prices and baseline values are per-unit; all quantities use a common unit per item.
- `offered_quantity` is a hard maximum.
- Savings are against the baseline in the approved item data.
- A supplier cap is a spend share and is applied as a per-supplier spend budget based on a provisional unconstrained estimate.
- Custom mix shares are per-item target quantity proportions.
- The implementation is an interview-scale MVP, not a production optimiser.

## Hard cases

| Case | Handling |
|---|---|
| Late supplier resubmission | Keep original submission immutable; create a new version with timestamp and status. Buyer decides whether the new version is eligible for the round. |
| Supplier name mismatch | Normalise punctuation/case/legal suffixes, generate candidate matches, require human confirmation below a confidence threshold, retain alias history. |
| Invalid/incomplete LLM output | Validate against Pydantic schema; retry boundedly; preserve raw output; route unresolved fields to buyer review. If Azure OpenAI is down, continue deterministic processing from manually entered data. |
| Partial quantity | Allocate only up to offered quantity; split across suppliers; return a coverage gap if total capacity is insufficient. |
| Foreign currency | Convert to a single reporting currency with explicit FX table and FX version; never compare raw prices across currencies. |
| Why was supplier recommended? | Return ranked bid, converted price/TCO/ESG inputs, quantity awarded, source file, FX rate, constraints and tie-break reason. |

## Cap handling

The assignment asks for a cap on supplier share. This MVP applies a transparent greedy spend budget per supplier using the provisional unconstrained best-price award estimate multiplied by the configured cap. If the cap blocks further award, the remaining quantity is returned in `coverage_gaps`; the engine does not violate the cap to force coverage.

This is deliberately not described as a globally optimal solution. A production-grade implementation should formulate the allocation as a mixed-integer linear program (MILP) or CP-SAT problem with:
- quantity variables by item and supplier,
- supplier capacity constraints,
- requested quantity constraints,
- supplier spend-share constraints,
- scenario-specific objective and business constraints,
- explicit infeasibility diagnostics.

## Trade-offs and roadmap

### Build first
- CSV/XLSX ingestion with strict validation.
- Canonical supplier and item identifiers.
- Deterministic best-price scenario and auditable savings.
- Scenario snapshot versioning and approval workflow.
- Project-level authorization and supplier data isolation.

### Add next
- Excel parsing and workbook generation.
- Robust custom-mix, TCO and ESG configuration with buyer-controlled weights.
- MILP/CP-SAT allocation solver for exact supplier caps and multi-constraint optimisation.
- PostgreSQL persistence, Blob Storage, Entra ID, background jobs and observability.
- Contract leakage module and Word sourcing summary generation.

### Postpone
- Autonomous email sending, autonomous award approval, complex multi-agent workflows.
- Free-form AI financial calculations.
- Full front-end polish before core calculations and auditability are stable.

## Security and production readiness

Before real supplier data:
- Entra ID JWT validation and project membership checks on every route.
- Supplier-specific read models; never expose other suppliers' bids.
- Private endpoints, managed identities, Key Vault, WAF and encryption.
- Blob versioning/retention, immutable audit records and least-privilege roles.
- Malware scanning and file-size/type limits for uploads.
- PII and prompt-injection controls for document ingestion.
- App Insights traces, structured logs, metrics and alerting.
- CI/CD with environment approvals and Bicep infrastructure deployment.

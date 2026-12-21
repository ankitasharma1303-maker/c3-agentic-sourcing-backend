# Architecture and data flow

## Scope
The implementation deep-dives into the backend track named in the case study: response consolidation, cost scenarios and award allocation. It is designed as a modular service boundary that can sit inside the larger C3 platform.

## Logical architecture

```mermaid
flowchart LR
    A[Buyer / Category Manager] --> UI[React + TypeScript]
    UI --> API[FastAPI API]
    API --> AUTH[Entra ID / project RBAC]
    API --> ING[Bid ingestion and validation]
    ING --> RAW[(Blob: immutable source files)]
    ING --> NORM[(PostgreSQL: normalized bids)]
    NORM --> ENGINE[Deterministic scenario engine]
    ENGINE --> SNAP[(Scenario snapshots)]
    SNAP --> REVIEW[Buyer review and approval]
    REVIEW --> ART[Allocation / award report artifacts in Blob]
    API --> OBS[Application Insights]
    LLM[Azure OpenAI] -. extraction, mapping suggestions, narrative only .-> API
```

## Main data flow

1. Buyer uploads supplier response workbook or CSV.
2. API stores original file in project/round-scoped Blob Storage and records metadata/hash.
3. Ingestion validates file type, schema, required fields, currencies, numeric values and item references.
4. Supplier aliases are reconciled to canonical supplier IDs. Unmatched names enter a manual-review queue; no silent fuzzy-match write.
5. Normalised bid rows are persisted in PostgreSQL with source file, round, submission time and validation status.
6. Scenario engine converts prices to reporting currency, applies a deterministic strategy, enforces requested/offered quantity constraints and calculates savings/concentration.
7. API persists a versioned scenario snapshot. Buyer compares and approves; only then can later modules create outbound emails or award artifacts.
8. Every artifact references the source bid version, FX version, engine version and approver.

## Storage layout

```text
/projects/{project_id}/
  /tender/source/
  /tender/extraction-drafts/
  /templates/
  /rounds/{round_id}/
    /distribution/
    /bid-input/original/
    /bid-input/validated/
    /feedback/drafts/
    /negotiations/
    /bid-evaluation/scenario-snapshots/
  /award/allocations/
  /award/reports/
  /contracts/
  /invoices/
  /leakage/results/
```

PostgreSQL stores relational metadata and negotiation data: projects, memberships, suppliers, supplier aliases, rounds, bid submissions, bid lines, scenario runs, allocations, approvals and audit events. Blob stores original files and generated documents.

## AI versus deterministic responsibilities

| Capability | Approach | Reason |
|---|---|---|
| Tender document extraction | Azure OpenAI + Document Intelligence | Unstructured text; output must be schema-validated and buyer-approved |
| Bid column mapping suggestions | LLM-assisted suggestions | Inconsistent supplier workbook layouts |
| Supplier name candidate matching | Normalisation + fuzzy candidate ranking; human confirms uncertain matches | Prevent wrong supplier attribution |
| Scenario calculation / savings / FX / allocation | Deterministic Python | Financial figures must be reproducible |
| Scenario explanation / feedback draft | LLM draft grounded in saved calculation facts | Human reviews; model cannot alter figures |
| Approval / sending emails | Human action + Graph | No outbound action without buyer approval |

## API surface

- `GET /health` — service health.
- `POST /api/v1/bids/validate` — validate an uploaded CSV.
- `POST /api/v1/scenarios` — calculate one scenario and return allocation, savings, concentration and coverage gaps.

A production implementation would add project and round IDs to every route and enforce Entra ID project membership before reading or writing data.

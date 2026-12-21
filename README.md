# C3 Agentic Sourcing Platform — Backend Engineering Submission

A runnable, deterministic FastAPI backend MVP for the **Response Consolidation, Scenario Engine and Award Allocation** part of the C3 Agentic Sourcing case study.

This is a focused interview submission, not a claim that the full enterprise platform is deployed. It demonstrates the backend track requested in the brief: normalised bid validation, multi-scenario award calculations, quantity constraints, supplier-share cap handling, audit-friendly outputs, and API tests.

## What is included

- FastAPI REST API with typed request/response schemas.
- CSV bid ingestion and validation.
- Five scenario types:
  - `best_price`
  - `incumbent_only`
  - `custom_mix`
  - `lowest_tco`
  - `sustainable`
- Deterministic allocation engine using `Decimal` for financial arithmetic.
- Per-supplier offered-quantity and per-item requested-quantity constraints.
- Optional supplier spend-share cap. The cap is enforced as a spend budget derived from a provisional unconstrained award estimate; if the cap prevents full coverage, the API reports the uncovered quantity instead of silently violating the cap.
- Savings, supplier shares, split-item flags, concentration risk (>40%), and HHI-style concentration index.
- Input validation, explicit exceptions, API endpoints, sample data, tests, architecture and decision notes.

## Quick start

Python 3.10+ recommended.

```bash
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1

pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open:
- Swagger UI: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

## Run the sample scenario

```bash
python -m app.cli --input data/sample_case.json --scenario best_price
python -m app.cli --input data/sample_case.json --scenario best_price --supplier-cap 0.40
```

## API examples

### Calculate a scenario

```bash
curl -X POST http://127.0.0.1:8000/api/v1/scenarios \
  -H "Content-Type: application/json" \
  -d @data/sample_case.json
```

The request body contains `items`, `bids`, `scenario`, `fx_rates`, and optional scenario settings. The provided sample is the exact allocation exercise in the case study.

### Validate a CSV

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/bids/validate" \
  -F "file=@data/sample_bids.csv"
```

## Sample calculation from the case study

The case study gives:
- Item 1 requested quantity: 1,000,000; baseline €0.55.
- Item 2 requested quantity: 400,000; baseline €1.15.
- EUR/DKK: 1 EUR = 7.46 DKK.

For the best-price scenario:
- Item 1: Supplier B supplies 600,000 at €0.49; Supplier C supplies the remaining 400,000 at DKK 3.70 / 7.46 = approximately €0.49597855.
- Item 2: Supplier B supplies 400,000 at €1.05.
- Baseline spend: €1,010,000.00.
- Awarded spend: approximately €912,391.42.
- Savings: approximately €97,608.58 (9.6642%).

Supplier C's offer is not ignored or treated as EUR: it is converted to the reporting currency using the explicit FX rate. Supplier A is not selected for these items because its EUR unit prices are higher than the available alternatives.

## Design choices

1. **Deterministic financial calculations.** LLMs may help extract tender context, map columns or explain a scenario, but they must not calculate or invent financial totals.
2. **Human approval boundary.** This MVP calculates recommendations only. It does not send supplier emails or approve awards.
3. **Immutable scenario concept.** The API returns a calculation snapshot with input and output values. A production system should persist the snapshot, source file hashes, FX version, engine version, approver and timestamp.
4. **No cross-supplier data exposure.** Production authorization must scope every read/write to the project and ensure suppliers can only see their own bid/feedback.
5. **Cap transparency.** A cap may create a coverage gap. The engine reports it; it never silently exceeds supplier capacity or cap budget.

## What is intentionally not implemented

This is a focused backend MVP. It does not include live Azure OpenAI, Entra ID, Blob Storage, PostgreSQL, Microsoft Graph, SharePoint, Document Intelligence, React UI, or deployed Azure infrastructure. These are described in `docs/architecture.md` and `docs/decisions.md` as production integration points. Authentication and persistent storage must be added before handling real supplier data.

## Test

```bash
pytest -q
```

## Suggested interview walkthrough (5–7 minutes)

1. Start with the business problem and explain why the calculation core is deterministic.
2. Open `docs/architecture.md` and walk through ingestion → validation → normalized bids → scenario engine → approval artifact.
3. Run the sample case and explain FX conversion and partial bid allocation.
4. Open `app/engine.py` and explain the quantity/cap constraints.
5. Show API docs at `/docs` and run tests.
6. Close with hard cases and production gaps in `docs/decisions.md`.

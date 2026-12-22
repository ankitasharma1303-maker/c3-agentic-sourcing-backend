# C3 Agentic Sourcing — Data & AI Engineering MVP

A runnable local MVP for the **Data and AI** deep-dive in Section 8, item 25.

## Demonstrates
- Structured tender extraction with evidence and review status.
- Supplier-specific column mapping to canonical bid fields.
- Supplier-name candidate matching against a registry.
- Strict Pydantic validation of untrusted structured model output.
- Evaluation metrics against labelled examples (accuracy, per-class precision/recall/F1, abstention rate).
- Human review for low-confidence or ambiguous outputs.

## What is implemented vs proposed
| Area | Implemented in this MVP | Proposed for production |
|---|---|---|
| Tender extraction | Regex extractor, evidence line per field, real-date and currency checks, conflicts and gaps sent to review | Azure AI Document Intelligence + Azure OpenAI with a constrained JSON schema |
| LLM output validation | Pydantic schema, ISO currency and date checks, evidence required, the model can never approve itself, HTTP 422 with field-level errors | Bounded retries, prompt/model versioning, persisted review tasks |
| Column mapping | Alias dictionary + fuzzy match; exact / confirm / choose / unmapped bands; duplicate-target and missing-required checks | LLM suggestions for unfamiliar headers, alias feedback loop |
| Supplier matching | Normalisation (suffixes, accents), ranked candidates with reasons, threshold 0.95 and margin 0.05 | Approved alias tables, embeddings for hard cases |
| Evaluation | Accuracy, macro precision/recall/F1, abstention rate, golden examples file | Larger expert-labelled benchmark, regression gate in CI |
| Allocation (reference) | `app/allocation.py` reproduces the case-study sample: 912,391.42 EUR spend, 97,608.58 EUR savings | Backend scenario engine with a hard supplier-share cap |
| Not implemented | Document OCR, LLM calls, storage, database, authentication, deployment | Azure Blob, PostgreSQL, Entra ID, Container Apps |

Review statuses: `auto_accepted` means every automatic check passed; `approved` is reserved for a human reviewer. Thresholds are starting points to calibrate on labelled data.

All errors share one shape: `{"error": {"code", "message", "details"}}`.

**Scope:** The local extractor is a transparent offline reference implementation. Azure AI Document Intelligence and Azure OpenAI are proposed production adapters, not live integrations. No production accuracy claim is made.

## Run
All commands are run from the `data-ai` folder.
```bash
cd data-ai
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload
```
Open `http://127.0.0.1:8000/docs`.

## API examples
```bash
curl -X POST http://127.0.0.1:8000/api/v1/tender/extract -H "Content-Type: application/json" -d '{"document_text":"Project: Glass Bottle RFP\nCategory: Packaging\nRegion: Germany\nCurrency: EUR\nDeadline: 2027-02-15"}'
curl -X POST http://127.0.0.1:8000/api/v1/columns/map -H "Content-Type: application/json" -d '{"columns":["Vendor","Material Code","Unit Cost","Qty Offered","Curr"]}'
curl -X POST http://127.0.0.1:8000/api/v1/suppliers/match -H "Content-Type: application/json" -d '{"supplier_name":"Acme Packagin GmbH","registry":["ACME Packaging GmbH","Northstar Containers Ltd"]}'
```

## Files
`app/models.py` schemas; `allocation.py` reference sample calculation; `extraction.py` tender extraction and validation; `mapping.py` column mapping; `matching.py` supplier matching; `evaluation.py` metrics; `main.py` FastAPI API. `docs/` contains architecture and decisions.


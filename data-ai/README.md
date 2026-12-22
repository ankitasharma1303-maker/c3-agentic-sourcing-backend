# C3 Agentic Sourcing — Data & AI Engineering MVP

A runnable local MVP for the **Data and AI** deep-dive in Section 8, item 25: tender extraction, column mapping and supplier name matching, including how LLM output is validated and how accuracy is evaluated.

## Demonstrates
- **Tender context (Module 2):** the full four-group schema (metadata, timeline, geography, configuration), evidence and confidence per field, and a **draft → edit → approve** workflow with immutable, checksummed versions and an audit trail.
- **LLM output validation:** strict Pydantic schema, ISO currency and real-date checks, contradictory-date check, evidence required for every value; the model can never approve itself.
- **LLM service wrapper:** bounded retries with back-off, timeouts, one repair attempt for invalid output, then safe fallback to manual entry. No value is ever invented.
- **Column mapping (Modules 3, 6, 9):** three profiles — supplier bids, requirements file, award allocation file — with duplicate-target and missing-required checks.
- **Supplier matching (Modules 6, 9):** ranked candidates with reasons, conservative auto-link rule, and whole-file **reconciliation against the bid-sheet roster**.
- **Evaluation:** accuracy, per-class precision/recall/F1, abstention rate, and a golden tender with field-level scoring.
- **Human review** for anything low-confidence, missing, conflicting or ambiguous.

## What is implemented vs proposed
| Area | Implemented in this MVP | Proposed for production |
|---|---|---|
| Tender extraction | Rule-based extractor for all 20 schema fields + requested items; evidence line per value; invalid, conflicting and out-of-order values sent to review | Azure AI Document Intelligence (OCR/layout) + Azure OpenAI structured output, same schema and validation |
| Draft / approval | In-memory store: edit with before/after audit, approval gate on required fields and date order, immutable versions with SHA-256 checksum | PostgreSQL tables, Entra ID roles, project ownership checks |
| LLM output validation | Schema, ISO currency, real and ordered dates, non-negative numbers, evidence required, HTTP 422 with field-level errors | Prompt/model version stored per extraction, regression gate in CI |
| LLM service handling | `app/llm_client.py`: retry + back-off, repair attempt, manual-entry fallback; tested with a scripted model | Azure OpenAI adapter implementing `StructuredLLM.complete()`, Application Insights traces |
| Column mapping | Alias dictionaries for bid / requirements / award files; exact, confirm, choose, unmapped bands | LLM suggestions for unfamiliar headers, alias feedback loop |
| Supplier matching | Normalisation (suffixes, accents, A/S), ranked candidates with reasons, threshold 0.95 and margin 0.05, roster reconciliation | Approved alias tables, embeddings for hard cases |
| Evaluation | Accuracy, macro P/R/F1, abstention rate, golden tender and mapping examples | Larger expert-labelled benchmark per task |
| Allocation (reference) | `app/allocation.py` reproduces the case-study sample: 912,391.42 EUR spend, 97,608.58 EUR savings | Backend scenario engine with a hard supplier-share cap |
| Not implemented | Document OCR, real LLM calls, persistent storage, authentication, deployment | Azure Blob, PostgreSQL, Entra ID, Container Apps, Bicep, Azure Pipelines |

Review statuses: `auto_accepted` means every automatic check passed; `approved` is reserved for a human. Thresholds and the mandatory-field list are proposed starting points to confirm with the business and calibrate on labelled data. All errors share one shape: `{"error": {"code", "message", "details"}}`.

## Run
All commands are run from the `data-ai` folder.
```bash
cd data-ai
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pytest -q
uvicorn app.main:app --reload
```
Open `http://127.0.0.1:8000/docs`.

## API
| Method & path | Purpose |
|---|---|
| `GET /health` | Health check |
| `POST /api/v1/tender/extract` | Extract the tender context from text |
| `POST /api/v1/tender/validate-llm-output` | Validate structured model output (422 on failure) |
| `POST /api/v1/tender/drafts` | Extract and save a draft |
| `GET` / `PATCH /api/v1/tender/drafts/{id}` | View / edit a draft (buyer edits are audited) |
| `POST /api/v1/tender/drafts/{id}/approve` | Approve (needs required fields and ordered dates) |
| `GET /api/v1/tender/drafts/{id}/approved?version=` | Read an approved, immutable version |
| `POST /api/v1/tender/drafts/{id}/new-version` | Start a new draft from the approved version |
| `POST /api/v1/columns/map` | Suggest mappings; `profile` = `bid`, `requirements` or `award` |
| `POST /api/v1/suppliers/match` | Rank candidates for one supplier name |
| `POST /api/v1/suppliers/reconcile` | Match a whole list of names against the roster |
| `POST /api/v1/evaluation/field` | Field-level evaluation metrics |

## Examples
```bash
curl -X POST http://127.0.0.1:8000/api/v1/tender/extract -H "Content-Type: application/json" -d '{"document_text":"Project: Glass Bottle RFP\nCategory: Packaging\nRegion: Germany\nCurrency: EUR\nDeadline: 2027-02-15"}'
curl -X POST http://127.0.0.1:8000/api/v1/columns/map -H "Content-Type: application/json" -d '{"columns":["Item ID","Vendor","Allocated Qty","Unit Price"],"profile":"award"}'
curl -X POST http://127.0.0.1:8000/api/v1/suppliers/reconcile -H "Content-Type: application/json" -d '{"names":["Acme Packagin GmbH","Zeta Logistics"],"roster":["ACME Packaging GmbH","Northstar Containers Ltd"]}'
```
`data/sample_tender.txt` is a full tender; `data/sample_tender_expected.json` holds its labels (the extractor scores 22/22).

## Files
`app/models.py` schemas and validation rules; `extraction.py` extraction + validation of LLM output; `workflow.py` draft/approve store; `llm_client.py` retry and fallback wrapper; `mapping.py` column mapping; `matching.py` supplier matching and reconciliation; `evaluation.py` metrics; `allocation.py` reference sample calculation; `main.py` FastAPI API. `docs/` contains architecture and decisions; `tests/` has 66 tests.

**Scope:** The local extractor is a transparent offline reference implementation. Azure AI Document Intelligence and Azure OpenAI are proposed production adapters, not live integrations. No production accuracy claim is made.

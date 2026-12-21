# C3 Agentic Sourcing — Data & AI Engineering MVP

A runnable local MVP for the **Data and AI** deep-dive in Section 8, item 25.

## Demonstrates
- Structured tender extraction with evidence and review status.
- Supplier-specific column mapping to canonical bid fields.
- Supplier-name candidate matching against a registry.
- Strict Pydantic validation of untrusted structured model output.
- Evaluation metrics against labelled examples.
- Human review for low-confidence or ambiguous outputs.

**Scope:** The local extractor is a transparent offline reference implementation. Azure AI Document Intelligence and Azure OpenAI are proposed production adapters, not live integrations. No production accuracy claim is made.

## Run
```bash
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
curl -X POST http://127.0.0.1:8000/api/v1/tender/extract -H "Content-Type: application/json" -d '{"document_text":"Project: Glass Bottle RFP\\nCategory: Packaging\\nRegion: Germany\\nCurrency: EUR\\nDeadline: 2027-02-15"}'
curl -X POST http://127.0.0.1:8000/api/v1/columns/map -H "Content-Type: application/json" -d '{"columns":["Vendor","Material Code","Unit Cost","Qty Offered","Curr"]}'
curl -X POST http://127.0.0.1:8000/api/v1/suppliers/match -H "Content-Type: application/json" -d '{"supplier_name":"Acme Packagin GmbH","registry":["ACME Packaging GmbH","Northstar Containers Ltd"]}'
```

## Files
`app/models.py` schemas; `extraction.py` tender extraction and validation; `mapping.py` column mapping; `matching.py` supplier matching; `evaluation.py` metrics; `main.py` FastAPI API. `docs/` contains architecture and decisions.

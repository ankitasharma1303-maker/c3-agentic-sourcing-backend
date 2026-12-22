# Architecture — Data & AI Deep Dive

## Flow
1. Upload PDF/DOCX/XLSX; retain original, checksum, project ID and version in Azure Blob Storage.
2. Azure AI Document Intelligence extracts OCR, layout, tables and page references.
3. Azure OpenAI interprets relevant content into constrained structured JSON and suggests column mappings.
4. Pydantic validates schema; deterministic rules validate dates, currencies, numbers, required fields and references.
5. Supplier matcher ranks candidates from the approved supplier registry using aliases, similarity and optionally embeddings.
6. Buyer reviews uncertain values, mappings and matches. Persist reviewer, timestamp, reason and before/after values.
7. Approved canonical data flows to deterministic bid consolidation and scenario calculations.

## Production components
FastAPI/Python; Azure AI Document Intelligence; Azure OpenAI; Azure Blob Storage; PostgreSQL; Microsoft Entra ID; Key Vault/managed identity; Application Insights.

## AI vs deterministic vs human
- AI: interpret tender prose, propose structured fields, suggest column mappings and supplier candidates.
- Deterministic: schema/type/range checks, required fields, currency/date validation, similarity scoring, financial calculations downstream.
- Human: approve uncertain extraction, mapping and identity resolution; approve supplier communication and award.

## Safety and fallback
Invalid JSON is rejected by schema validation; allow one bounded repair retry, then manual review. Low confidence or close candidates are not silently accepted. Service outage triggers bounded retry and resumable jobs. Preserve original source and evidence. Treat uploaded content as untrusted input and isolate supplier/project context.

## Evaluation
Use expert-labelled tenders and supplier workbooks. Split by document/template/supplier to reduce leakage. Measure field-level exact match, precision, recall, F1, date/numeric normalization, column mapping accuracy, supplier match precision/recall, false-merge rate, abstention rate, reviewer correction rate, latency and cost. The small sample data here is illustrative, not a production benchmark.

## Where this is in the code
Tender draft/approval: `app/workflow.py`. Retry, repair and manual-entry fallback around the model: `app/llm_client.py`. Schema and validation rules: `app/models.py`, `app/extraction.py`. The wrapper is tested with a scripted model; a real Azure OpenAI client only needs to implement `StructuredLLM.complete()`.

# Interview Walkthrough — Data & AI

“I focused on the Data and AI part of the sourcing workflow. Tender documents and supplier workbooks are inconsistent, so I designed a pipeline that extracts structured fields, maps supplier-specific columns and matches supplier names to a canonical registry. Azure AI Document Intelligence handles document layout and tables; Azure OpenAI proposes structured interpretations; Pydantic and deterministic rules validate the results. Low-confidence or ambiguous outputs go to a buyer review queue. I would evaluate extraction, mapping and matching using expert-labelled data, measuring field-level accuracy, precision, recall, false-merge rate and manual-review rate. The LLM never calculates savings or makes award decisions.”

## Hard cases
- Invalid/incomplete JSON: schema validation, one repair retry, then manual review.
- Supplier alias ambiguity: show top candidates and require confirmation.
- Azure outage: retain source, bounded retry, resumable job; no fabricated result.
- Unknown workbook column: preserve as unmapped and ask buyer.
- Late resubmission: retain both versions, mark late and apply procurement policy; do not overwrite silently.
- Conflicting tender facts: show evidence from both sources and request buyer decision.

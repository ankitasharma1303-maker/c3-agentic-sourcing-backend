# Design Decisions and Trade-offs

- Use typed structured output, not free-form prose; reject unknown fields.
- Retain source evidence for every extracted value where possible.
- Confidence is a signal, not proof. Validate with rules and human review.
- Abstain rather than guess when mapping or supplier matching is ambiguous.
- Never use an LLM for FX conversion, savings, ranking or award allocation.
- Version source files, prompts, model, schema, mappings and reviewer decisions.
- Similarity matching is cheap and explainable but can miss semantic aliases; production can combine curated aliases, token similarity and embeddings.
- Higher thresholds reduce false acceptance but increase manual review. Calibrate thresholds on labelled validation data.
- Build first: canonical schema, evidence capture, deterministic validation and review queue. Next: robust workbook parsing, supplier registry and Azure adapters. Postpone autonomous supplier emails.

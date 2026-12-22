import re
from datetime import date
from pydantic import ValidationError
from app.models import TenderContext, ReviewStatus

PATTERNS = {
    "project_name": r"(?im)^\s*(?:project|tender|rfp)\s*:\s*(.+)$",
    "category": r"(?im)^\s*category\s*:\s*(.+)$",
    "region": r"(?im)^\s*region\s*:\s*(.+)$",
    "currency": r"(?im)^\s*currency\s*:\s*([A-Z]{3})\s*$",
    "submission_deadline": r"(?im)^\s*(?:deadline|submission deadline)\s*:\s*(\d{4}-\d{2}-\d{2})\s*$",
}


def extract_tender_context(document_text: str, minimum_confidence: float = .85) -> TenderContext:
    """Rule-based reference extractor. Every value keeps its source line as evidence.
    Missing, invalid or conflicting values are never filled in: they go to human review."""
    found, evidence, warnings = {}, {}, []
    for field, pattern in PATTERNS.items():
        matches = list(re.finditer(pattern, document_text))
        if not matches:
            continue
        values = list(dict.fromkeys(m.group(1).strip() for m in matches))
        evidence[field] = " | ".join(dict.fromkeys(m.group(0).strip() for m in matches))
        if len(values) > 1:
            warnings.append(f"Conflicting values for {field}: {', '.join(values)}; buyer decision required.")
            continue
        value = values[0]
        if field == "submission_deadline":
            try:
                date.fromisoformat(value)
            except ValueError:
                warnings.append(f"Invalid date for {field}: {value}.")
                continue
        found[field] = value
    items = [i.strip() for i in re.findall(r"(?im)^\s*(?:item|material)\s*:\s*(.+)$", document_text)]
    confidence = len(found) / len(PATTERNS)
    missing = [k for k in PATTERNS if k not in found]
    if missing:
        warnings.append("Missing or unusable fields: " + ", ".join(missing))
    if confidence < minimum_confidence:
        warnings.append("Below confidence threshold; buyer review required.")
    ok = not missing and not any(w.startswith(("Conflicting", "Invalid")) for w in warnings) and confidence >= minimum_confidence
    status = ReviewStatus.auto_accepted if ok else ReviewStatus.needs_review
    return TenderContext(**found, requested_items=items, evidence=evidence,
                         confidence=round(confidence, 4), review_status=status, warnings=warnings)


def validate_llm_output(payload: dict, minimum_confidence: float = .85) -> TenderContext:
    """Validate untrusted structured model output.
    Schema/format failures raise ValidationError (the API returns 422). The model can never
    approve itself: whatever status it sends is replaced by our own checks."""
    result = TenderContext.model_validate(payload)
    result.warnings = list(result.warnings)
    populated = [f for f in PATTERNS if getattr(result, f) is not None]
    no_evidence = [f for f in populated if not result.evidence.get(f)]
    if no_evidence:
        result.warnings.append("No source evidence for: " + ", ".join(no_evidence))
    if result.confidence < minimum_confidence:
        result.warnings.append("Model confidence below threshold.")
    missing = [f for f in PATTERNS if getattr(result, f) is None]
    if missing:
        result.warnings.append("Missing fields: " + ", ".join(missing))
    clean = not no_evidence and not missing and result.confidence >= minimum_confidence
    result.review_status = ReviewStatus.auto_accepted if clean else ReviewStatus.needs_review
    return result

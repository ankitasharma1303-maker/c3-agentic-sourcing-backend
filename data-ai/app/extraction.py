import re
from pydantic import ValidationError
from app.models import TenderContext, ReviewStatus

PATTERNS = {
 "project_name": r"(?im)^\s*(?:project|tender|rfp)\s*:\s*(.+)$",
 "category": r"(?im)^\s*category\s*:\s*(.+)$",
 "region": r"(?im)^\s*region\s*:\s*(.+)$",
 "currency": r"(?im)^\s*currency\s*:\s*([A-Z]{3})\s*$",
 "submission_deadline": r"(?im)^\s*(?:deadline|submission deadline)\s*:\s*(\d{4}-\d{2}-\d{2})\s*$",
}

def extract_tender_context(document_text: str, minimum_confidence: float=.85) -> TenderContext:
    found, evidence, warnings = {}, {}, []
    for field, pattern in PATTERNS.items():
        m=re.search(pattern,document_text)
        if m:
            found[field]=m.group(1).strip()
            evidence[field]=m.group(0).strip()
    items=re.findall(r"(?im)^\s*(?:item|material)\s*:\s*(.+)$",document_text)
    confidence=len(found)/len(PATTERNS)
    missing=[k for k in PATTERNS if k not in found]
    if missing: warnings.append("Missing fields: "+", ".join(missing))
    if confidence < minimum_confidence: warnings.append("Below confidence threshold; buyer review required.")
    status=ReviewStatus.approved if not missing and confidence>=minimum_confidence else ReviewStatus.needs_review
    return TenderContext(**found,requested_items=items,evidence=evidence,confidence=round(confidence,4),review_status=status,warnings=warnings)

def validate_llm_output(payload: dict, minimum_confidence: float=.85) -> TenderContext:
    result=TenderContext.model_validate(payload)
    if result.confidence < minimum_confidence:
        result.review_status=ReviewStatus.needs_review
        result.warnings.append("Model confidence below threshold.")
    return result

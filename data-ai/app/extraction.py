import re
from datetime import date
from app.models import TenderContext, ReviewStatus, REQUIRED_FIELDS, GROUPS

# path -> (type, accepted labels). Rule-based reference extractor; the production design replaces
# this with an LLM using the same TenderContext schema and the same validation below.
FIELDS = {
    "metadata.tender_name": ("str", ["tender name", "project name", "project", "tender", "rfp"]),
    "metadata.category": ("str", ["category"]),
    "metadata.annual_spend": ("float", ["annual spend", "estimated annual spend"]),
    "metadata.expected_supplier_count": ("int", ["expected suppliers", "expected supplier count"]),
    "metadata.item_count": ("int", ["item count", "number of items"]),
    "metadata.currency": ("currency", ["currency"]),
    "metadata.contract_duration": ("str", ["contract duration", "duration"]),
    "metadata.summary": ("str", ["summary"]),
    "metadata.notes": ("str", ["notes", "note"]),
    "timeline.rfp_issue_date": ("date", ["rfp issue date", "issue date"]),
    "timeline.question_deadline": ("date", ["question deadline", "clarification deadline"]),
    "timeline.proposal_deadline": ("date", ["proposal deadline", "submission deadline", "bid deadline", "deadline"]),
    "timeline.award_date": ("date", ["award date"]),
    "timeline.contract_start_date": ("date", ["contract start date", "contract start"]),
    "geography.regions": ("list", ["regions", "region"]),
    "geography.countries": ("list", ["countries", "country"]),
    "geography.market_coverage_notes": ("str", ["market coverage", "market coverage notes"]),
    "configuration.strategic_inputs": ("str", ["strategic inputs"]),
    "configuration.customisation": ("str", ["customisation", "customization"]),
    "configuration.bid_sheet_defaults": ("str", ["bid sheet defaults"]),
    "configuration.supplier_scope": ("str", ["supplier scope"]),
}
BLOCKING = ("Conflicting", "Invalid", "Dates out of order", "Item count")


def _parse(kind, raw):
    if kind == "str":
        return raw
    if kind == "int":
        if not re.fullmatch(r"\d[\d,]*", raw):
            raise ValueError
        return int(raw.replace(",", ""))
    if kind == "float":
        if not re.fullmatch(r"\d[\d,]*(\.\d+)?", raw):
            raise ValueError
        return float(raw.replace(",", ""))
    if kind == "date":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
            raise ValueError
        date.fromisoformat(raw)
        return raw
    if kind == "currency":
        if not re.fullmatch(r"[A-Z]{3}", raw):
            raise ValueError
        return raw
    if kind == "list":
        return [p.strip() for p in re.split(r"[;,/]", raw) if p.strip()]


def assess(ctx: TenderContext, minimum_confidence: float = .85, extra_warnings=None, recompute_confidence=True) -> TenderContext:
    """Recompute warnings and status from the current content. Never sets 'approved'."""
    warnings = list(extra_warnings or [])
    missing = ctx.missing_required()
    if missing:
        warnings.append("Missing or unusable required fields: " + ", ".join(missing))
    problems = ctx.timeline.order_problems()
    if problems:
        warnings.append("Dates out of order: " + "; ".join(problems))
    n, listed = ctx.metadata.item_count, len(ctx.requested_items)
    if n is not None and listed and n != listed:
        warnings.append(f"Item count ({n}) differs from listed items ({listed}).")
    no_evidence = [p for p in ctx.populated() if not ctx.evidence.get(p)]
    if no_evidence:
        warnings.append("No source evidence for: " + ", ".join(no_evidence))
    low = [p for p in ctx.populated() if ctx.field_confidence.get(p, 1.0) < minimum_confidence]
    if low:
        warnings.append("Low-confidence fields: " + ", ".join(low))
    if recompute_confidence:  # rule-based path: share of required fields found; model path keeps the model's own value
        ctx.confidence = round((len(REQUIRED_FIELDS) - len(missing)) / len(REQUIRED_FIELDS), 4)
    if ctx.confidence < minimum_confidence:
        warnings.append("Below confidence threshold; buyer review required.")
    ok = not missing and not no_evidence and not low and ctx.confidence >= minimum_confidence \
        and not any(w.startswith(BLOCKING) for w in warnings)
    ctx.warnings = warnings
    ctx.review_status = ReviewStatus.auto_accepted if ok else ReviewStatus.needs_review
    return ctx


def extract_tender_context(document_text: str, minimum_confidence: float = .85) -> TenderContext:
    """Every value keeps its source line as evidence. Missing, invalid or conflicting values are
    never filled in: they go to human review."""
    groups = {g: {} for g in GROUPS}
    evidence, conf, warnings = {}, {}, []
    for path, (kind, labels) in FIELDS.items():
        pattern = r"(?im)^\s*(?:" + "|".join(re.escape(l) for l in labels) + r")\s*:\s*(.+?)\s*$"
        hits = list(re.finditer(pattern, document_text))
        if not hits:
            continue
        evidence[path] = " | ".join(dict.fromkeys(m.group(0).strip() for m in hits))
        raws = list(dict.fromkeys(m.group(1).strip() for m in hits))
        if len({r.lower() for r in raws}) > 1:
            warnings.append(f"Conflicting values for {path}: {', '.join(raws)}; buyer decision required.")
            continue
        try:
            value = _parse(kind, raws[0])
        except ValueError:
            warnings.append(f"Invalid {kind} for {path}: {raws[0]}.")
            continue
        g, k = path.split(".")
        groups[g][k] = value
        conf[path] = 1.0
    items = [i.strip() for i in re.findall(r"(?im)^\s*(?:item|material)\s*:\s*(.+)$", document_text)]
    if items:
        evidence["requested_items"] = " | ".join(f"Item: {i}" for i in items)
        conf["requested_items"] = 1.0
    ctx = TenderContext(**groups, requested_items=items, evidence=evidence, field_confidence=conf)
    return assess(ctx, minimum_confidence, warnings)


def validate_llm_output(payload: dict, minimum_confidence: float = .85) -> TenderContext:
    """Validate untrusted structured model output. Schema, format, number-range and contradictory-date
    failures raise ValidationError (the API returns 422). The model can never approve itself:
    whatever status it sends is replaced by our own checks."""
    ctx = TenderContext.model_validate(payload, context={"strict_dates": True})
    return assess(ctx, minimum_confidence, list(ctx.warnings), recompute_confidence=False)

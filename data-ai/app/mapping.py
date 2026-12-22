import re
from collections import defaultdict
from difflib import SequenceMatcher
from app.models import ReviewStatus

# One alias dictionary per file type the case study asks us to map.
PROFILES = {
    "bid": {   # supplier response sheets (Modules 6)
        "aliases": {
            "supplier_name": ["supplier", "vendor", "company", "vendor name", "supplier name"],
            "item_id": ["item", "material", "sku", "material code", "product code", "item id"],
            "unit_price": ["price", "unit cost", "unit price", "rate", "cost per unit"],
            "offered_quantity": ["quantity", "qty", "qty offered", "offered quantity", "available qty"],
            "currency": ["currency", "curr", "currency code"]},
        "required": ["supplier_name", "item_id", "unit_price", "offered_quantity"]},
    "requirements": {   # requirements file: items, specifications, units, quantities, baseline prices (Module 3)
        "aliases": {
            "item_id": ["item", "item id", "material", "material code", "sku", "product code"],
            "item_description": ["description", "item description", "material description", "product"],
            "specification": ["spec", "specs", "specification", "specifications"],
            "unit": ["unit", "uom", "unit of measure"],
            "requested_quantity": ["quantity", "qty", "requested quantity", "required quantity", "volume"],
            "baseline_price": ["baseline", "baseline price", "current price", "reference price"]},
        "required": ["item_id", "unit", "requested_quantity", "baseline_price"]},
    "award": {   # award allocation file (Module 9)
        "aliases": {
            "item_id": ["item", "item id", "material", "material code", "sku"],
            "supplier_name": ["supplier", "vendor", "company", "vendor name", "supplier name"],
            "quantity": ["quantity", "qty", "awarded quantity", "allocated qty", "allocation"],
            "price": ["price", "unit price", "awarded price", "unit cost", "rate"]},
        "required": ["item_id", "supplier_name", "quantity", "price"]},
}
ALIASES = PROFILES["bid"]["aliases"]   # kept for backward compatibility
REQUIRED = PROFILES["bid"]["required"]
SUGGEST_FLOOR = .60  # below this the column is left unmapped


def norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def suggest_column_mapping(columns, minimum_confidence=.90, profile="bid"):
    """Exact alias match: preselected. Score >= minimum_confidence: preselected, buyer confirms.
    SUGGEST_FLOOR..minimum_confidence: suggestion only, buyer must choose. Below: unmapped."""
    aliases_by_field = PROFILES[profile]["aliases"]
    results = []
    for source in columns:
        best_field, best, exact = None, 0.0, False
        for field, aliases in aliases_by_field.items():
            for alias in aliases:
                if norm(source) == norm(alias):
                    score, is_exact = 1.0, True
                else:
                    score, is_exact = SequenceMatcher(None, norm(source), norm(alias)).ratio(), False
                if score > best:
                    best_field, best, exact = field, score, is_exact
        accepted = best >= minimum_confidence
        if exact:
            why = "Exact alias match"
        elif accepted:
            why = "Close fuzzy match to a known alias; buyer confirms"
        elif best >= SUGGEST_FLOOR:
            why = "Uncertain mapping; buyer must choose"
        else:
            why = "No reliable match; kept as unmapped column"
        results.append({"source_column": source,
                        "canonical_field": best_field if best >= SUGGEST_FLOOR else None,
                        "confidence": round(best, 4),
                        "review_status": ReviewStatus.auto_accepted if accepted else ReviewStatus.needs_review,
                        "rationale": why})
    return results


def check_mapping(results, profile="bid"):
    """Whole-sheet checks: duplicate target columns and missing required canonical columns."""
    targets = defaultdict(list)
    for r in results:
        if r["canonical_field"]:
            targets[r["canonical_field"]].append(r)
    duplicates = {f: [r["source_column"] for r in rs] for f, rs in targets.items() if len(rs) > 1}
    for f, cols in duplicates.items():
        for r in targets[f]:
            r["review_status"] = ReviewStatus.needs_review
            r["rationale"] = f"Several columns map to {f}: {', '.join(cols)}; buyer must pick one"
    missing = [f for f in PROFILES[profile]["required"] if f not in targets]
    return {"profile": profile, "missing_required": missing, "duplicate_targets": duplicates,
            "ready": not missing and not duplicates and all(
                r["review_status"] == ReviewStatus.auto_accepted for r in results if r["canonical_field"])}

import re
import unicodedata
from difflib import SequenceMatcher
from app.models import ReviewStatus

SUFFIX = {"limited", "ltd", "gmbh", "inc", "corp", "corporation", "llc", "plc", "ag", "aps", "sa",
          "bv", "nv", "se", "sas", "srl", "spa", "co", "company", "pte", "pty", "oy", "ab", "as"}


def clean(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\ba\s*/\s*s\b", " ", s)          # Danish A/S
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(t for t in s.split() if t not in SUFFIX)


def match_supplier(input_name, registry, minimum_confidence=.95, minimum_margin=.05):
    """Rank registry names. Auto-link only when the best score clears the threshold AND beats the
    runner-up by the margin; otherwise the buyer decides. Always returns ranked candidates + reasons."""
    q = clean(input_name)
    ranked = sorted([(name, SequenceMatcher(None, q, clean(name)).ratio()) for name in registry],
                    key=lambda x: x[1], reverse=True)
    best_name, best = ranked[0]
    margin = best - ranked[1][1] if len(ranked) > 1 else 1.0
    reasons = []
    if best >= minimum_confidence:
        reasons.append(f"Best score {best:.2f} meets threshold {minimum_confidence:.2f}")
    else:
        reasons.append(f"Best score {best:.2f} is below threshold {minimum_confidence:.2f}")
    if margin < minimum_margin:
        reasons.append(f"Runner-up is within {minimum_margin:.2f} (margin {margin:.2f}); candidates are ambiguous")
    auto = best >= minimum_confidence and margin >= minimum_margin
    return {"input_name": input_name, "candidate": best_name if best >= .60 else None,
            "confidence": round(best, 4), "margin": round(margin, 4),
            "review_status": ReviewStatus.auto_accepted if auto else ReviewStatus.needs_review,
            "reasons": reasons,
            "alternatives": [{"name": n, "confidence": round(s, 4)} for n, s in ranked[:3]]}

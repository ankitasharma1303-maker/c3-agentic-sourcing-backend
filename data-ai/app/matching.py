import re
from difflib import SequenceMatcher
from app.models import ReviewStatus

SUFFIX={"limited","ltd","gmbh","inc","corp","corporation","llc","plc"}
def clean(name):
    return " ".join(t for t in re.sub(r"[^a-z0-9 ]+"," ",name.lower()).split() if t not in SUFFIX)

def match_supplier(input_name, registry, minimum_confidence=.90):
    q=clean(input_name)
    ranked=sorted([(name,SequenceMatcher(None,q,clean(name)).ratio()) for name in registry],key=lambda x:x[1],reverse=True)
    best_name,best=ranked[0]
    ambiguous=len(ranked)>1 and best-ranked[1][1]<.05
    status=ReviewStatus.approved if best>=minimum_confidence and not ambiguous else ReviewStatus.needs_review
    return {"input_name":input_name,"candidate":best_name if best>=.60 else None,
      "confidence":round(best,4),"review_status":status,
      "alternatives":[{"name":n,"confidence":round(s,4)} for n,s in ranked[:3]]}

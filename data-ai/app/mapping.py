import re
from difflib import SequenceMatcher
from app.models import ReviewStatus

ALIASES={
 "supplier_name":["supplier","vendor","company","vendor name","supplier name"],
 "item_id":["item","material","sku","material code","product code","item id"],
 "unit_price":["price","unit cost","unit price","rate","cost per unit"],
 "offered_quantity":["quantity","qty","qty offered","offered quantity","available qty"],
 "currency":["currency","curr","currency code"],
}
def norm(s): return re.sub(r"[^a-z0-9]+"," ",s.lower()).strip()

def suggest_column_mapping(columns, minimum_confidence=.80):
    results=[]
    for source in columns:
        best_field,best= None,0.0
        for field,aliases in ALIASES.items():
            for alias in aliases:
                score=SequenceMatcher(None,norm(source),norm(alias)).ratio()
                if norm(source)==norm(alias): score=1.0
                if score>best: best_field,best=field,score
        accepted=best>=minimum_confidence
        results.append({"source_column":source,"canonical_field":best_field if best>=.55 else None,
          "confidence":round(best,4),"review_status":ReviewStatus.approved if accepted else ReviewStatus.needs_review,
          "rationale":"Alias match" if accepted else "Uncertain mapping; buyer confirmation required"})
    return results

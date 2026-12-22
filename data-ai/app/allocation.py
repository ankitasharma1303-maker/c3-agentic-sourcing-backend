"""Reference calculation for the case-study sample exercise (best-price allocation).
Deterministic, uses Decimal, and is NOT part of the Data & AI module: it shows that savings and
spend are computed by code, never by the LLM. A hard supplier-share cap would need a constrained
optimiser; here concentration above the limit is only flagged, as in the case study."""
from decimal import Decimal, ROUND_HALF_UP

D = Decimal
CENT = D("0.01")


def allocate(bids, requested, baseline, fx_to_eur, concentration_limit=D("0.40")):
    """bids: dicts {supplier,item,price,qty,currency}. requested/baseline: {item: value}.
    fx_to_eur: {currency: units of that currency per 1 EUR} (EUR itself is implicit)."""
    def eur(price, cur):
        return D(str(price)) if cur == "EUR" else D(str(price)) / D(str(fx_to_eur[cur]))
    lines, spend = [], {}
    split_items = []
    for item, need in requested.items():
        offers = sorted([b for b in bids if b["item"] == item], key=lambda b: (eur(b["price"], b["currency"]), b["supplier"]))
        left, awarded_to = D(need), 0
        for b in offers:
            take = min(left, D(b["qty"]))
            if take <= 0:
                continue
            unit = eur(b["price"], b["currency"])
            amount = take * unit
            lines.append({"item": item, "supplier": b["supplier"], "qty": int(take), "unit_price_eur": unit,
                          "spend_eur": amount.quantize(CENT, ROUND_HALF_UP), "original_price": b["price"], "original_currency": b["currency"]})
            spend[b["supplier"]] = spend.get(b["supplier"], D(0)) + amount
            left -= take
            awarded_to += 1
        if awarded_to > 1:
            split_items.append(item)
        if left > 0:
            lines.append({"item": item, "supplier": None, "qty": int(left), "unit_price_eur": None, "spend_eur": D(0), "note": "coverage gap"})
    awarded = sum(spend.values(), D(0))
    base = sum(D(str(baseline[i])) * D(requested[i]) for i in requested)
    shares = {s: (v / awarded) for s, v in spend.items()} if awarded else {}
    return {"lines": lines, "awarded_spend_eur": awarded.quantize(CENT, ROUND_HALF_UP),
            "baseline_spend_eur": base.quantize(CENT, ROUND_HALF_UP),
            "savings_eur": (base - awarded).quantize(CENT, ROUND_HALF_UP),
            "savings_pct": ((base - awarded) / base * 100).quantize(CENT, ROUND_HALF_UP),
            "supplier_share": {s: round(float(v), 4) for s, v in shares.items()},
            "concentration_flags": [s for s, v in shares.items() if v > concentration_limit],
            "split_items": split_items}

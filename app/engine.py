from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Tuple
from .schemas import ScenarioRequest, ScenarioType, ScenarioResponse, AllocationLine

CENT = Decimal("0.01")
SIX = Decimal("0.000001")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fx_to_reporting(amount: Decimal, currency: str, rates: Dict[str, Decimal],
                    reporting_currency: str) -> Decimal:
    # Rates are defined as units of reporting currency per one unit of source currency.
    if currency not in rates:
        raise ValueError(f"Missing FX rate for {currency}")
    return amount * rates[currency] / rates[reporting_currency]


def _effective_cost(bid, req: ScenarioRequest) -> Decimal:
    price = fx_to_reporting(bid.unit_price, bid.currency, req.fx_rates, req.reporting_currency)
    if req.scenario == ScenarioType.lowest_tco:
        extras = bid.logistics_per_unit + bid.duties_per_unit + bid.working_capital_per_unit
        return price + fx_to_reporting(extras, bid.currency, req.fx_rates, req.reporting_currency)
    return price


def _rank_key(bid, req: ScenarioRequest):
    cost = _effective_cost(bid, req)
    if req.scenario == ScenarioType.sustainable:
        # Price and ESG are normalised within each item in _ranked_bids.
        return cost, -bid.esg_score, bid.supplier_id
    return cost, bid.supplier_id


def _ranked_bids(item_id: str, req: ScenarioRequest):
    candidates = [b for b in req.bids if b.item_id == item_id]
    if req.scenario == ScenarioType.incumbent_only:
        candidates = [b for b in candidates if b.incumbent]
    if req.scenario == ScenarioType.custom_mix:
        candidates = [b for b in candidates if req.custom_mix.get(b.supplier_id, Decimal("0")) > 0]
    if req.scenario == ScenarioType.sustainable and candidates:
        costs = [_effective_cost(b, req) for b in candidates]
        low, high = min(costs), max(costs)
        def score(b):
            cost = _effective_cost(b, req)
            price_score = Decimal("100") if high == low else (high - cost) * 100 / (high - low)
            w = req.sustainable_weights
            return -(w["price"] * price_score + w["esg"] * b.esg_score), b.supplier_id
        return sorted(candidates, key=score)
    return sorted(candidates, key=lambda b: _rank_key(b, req))


def _provisional_total(req: ScenarioRequest) -> Decimal:
    total = Decimal("0")
    for item in req.items:
        ranked = sorted([b for b in req.bids if b.item_id == item.item_id],
                        key=lambda b: _effective_cost(b, req))
        remaining = item.requested_quantity
        for b in ranked:
            q = min(remaining, b.offered_quantity)
            total += q * _effective_cost(b, req)
            remaining -= q
            if remaining <= 0:
                break
    return total


def calculate_scenario(req: ScenarioRequest) -> ScenarioResponse:
    allocation: List[AllocationLine] = []
    gaps: Dict[str, Decimal] = {}
    warnings: List[str] = []
    explanation: List[str] = []
    supplier_spend = defaultdict(Decimal)
    item_suppliers = defaultdict(set)

    cap_budget = None
    if req.supplier_cap is not None:
        cap_budget = _provisional_total(req) * req.supplier_cap
        warnings.append(
            f"Supplier cap {req.supplier_cap:.0%} applied as a spend budget of "
            f"{money(cap_budget)} {req.reporting_currency} per supplier. This is a transparent "
            "greedy heuristic, not a global mixed-integer optimisation."
        )

    for item in req.items:
        ranked = _ranked_bids(item.item_id, req)
        remaining = item.requested_quantity
        if not ranked:
            gaps[item.item_id] = remaining
            continue

        # Custom mix: target shares are translated into target quantity per item.
        if req.scenario == ScenarioType.custom_mix:
            ranked = sorted(ranked, key=lambda b: (b.supplier_id not in req.custom_mix, _effective_cost(b, req)))

        for bid in ranked:
            if remaining <= 0:
                break
            if req.scenario == ScenarioType.custom_mix:
                target_share = req.custom_mix.get(bid.supplier_id, Decimal("0"))
                already_for_item = sum(
                    (line.awarded_quantity for line in allocation
                     if line.item_id == item.item_id and line.supplier_id == bid.supplier_id),
                    Decimal("0")
                )
                target_qty = item.requested_quantity * target_share
                available = max(Decimal("0"), target_qty - already_for_item)
                if available <= 0:
                    continue
            else:
                available = bid.offered_quantity

            quantity = min(remaining, bid.offered_quantity, available)
            if quantity <= 0:
                continue
            unit_cost = _effective_cost(bid, req)
            if cap_budget is not None:
                room = max(Decimal("0"), cap_budget - supplier_spend[bid.supplier_id])
                if unit_cost > 0:
                    quantity = min(quantity, room / unit_cost)
                if quantity <= 0:
                    continue

            source_price_reporting = fx_to_reporting(
                bid.unit_price, bid.currency, req.fx_rates, req.reporting_currency
            )
            extended = quantity * unit_cost
            allocation.append(AllocationLine(
                item_id=item.item_id,
                supplier_id=bid.supplier_id,
                supplier_name=bid.supplier_name,
                awarded_quantity=quantity,
                unit_price_reporting_currency=money(source_price_reporting),
                extended_cost=money(extended),
                source_currency=bid.currency,
                source_unit_price=bid.unit_price
            ))
            supplier_spend[bid.supplier_id] += extended
            item_suppliers[item.item_id].add(bid.supplier_id)
            remaining -= quantity

        if remaining > 0:
            gaps[item.item_id] = remaining

    baseline = sum(
        (i.requested_quantity * fx_to_reporting(i.baseline_price, i.currency,
                                                req.fx_rates, req.reporting_currency)
         for i in req.items), Decimal("0")
    )
    awarded = sum((line.extended_cost for line in allocation), Decimal("0"))
    # Sum rounded line costs is the reported awarded spend; retain stable cent precision.
    awarded = sum((line.extended_cost for line in allocation), Decimal("0"))
    savings = money(baseline - awarded)
    savings_pct = (savings * 100 / baseline).quantize(SIX, rounding=ROUND_HALF_UP) if baseline else Decimal("0")
    total = sum(supplier_spend.values(), Decimal("0"))
    shares = {
        supplier: (spend / total).quantize(SIX, rounding=ROUND_HALF_UP) if total else Decimal("0")
        for supplier, spend in supplier_spend.items()
    }
    risks = sorted([s for s, share in shares.items() if share > Decimal("0.40")])
    hhi = sum((share * share for share in shares.values()), Decimal("0"))
    split_items = sorted([item for item, suppliers in item_suppliers.items() if len(suppliers) > 1])

    explanation.append("All financial calculations are deterministic and use Decimal arithmetic.")
    explanation.append("Bid and baseline currencies are converted to the reporting currency using the supplied FX table.")
    explanation.append("Awarded quantities are bounded by requested item quantity and each supplier's offered quantity.")
    if req.scenario == ScenarioType.incumbent_only:
        explanation.append("Only bids marked incumbent=True were eligible.")
    elif req.scenario == ScenarioType.custom_mix:
        explanation.append("Supplier target shares were applied per item; unfilled targets remain visible as coverage gaps.")
    elif req.scenario == ScenarioType.lowest_tco:
        explanation.append("Ranking includes unit price, logistics, duties and working-capital cost.")
    elif req.scenario == ScenarioType.sustainable:
        explanation.append("Ranking uses the configured weighted price/ESG score.")
    else:
        explanation.append("Bids were ranked by converted unit price, then supplier ID for deterministic tie-breaking.")
    if gaps:
        warnings.append("Some requested quantities could not be covered; review coverage_gaps before approval.")
    if risks:
        warnings.append("One or more suppliers exceed the 40% spend concentration threshold.")
    return ScenarioResponse(
        scenario=req.scenario,
        reporting_currency=req.reporting_currency,
        allocation=allocation,
        baseline_spend=money(baseline),
        awarded_spend=money(awarded),
        savings=savings,
        savings_percent=savings_pct,
        supplier_spend={k: money(v) for k, v in supplier_spend.items()},
        supplier_share=shares,
        split_items=split_items,
        concentration_risk_suppliers=risks,
        concentration_index=hhi.quantize(SIX, rounding=ROUND_HALF_UP),
        coverage_gaps=gaps,
        warnings=warnings,
        explanation=explanation
    )

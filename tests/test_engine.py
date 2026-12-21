from decimal import Decimal
from app.schemas import ScenarioRequest
from app.engine import calculate_scenario


def sample():
    import json
    from pathlib import Path
    return ScenarioRequest.model_validate(json.loads(Path("data/sample_case.json").read_text()))


def test_sample_best_price_allocation_and_savings():
    result = calculate_scenario(sample())
    assert result.baseline_spend == Decimal("1010000.00")
    assert result.awarded_spend == Decimal("912391.42")
    assert result.savings == Decimal("97608.58")
    assert result.coverage_gaps == {}
    assert len(result.allocation) == 3


def test_partial_bid_is_split_without_exceeding_capacity():
    result = calculate_scenario(sample())
    item1 = [x for x in result.allocation if x.item_id == "ITEM-1"]
    assert sum(x.awarded_quantity for x in item1) == Decimal("1000000")
    by_supplier = {x.supplier_id: x.awarded_quantity for x in item1}
    assert by_supplier["SUP-B"] == Decimal("600000")
    assert by_supplier["SUP-C"] == Decimal("400000")


def test_supplier_cap_reports_gap_instead_of_breaking_cap():
    req = sample()
    req.supplier_cap = Decimal("0.40")
    result = calculate_scenario(req)
    assert result.coverage_gaps
    assert all(v <= Decimal("0.400001") for v in result.supplier_share.values())


def test_incumbent_only_filters_non_incumbent_bids():
    req = sample()
    for bid in req.bids:
        bid.incumbent = bid.supplier_id == "SUP-A"
    req.scenario = "incumbent_only"
    result = calculate_scenario(req)
    assert {x.supplier_id for x in result.allocation} == {"SUP-A"}


def test_lowest_tco_includes_additional_costs():
    req = sample()
    req.scenario = "lowest_tco"
    req.bids[1].logistics_per_unit = Decimal("0.10")
    result = calculate_scenario(req)
    item1_supplier = next(x.supplier_id for x in result.allocation if x.item_id == "ITEM-1")
    assert item1_supplier != "SUP-B"


def test_sustainable_scenario_returns_explanation():
    req = sample()
    req.scenario = "sustainable"
    for bid in req.bids:
        bid.esg_score = Decimal("90") if bid.supplier_id == "SUP-A" else Decimal("50")
    result = calculate_scenario(req)
    assert any("weighted price/ESG" in x for x in result.explanation)


def test_custom_mix_respects_supplier_target_quantity():
    req = sample()
    req.scenario = "custom_mix"
    req.custom_mix = {"SUP-A": Decimal("0.5"), "SUP-B": Decimal("0.5")}
    result = calculate_scenario(req)
    item1 = [x for x in result.allocation if x.item_id == "ITEM-1"]
    qty = {x.supplier_id: x.awarded_quantity for x in item1}
    assert qty["SUP-A"] == Decimal("500000")
    assert qty["SUP-B"] == Decimal("500000")

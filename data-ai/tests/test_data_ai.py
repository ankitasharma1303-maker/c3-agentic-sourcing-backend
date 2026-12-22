import json
from decimal import Decimal
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.extraction import extract_tender_context, validate_llm_output
from app.mapping import suggest_column_mapping, check_mapping
from app.matching import match_supplier, clean
from app.evaluation import evaluate_field
from app.allocation import allocate
from app.models import ReviewStatus
from pydantic import ValidationError

client = TestClient(app, raise_server_exceptions=False)
GOOD = "Project: Glass RFP\nCategory: Packaging\nRegion: Germany\nCurrency: EUR\nDeadline: 2027-02-15"
DATA = Path(__file__).parent.parent / "data"


# ---- tender extraction
def test_extraction_complete_is_auto_accepted_not_approved():
    x = extract_tender_context(GOOD, .8)
    assert x.project_name == "Glass RFP" and x.currency == "EUR"
    assert x.review_status == ReviewStatus.auto_accepted and "currency" in x.evidence

def test_sample_tender_file_parses_with_real_newlines():
    x = extract_tender_context((DATA / "sample_tender.txt").read_text())
    assert x.confidence == 1.0 and x.requested_items == ["330ml glass bottle", "500ml glass bottle"]

def test_missing_fields_need_review():
    assert extract_tender_context("Project: Test", .9).review_status == ReviewStatus.needs_review

def test_impossible_date_is_rejected_to_review():
    x = extract_tender_context(GOOD.replace("2027-02-15", "2027-99-99"))
    assert x.submission_deadline is None and x.review_status == ReviewStatus.needs_review
    assert any("Invalid date" in w for w in x.warnings)

def test_conflicting_values_are_not_silently_chosen():
    x = extract_tender_context(GOOD + "\nCurrency: USD")
    assert x.currency is None and x.review_status == ReviewStatus.needs_review
    assert "EUR" in x.evidence["currency"] and "USD" in x.evidence["currency"]


# ---- LLM output validation
def test_llm_cannot_approve_itself():
    r = validate_llm_output({"project_name": "x", "category": "c", "region": "r", "currency": "EUR",
        "submission_deadline": "2027-01-01", "confidence": .99, "review_status": "approved",
        "evidence": {"project_name": "Project: x", "category": "c", "region": "r", "currency": "EUR", "submission_deadline": "d"}})
    assert r.review_status == ReviewStatus.auto_accepted  # never 'approved'

def test_llm_values_without_evidence_need_review():
    r = validate_llm_output({"project_name": "x", "confidence": .99})
    assert r.review_status == ReviewStatus.needs_review and any("evidence" in w for w in r.warnings)

@pytest.mark.parametrize("bad", [{"currency": "euros"}, {"submission_deadline": "not a date"},
                                 {"submission_deadline": "2027-13-40"}, {"unknown_field": 1}, {"confidence": 7}])
def test_llm_invalid_output_fails_safely(bad):
    with pytest.raises(ValidationError):
        validate_llm_output(bad)

def test_api_invalid_llm_output_returns_consistent_error():
    r = client.post("/api/v1/tender/validate-llm-output", json={"currency": "euros"})
    assert r.status_code == 422
    e = r.json()["error"]
    assert e["code"] == "invalid_llm_output" and e["details"][0]["field"] == "currency"


# ---- column mapping
def test_mapping_known_headers():
    x = suggest_column_mapping(["Vendor", "Material Code", "Unit Cost"])
    assert [a["canonical_field"] for a in x] == ["supplier_name", "item_id", "unit_price"]
    assert all(a["review_status"] == ReviewStatus.auto_accepted for a in x)

def test_mapping_unknown_column_is_kept_unmapped():
    x = suggest_column_mapping(["Lead Time"])[0]
    assert x["canonical_field"] is None and x["review_status"] == ReviewStatus.needs_review

def test_mapping_fuzzy_match_needs_confirmation():
    x = suggest_column_mapping(["Total Price"])[0]
    assert x["review_status"] == ReviewStatus.needs_review

def test_duplicate_targets_and_missing_required_are_reported():
    m = suggest_column_mapping(["Price", "Unit Price", "Vendor"])
    c = check_mapping(m)
    assert "unit_price" in c["duplicate_targets"] and "item_id" in c["missing_required"] and not c["ready"]

def test_mapping_complete_sheet_is_ready():
    m = suggest_column_mapping(["Vendor", "Material Code", "Unit Cost", "Qty Offered", "Curr"])
    assert check_mapping(m)["ready"]


# ---- supplier matching
def test_supplier_typo_matches_with_reasons():
    x = match_supplier("Acme Packagin GmbH", ["ACME Packaging GmbH", "Northstar Containers Ltd"], .9)
    assert x["candidate"] == "ACME Packaging GmbH" and x["reasons"]

def test_default_threshold_is_conservative():
    x = match_supplier("Acme Packagin GmbH", ["ACME Packaging GmbH", "Northstar Containers Ltd"])
    assert x["confidence"] >= .95 and x["review_status"] == ReviewStatus.auto_accepted

def test_ambiguous_candidates_go_to_review():
    x = match_supplier("Acme Packaging", ["ACME Packaging GmbH", "Acme Packaging Ltd", "Northstar Containers Ltd"])
    assert x["review_status"] == ReviewStatus.needs_review and len(x["alternatives"]) == 3

def test_unrelated_name_has_no_candidate():
    x = match_supplier("Zeta Logistics", ["ACME Packaging GmbH"])
    assert x["candidate"] is None and x["review_status"] == ReviewStatus.needs_review

def test_normalization_suffixes_and_accents():
    assert clean("Müller GmbH") == clean("Muller") == "muller"
    assert clean("Siemens AG") == "siemens" and clean("Novo Nordisk A/S") == "novo nordisk"


# ---- evaluation
def test_evaluation_accuracy_and_real_metrics():
    x = evaluate_field([{"value": "EUR"}, {"value": "USD"}], [{"value": "EUR"}, {"value": "GBP"}])
    assert x["exact_match_accuracy"] == .5 and x["precision_macro"] == .5 and x["recall_macro"] == .5

def test_evaluation_counts_abstentions_separately():
    x = evaluate_field([{"value": "EUR"}, {"value": None}], [{"value": "EUR"}, {"value": "GBP"}])
    assert x["abstention_rate"] == .5 and x["accuracy_when_answered"] == 1.0

def test_evaluation_errors():
    with pytest.raises(ValueError): evaluate_field([], [])
    with pytest.raises(ValueError): evaluate_field([{"value": 1}], [])

def test_golden_examples_file_runs_through_the_system():
    gold = json.loads((DATA / "evaluation_examples.json").read_text())
    preds = [{"value": r["canonical_field"]} for r in suggest_column_mapping([c["source"] for c in gold["column_mapping"]])]
    truth = [{"value": c["expected"]} for c in gold["column_mapping"]]
    assert evaluate_field(preds, truth)["exact_match_accuracy"] == 1.0
    for s in gold["supplier_matching"]:
        assert match_supplier(s["input"], [s["expected"], "Other Co Ltd"])["candidate"] == s["expected"]


# ---- API contract + error handling
def test_api_health_and_map():
    assert client.get("/health").status_code == 200
    body = client.post("/api/v1/columns/map", json={"columns": ["Vendor"]}).json()
    assert body["mappings"][0]["canonical_field"] == "supplier_name" and "missing_required" in body

def test_api_extract_and_match():
    assert client.post("/api/v1/tender/extract", json={"document_text": GOOD}).json()["review_status"] == "auto_accepted"
    r = client.post("/api/v1/suppliers/match", json={"supplier_name": "Acme Packagin GmbH", "registry": ["ACME Packaging GmbH"]})
    assert r.status_code == 200 and r.json()["candidate"] == "ACME Packaging GmbH"

def test_api_evaluation():
    x = client.post("/api/v1/evaluation/field", json={"predictions": [{"value": "EUR"}, {"value": "USD"}],
        "ground_truth": [{"value": "EUR"}, {"value": "GBP"}]}).json()
    assert x["exact_match_accuracy"] == .5

@pytest.mark.parametrize("path,body", [("/api/v1/tender/extract", {}), ("/api/v1/columns/map", {"columns": []}),
                                       ("/api/v1/suppliers/match", {"supplier_name": "x", "registry": []})])
def test_api_bad_requests_use_one_error_shape(path, body):
    r = client.post(path, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"

def test_api_empty_evaluation_set_is_400():
    r = client.post("/api/v1/evaluation/field", json={"predictions": [], "ground_truth": []})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_evaluation_set"


# ---- reference allocation (case-study sample data)
def test_sample_allocation_matches_design_document():
    bids = [dict(supplier="Supplier A", item="Item 1", price="0.52", qty=1_000_000, currency="EUR"),
            dict(supplier="Supplier B", item="Item 1", price="0.49", qty=600_000, currency="EUR"),
            dict(supplier="Supplier C", item="Item 1", price="3.70", qty=1_000_000, currency="DKK"),
            dict(supplier="Supplier A", item="Item 2", price="1.10", qty=400_000, currency="EUR"),
            dict(supplier="Supplier B", item="Item 2", price="1.05", qty=400_000, currency="EUR")]
    r = allocate(bids, {"Item 1": 1_000_000, "Item 2": 400_000}, {"Item 1": "0.55", "Item 2": "1.15"}, {"DKK": "7.46"})
    assert r["baseline_spend_eur"] == Decimal("1010000.00")
    assert r["awarded_spend_eur"] == Decimal("912391.42")
    assert r["savings_eur"] == Decimal("97608.58") and r["savings_pct"] == Decimal("9.66")
    assert r["concentration_flags"] == ["Supplier B"] and r["split_items"] == ["Item 1"]
    assert r["supplier_share"]["Supplier B"] == 0.7826

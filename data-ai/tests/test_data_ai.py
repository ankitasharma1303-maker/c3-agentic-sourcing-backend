import json
from decimal import Decimal
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.main import app
from app.extraction import extract_tender_context, validate_llm_output
from app.mapping import suggest_column_mapping, check_mapping
from app.matching import match_supplier, clean, reconcile_suppliers
from app.evaluation import evaluate_field, evaluate_extraction
from app.allocation import allocate
from app.llm_client import extract_with_llm, ScriptedLLM, LLMUnavailable
from app.models import ReviewStatus, TenderContext, REQUIRED_FIELDS
from app.workflow import TenderStore, NotFound, WrongState, UnknownPath, NotReady

client = TestClient(app, raise_server_exceptions=False)
DATA = Path(__file__).parent.parent / "data"
GOOD = "Project: Glass RFP\nCategory: Packaging\nRegion: Germany\nCurrency: EUR\nDeadline: 2027-02-15"
SAMPLE = (DATA / "sample_tender.txt").read_text()


def llm_payload(**over):
    p = {"metadata": {"tender_name": "Glass RFP", "category": "Packaging", "currency": "EUR"},
         "timeline": {"proposal_deadline": "2027-02-15"}, "geography": {"regions": ["Europe"]},
         "evidence": {"metadata.tender_name": "Project: Glass RFP", "metadata.category": "Category: Packaging",
                      "metadata.currency": "Currency: EUR", "timeline.proposal_deadline": "Deadline: 2027-02-15",
                      "geography.regions": "Region: Europe"},
         "confidence": .95}
    p.update(over)
    return p


# ============ tender extraction (Module 2 schema)
def test_extraction_complete_is_auto_accepted_not_approved():
    x = extract_tender_context(GOOD)
    assert x.metadata.tender_name == "Glass RFP" and x.metadata.currency == "EUR"
    assert x.review_status == ReviewStatus.auto_accepted and "metadata.currency" in x.evidence

def test_full_sample_matches_the_golden_labels():
    x = extract_tender_context(SAMPLE)
    r = evaluate_extraction(x.populated(), json.loads((DATA / "sample_tender_expected.json").read_text()))
    assert r["exact_match_accuracy"] == 1.0 and r["unexpected_fields"] == []
    assert x.review_status == ReviewStatus.auto_accepted and x.metadata.annual_spend == 2_400_000

def test_all_four_groups_are_extracted():
    x = extract_tender_context(SAMPLE)
    assert x.timeline.award_date == "2027-03-15" and x.geography.countries == ["Germany", "France", "Poland"]
    assert x.configuration.supplier_scope.startswith("Approved glass") and x.metadata.expected_supplier_count == 12

def test_missing_required_fields_need_review():
    x = extract_tender_context("Project: Test")
    assert x.review_status == ReviewStatus.needs_review and x.confidence == .2
    assert set(x.missing_required()) == set(REQUIRED_FIELDS) - {"metadata.tender_name"}

def test_impossible_date_goes_to_review_not_into_the_data():
    x = extract_tender_context(GOOD.replace("2027-02-15", "2027-99-99"))
    assert x.timeline.proposal_deadline is None and x.review_status == ReviewStatus.needs_review
    assert any("Invalid date" in w for w in x.warnings)

def test_conflicting_values_are_not_silently_chosen():
    x = extract_tender_context(GOOD + "\nCurrency: USD")
    assert x.metadata.currency is None and x.review_status == ReviewStatus.needs_review
    assert "EUR" in x.evidence["metadata.currency"] and "USD" in x.evidence["metadata.currency"]

def test_dates_out_of_order_are_flagged():
    x = extract_tender_context(SAMPLE.replace("Award date: 2027-03-15", "Award date: 2027-01-01"))
    assert x.review_status == ReviewStatus.needs_review and any("out of order" in w for w in x.warnings)

def test_item_count_mismatch_is_flagged():
    x = extract_tender_context(SAMPLE.replace("Item count: 2", "Item count: 5"))
    assert any("Item count" in w for w in x.warnings) and x.review_status == ReviewStatus.needs_review

def test_bad_numbers_and_lowercase_currency_are_rejected():
    x = extract_tender_context(GOOD + "\nAnnual spend: lots\nCurrency: eur")
    assert x.metadata.annual_spend is None and any("Invalid float" in w for w in x.warnings)


# ============ LLM output validation
def test_valid_llm_output_with_evidence_is_auto_accepted():
    r = validate_llm_output(llm_payload(review_status="approved"))
    assert r.review_status == ReviewStatus.auto_accepted   # the model's own 'approved' is ignored

def test_llm_values_without_evidence_need_review():
    r = validate_llm_output(llm_payload(evidence={}))
    assert r.review_status == ReviewStatus.needs_review and any("evidence" in w for w in r.warnings)

def test_low_model_confidence_needs_review():
    assert validate_llm_output(llm_payload(confidence=.4)).review_status == ReviewStatus.needs_review

def test_low_field_confidence_needs_review():
    r = validate_llm_output(llm_payload(field_confidence={"metadata.currency": .3}))
    assert r.review_status == ReviewStatus.needs_review and any("Low-confidence" in w for w in r.warnings)

@pytest.mark.parametrize("bad", [
    {"metadata": {"currency": "euros"}}, {"timeline": {"proposal_deadline": "not a date"}},
    {"timeline": {"proposal_deadline": "2027-13-40"}}, {"unknown_group": {}}, {"confidence": 7},
    {"metadata": {"annual_spend": -5}}, {"metadata": {"item_count": "many"}},
    {"timeline": {"rfp_issue_date": "2027-05-01", "proposal_deadline": "2027-02-15"}}])
def test_llm_invalid_output_fails_safely(bad):
    with pytest.raises(ValidationError):
        validate_llm_output(bad)

def test_api_invalid_llm_output_returns_consistent_error():
    r = client.post("/api/v1/tender/validate-llm-output", json={"metadata": {"currency": "euros"}})
    e = r.json()["error"]
    assert r.status_code == 422 and e["code"] == "invalid_llm_output" and e["details"][0]["field"] == "metadata.currency"

def test_api_contradictory_dates_from_llm_are_422():
    r = client.post("/api/v1/tender/validate-llm-output",
                    json={"timeline": {"rfp_issue_date": "2027-05-01", "proposal_deadline": "2027-02-15"}})
    assert r.status_code == 422 and "out of order" in json.dumps(r.json())


# ============ LLM service wrapper: retries, repair, fallback
import app.llm_client as L

def run(responses, **kw):
    sleeps = []
    llm = ScriptedLLM(responses)
    return extract_with_llm("doc", llm, sleep=sleeps.append, **kw), llm, sleeps

def test_llm_happy_path():
    o, llm, _ = run([json.dumps(llm_payload())])
    assert o.status == "ok" and o.attempts == 1 and o.context.metadata.currency == "EUR" and not o.manual_entry_required

def test_llm_transient_failure_retries_with_backoff():
    o, _, sleeps = run([LLMUnavailable("503"), LLMUnavailable("timeout"), json.dumps(llm_payload())])
    assert o.status == "ok" and o.attempts == 3 and sleeps == [.5, 1.0]

def test_llm_service_down_returns_manual_entry_and_invents_nothing():
    o, _, _ = run([LLMUnavailable("down")] * 3)
    assert o.status == "service_unavailable" and o.context is None and o.manual_entry_required and o.attempts == 3

def test_llm_invalid_json_gets_one_repair_attempt_then_succeeds():
    o, llm, _ = run(["not json at all", json.dumps(llm_payload())])
    assert o.status == "ok" and o.attempts == 2 and "previous answer was rejected" in llm.calls[1]

def test_llm_keeps_failing_validation_goes_to_manual_review_after_one_repair():
    bad = json.dumps({"metadata": {"currency": "euros"}})
    o, llm, _ = run([bad, bad, bad])
    assert o.status == "manual_review" and o.attempts == 2 and o.context is None and len(llm.calls) == 2

def test_llm_non_object_json_is_rejected():
    o, _, _ = run(["[1, 2]", "[1, 2]"])
    assert o.status == "manual_review"

def test_llm_valid_but_unevidenced_output_is_needs_review_not_ok():
    o, _, _ = run([json.dumps(llm_payload(evidence={}))])
    assert o.status == "needs_review" and o.context is not None

def test_llm_outcome_records_model_and_prompt_version():
    o, _, _ = run([json.dumps(llm_payload())])
    assert o.model == "scripted-llm" and o.prompt_version == L.PROMPT_VERSION


# ============ draft -> edit -> approve workflow
def test_workflow_edit_then_approve_creates_immutable_versioned_snapshot():
    s = TenderStore(clock=lambda: "2027-01-01T00:00:00+00:00")
    d = s.create_draft(extract_tender_context("Project: A\nCategory: B\nCurrency: EUR"))
    assert d["context"].review_status == ReviewStatus.needs_review
    with pytest.raises(NotReady) as e:
        s.approve(d["draft_id"], "buyer")
    assert "geography.regions" in str(e.value) and "timeline.proposal_deadline" in str(e.value)
    from app.models import DraftEdit
    s.edit(d["draft_id"], [DraftEdit(path="timeline.proposal_deadline", value="2027-02-15"),
                           DraftEdit(path="geography.regions", value=["Europe"])], "buyer")
    a = s.approve(d["draft_id"], "category.manager")
    assert a["version"] == 1 and len(a["checksum"]) == 64
    snap = s.get_approved(d["draft_id"])
    assert snap["context"]["review_status"] == "approved" and snap["context"]["timeline"]["proposal_deadline"] == "2027-02-15"
    assert "Manual edit by buyer" in snap["context"]["evidence"]["timeline.proposal_deadline"]
    with pytest.raises(WrongState):
        s.edit(d["draft_id"], [DraftEdit(path="metadata.category", value="X")], "buyer")

def test_workflow_new_version_keeps_old_one_unchanged():
    from app.models import DraftEdit
    s = TenderStore()
    d = s.create_draft(extract_tender_context(GOOD))
    s.approve(d["draft_id"], "buyer")
    before = s.get_approved(d["draft_id"], 1)
    s.new_version(d["draft_id"], "buyer")
    s.edit(d["draft_id"], [DraftEdit(path="metadata.category", value="Glass")], "buyer")
    a2 = s.approve(d["draft_id"], "buyer")
    assert a2["version"] == 2 and a2["checksum"] != before["checksum"]
    assert s.get_approved(d["draft_id"], 1) == before                      # old version reproducible
    assert s.get_approved(d["draft_id"])["context"]["metadata"]["category"] == "Glass"
    events = [e["event"] for e in s.view(d["draft_id"])["audit"]]
    assert events == ["draft_created", "approved", "new_version_started", "draft_edited", "approved"]

def test_workflow_invalid_edit_changes_nothing():
    from app.models import DraftEdit
    s = TenderStore()
    d = s.create_draft(extract_tender_context(GOOD))
    with pytest.raises(ValidationError):
        s.edit(d["draft_id"], [DraftEdit(path="metadata.currency", value="euros")], "buyer")
    assert s.view(d["draft_id"])["context"].metadata.currency == "EUR"
    with pytest.raises(UnknownPath):
        s.edit(d["draft_id"], [DraftEdit(path="metadata.nope", value=1)], "buyer")
    with pytest.raises(NotFound):
        s.view("missing")

def test_api_draft_lifecycle():
    d = client.post("/api/v1/tender/drafts", json={"document_text": "Project: A\nCategory: B\nCurrency: EUR"})
    assert d.status_code == 201
    did = d.json()["draft_id"]
    r = client.post(f"/api/v1/tender/drafts/{did}/approve", json={"approver": "cm"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_ready_for_approval"
    r = client.patch(f"/api/v1/tender/drafts/{did}", json={"editor": "buyer", "edits": [
        {"path": "timeline.proposal_deadline", "value": "2027-02-15"}, {"path": "geography.regions", "value": ["Europe"]}]})
    assert r.status_code == 200 and r.json()["context"]["confidence"] == 1.0
    assert client.patch(f"/api/v1/tender/drafts/{did}", json={"editor": "b", "edits": [{"path": "metadata.currency", "value": "xx"}]}).json()["error"]["code"] == "invalid_edit"
    assert client.patch(f"/api/v1/tender/drafts/{did}", json={"editor": "b", "edits": [{"path": "nope.x", "value": 1}]}).json()["error"]["code"] == "unknown_field"
    a = client.post(f"/api/v1/tender/drafts/{did}/approve", json={"approver": "cm"})
    assert a.status_code == 200 and a.json()["version"] == 1
    assert client.patch(f"/api/v1/tender/drafts/{did}", json={"editor": "b", "edits": [{"path": "metadata.notes", "value": "x"}]}).status_code == 409
    assert client.get(f"/api/v1/tender/drafts/{did}/approved").json()["context"]["review_status"] == "approved"
    assert client.get(f"/api/v1/tender/drafts/{did}/approved?version=9").status_code == 404
    assert client.post(f"/api/v1/tender/drafts/{did}/new-version", json={"editor": "b"}).status_code == 201
    assert client.get("/api/v1/tender/drafts/unknown").json()["error"]["code"] == "not_found"


# ============ column mapping: three file types
def test_mapping_known_bid_headers():
    x = suggest_column_mapping(["Vendor", "Material Code", "Unit Cost"])
    assert [a["canonical_field"] for a in x] == ["supplier_name", "item_id", "unit_price"]
    assert all(a["review_status"] == ReviewStatus.auto_accepted for a in x)

def test_mapping_unknown_column_is_kept_unmapped():
    x = suggest_column_mapping(["Lead Time"])[0]
    assert x["canonical_field"] is None and x["review_status"] == ReviewStatus.needs_review

def test_mapping_fuzzy_match_needs_confirmation():
    assert suggest_column_mapping(["Total Price"])[0]["review_status"] == ReviewStatus.needs_review

def test_duplicate_targets_and_missing_required_are_reported():
    c = check_mapping(suggest_column_mapping(["Price", "Unit Price", "Vendor"]))
    assert "unit_price" in c["duplicate_targets"] and "item_id" in c["missing_required"] and not c["ready"]

def test_mapping_complete_sheet_is_ready():
    assert check_mapping(suggest_column_mapping(["Vendor", "Material Code", "Unit Cost", "Qty Offered", "Curr"]))["ready"]

@pytest.mark.parametrize("profile", ["requirements", "award"])
def test_golden_mapping_examples_for_requirements_and_award_files(profile):
    gold = json.loads((DATA / "evaluation_examples.json").read_text())[f"{profile}_mapping"]
    got = suggest_column_mapping([g["source"] for g in gold], profile=profile)
    assert evaluate_field([{"value": r["canonical_field"]} for r in got], [{"value": g["expected"]} for g in gold])["exact_match_accuracy"] == 1.0
    assert check_mapping(got, profile)["ready"]

def test_award_file_missing_price_column_is_reported():
    c = check_mapping(suggest_column_mapping(["Item ID", "Vendor", "Allocated Qty"], profile="award"), "award")
    assert c["missing_required"] == ["price"] and not c["ready"]

def test_api_mapping_profile_and_bad_profile():
    r = client.post("/api/v1/columns/map", json={"columns": ["Item ID", "Vendor", "Allocated Qty", "Unit Price"], "profile": "award"}).json()
    assert r["ready"] and r["profile"] == "award"
    assert client.post("/api/v1/columns/map", json={"columns": ["x"], "profile": "nope"}).status_code == 422


# ============ supplier matching and roster reconciliation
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

def test_reconcile_splits_matched_review_and_unmatched():
    roster = ["ACME Packaging GmbH", "Northstar Containers Ltd", "Nordic Glass A/S", "Nordic Glass Ltd"]
    r = reconcile_suppliers(["ACME Packaging GmbH", "Northstar Containers", "Nordic Glass", "Zeta Logistics"], roster)
    assert r["summary"] == {"total": 4, "matched": 2, "needs_review": 1, "unmatched": 1}
    assert [m["input_name"] for m in r["unmatched"]] == ["Zeta Logistics"]
    assert [m["input_name"] for m in r["needs_review"]] == ["Nordic Glass"]

def test_reconcile_reports_two_names_linking_to_one_supplier():
    r = reconcile_suppliers(["ACME Packaging GmbH", "Acme Packaging  GmbH."], ["ACME Packaging GmbH", "Other Co"])
    assert r["shared_roster_targets"] == {"ACME Packaging GmbH": ["ACME Packaging GmbH", "Acme Packaging  GmbH."]}

def test_api_reconcile():
    r = client.post("/api/v1/suppliers/reconcile", json={"names": ["Zeta Logistics", "ACME Packaging GmbH"], "roster": ["ACME Packaging GmbH"]})
    assert r.status_code == 200 and r.json()["summary"]["matched"] == 1 and r.json()["summary"]["unmatched"] == 1


# ============ evaluation
def test_evaluation_accuracy_and_real_metrics():
    x = evaluate_field([{"value": "EUR"}, {"value": "USD"}], [{"value": "EUR"}, {"value": "GBP"}])
    assert x["exact_match_accuracy"] == .5 and x["precision_macro"] == .5 and x["recall_macro"] == .5

def test_evaluation_counts_abstentions_separately():
    x = evaluate_field([{"value": "EUR"}, {"value": None}], [{"value": "EUR"}, {"value": "GBP"}])
    assert x["abstention_rate"] == .5 and x["accuracy_when_answered"] == 1.0

def test_evaluation_errors():
    with pytest.raises(ValueError): evaluate_field([], [])
    with pytest.raises(ValueError): evaluate_field([{"value": 1}], [])
    with pytest.raises(ValueError): evaluate_extraction({}, {})

def test_extraction_evaluation_separates_wrong_from_missing():
    r = evaluate_extraction({"a": 1, "b": 9, "z": 5}, {"a": 1, "b": 2, "c": 3})
    assert r["wrong_fields"] == ["b"] and r["missing_fields"] == ["c"] and r["unexpected_fields"] == ["z"]
    assert r["exact_matches"] == 1 and r["abstention_rate"] == round(1 / 3, 4)

def test_extraction_evaluation_catches_a_broken_extractor():
    got = extract_tender_context(SAMPLE.replace("Currency: EUR\n", "")).populated()
    r = evaluate_extraction(got, json.loads((DATA / "sample_tender_expected.json").read_text()))
    assert r["missing_fields"] == ["metadata.currency"] and r["exact_match_accuracy"] < 1


# ============ API contract + error handling
def test_api_health_extract_and_match():
    assert client.get("/health").status_code == 200
    assert client.post("/api/v1/tender/extract", json={"document_text": GOOD}).json()["review_status"] == "auto_accepted"
    r = client.post("/api/v1/suppliers/match", json={"supplier_name": "Acme Packagin GmbH", "registry": ["ACME Packaging GmbH"]})
    assert r.status_code == 200 and r.json()["candidate"] == "ACME Packaging GmbH"

def test_api_evaluation():
    x = client.post("/api/v1/evaluation/field", json={"predictions": [{"value": "EUR"}, {"value": "USD"}],
        "ground_truth": [{"value": "EUR"}, {"value": "GBP"}]}).json()
    assert x["exact_match_accuracy"] == .5

@pytest.mark.parametrize("path,body", [("/api/v1/tender/extract", {}), ("/api/v1/columns/map", {"columns": []}),
                                       ("/api/v1/suppliers/match", {"supplier_name": "x", "registry": []}),
                                       ("/api/v1/suppliers/reconcile", {"names": [], "roster": ["a"]}),
                                       ("/api/v1/tender/drafts", {"document_text": ""})])
def test_api_bad_requests_use_one_error_shape(path, body):
    r = client.post(path, json=body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"

def test_api_empty_evaluation_set_is_400():
    r = client.post("/api/v1/evaluation/field", json={"predictions": [], "ground_truth": []})
    assert r.status_code == 400 and r.json()["error"]["code"] == "bad_evaluation_set"


# ============ reference allocation (case-study sample data)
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

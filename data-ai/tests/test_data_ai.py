from fastapi.testclient import TestClient
from app.main import app
from app.extraction import extract_tender_context
from app.mapping import suggest_column_mapping
from app.matching import match_supplier
from app.models import ReviewStatus

client=TestClient(app)
def test_extraction():
    text="Project: Glass RFP\nCategory: Packaging\nRegion: Germany\nCurrency: EUR\nDeadline: 2027-02-15"
    x=extract_tender_context(text,.8)
    assert x.project_name=="Glass RFP" and x.currency=="EUR"
    assert x.review_status==ReviewStatus.approved and "currency" in x.evidence
def test_missing_fields_need_review():
    assert extract_tender_context("Project: Test",.9).review_status==ReviewStatus.needs_review
def test_mapping():
    x=suggest_column_mapping(["Vendor","Material Code","Unit Cost"])
    assert [a["canonical_field"] for a in x]==["supplier_name","item_id","unit_price"]
def test_supplier_match():
    x=match_supplier("Acme Packagin GmbH",["ACME Packaging GmbH","Northstar Containers Ltd"],.8)
    assert x["candidate"]=="ACME Packaging GmbH"
def test_api():
    assert client.get("/health").status_code==200
    assert client.post("/api/v1/columns/map",json={"columns":["Vendor"]}).status_code==200
def test_evaluation():
    x=client.post("/api/v1/evaluation/field",json={"predictions":[{"value":"EUR"},{"value":"USD"}],"ground_truth":[{"value":"EUR"},{"value":"GBP"}]}).json()
    assert x["exact_match_accuracy"]==.5

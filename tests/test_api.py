from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_scenario_api():
    import json
    from pathlib import Path
    payload = json.loads(Path("data/sample_case.json").read_text())
    response = client.post("/api/v1/scenarios", json=payload)
    assert response.status_code == 200
    assert response.json()["savings"] == "97608.58"


def test_csv_validation_api():
    with open("data/sample_bids.csv", "rb") as f:
        response = client.post("/api/v1/bids/validate", files={"file": ("bids.csv", f, "text/csv")})
    assert response.status_code == 200
    assert response.json()["valid"] is True

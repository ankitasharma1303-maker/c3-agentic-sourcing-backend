from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from .schemas import ScenarioRequest
from .engine import calculate_scenario
from .ingestion import validate_bid_csv

app = FastAPI(
    title="C3 Agentic Sourcing — Backend MVP",
    version="1.0.0",
    description="Deterministic bid consolidation and scenario calculation API."
)


@app.get("/health")
def health():
    return {"status": "ok", "service": "c3-sourcing-backend"}


@app.post("/api/v1/scenarios")
def create_scenario(request: ScenarioRequest):
    try:
        return calculate_scenario(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@app.post("/api/v1/bids/validate")
async def validate_bids(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Upload a CSV file.")
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="CSV exceeds 10 MB limit.")
    result = validate_bid_csv(raw)
    return JSONResponse(status_code=200 if result["valid"] else 422, content=result)

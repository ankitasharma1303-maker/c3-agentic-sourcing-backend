from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from app.models import ExtractionRequest, ColumnMapRequest, SupplierMatchRequest, EvaluationRequest
from app.extraction import extract_tender_context, validate_llm_output
from app.mapping import suggest_column_mapping, check_mapping
from app.matching import match_supplier
from app.evaluation import evaluate_field

app = FastAPI(title="C3 Agentic Sourcing - Data & AI MVP", version="1.1.0")


def _error(status, code, message, details=None):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": details or []}})


@app.exception_handler(RequestValidationError)
async def _request_validation(request: Request, exc: RequestValidationError):
    return _error(422, "validation_error", "Request failed validation.", [
        {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()])


@app.exception_handler(HTTPException)
async def _http(request: Request, exc: HTTPException):
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        return _error(exc.status_code, detail["code"], detail["message"], detail.get("details"))
    return _error(exc.status_code, "http_error", str(detail))


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    return _error(500, "internal_error", "Unexpected error; no data was changed.")


@app.get("/health")
def health():
    return {"status": "ok", "service": "c3-data-ai-mvp"}


@app.post("/api/v1/tender/extract")
def extract(req: ExtractionRequest):
    return extract_tender_context(req.document_text, req.minimum_confidence)


@app.post("/api/v1/tender/validate-llm-output")
def validate(payload: dict, minimum_confidence: float = .85):
    try:
        return validate_llm_output(payload, minimum_confidence)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail={"code": "invalid_llm_output",
            "message": "Model output failed schema or business-rule validation; route to manual review.",
            "details": [{"field": ".".join(str(p) for p in x["loc"]), "message": x["msg"]} for x in e.errors()]})


@app.post("/api/v1/columns/map")
def map_columns(req: ColumnMapRequest):
    mappings = suggest_column_mapping(req.columns, req.minimum_confidence)
    return {"mappings": mappings, **check_mapping(mappings)}


@app.post("/api/v1/suppliers/match")
def supplier(req: SupplierMatchRequest):
    return match_supplier(req.supplier_name, req.registry, req.minimum_confidence, req.minimum_margin)


@app.post("/api/v1/evaluation/field")
def evaluate(req: EvaluationRequest):
    try:
        return evaluate_field(req.predictions, req.ground_truth, req.field)
    except ValueError as e:
        raise HTTPException(status_code=400, detail={"code": "bad_evaluation_set", "message": str(e)})

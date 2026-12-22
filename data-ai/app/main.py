from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from app.models import (ExtractionRequest, ColumnMapRequest, SupplierMatchRequest, SupplierReconcileRequest,
                        EvaluationRequest, DraftEditRequest, ApproveRequest, NewVersionRequest)
from app.extraction import extract_tender_context, validate_llm_output
from app.mapping import suggest_column_mapping, check_mapping
from app.matching import match_supplier, reconcile_suppliers
from app.evaluation import evaluate_field
from app.workflow import TenderStore, NotFound, WrongState, UnknownPath, NotReady

app = FastAPI(title="C3 Agentic Sourcing - Data & AI MVP", version="1.2.0")
store = TenderStore()   # in-memory stand-in for the PostgreSQL tables in the design


def _error(status, code, message, details=None):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message, "details": details or []}})


def _details(e: ValidationError):
    return [{"field": ".".join(str(p) for p in x["loc"]), "message": x["msg"]} for x in e.errors()]


@app.exception_handler(RequestValidationError)
async def _request_validation(request: Request, exc: RequestValidationError):
    return _error(422, "validation_error", "Request failed validation.", [
        {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()])


@app.exception_handler(HTTPException)
async def _http(request: Request, exc: HTTPException):
    d = exc.detail
    if isinstance(d, dict) and "code" in d:
        return _error(exc.status_code, d["code"], d["message"], d.get("details"))
    return _error(exc.status_code, "http_error", str(d))


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    return _error(500, "internal_error", "Unexpected error; no data was changed.")


def _err(status, code, message, details=None):
    return HTTPException(status_code=status, detail={"code": code, "message": message, "details": details})


@app.get("/health")
def health():
    return {"status": "ok", "service": "c3-data-ai-mvp"}


# ---- tender context (Module 2)
@app.post("/api/v1/tender/extract")
def extract(req: ExtractionRequest):
    return extract_tender_context(req.document_text, req.minimum_confidence)


@app.post("/api/v1/tender/validate-llm-output")
def validate(payload: dict, minimum_confidence: float = .85):
    try:
        return validate_llm_output(payload, minimum_confidence)
    except ValidationError as e:
        raise _err(422, "invalid_llm_output",
                   "Model output failed schema or business-rule validation; route to manual review.", _details(e))


@app.post("/api/v1/tender/drafts", status_code=201)
def create_draft(req: ExtractionRequest):
    ctx = extract_tender_context(req.document_text, req.minimum_confidence)
    return store.create_draft(ctx, minimum_confidence=req.minimum_confidence)


@app.get("/api/v1/tender/drafts/{draft_id}")
def get_draft(draft_id: str):
    try:
        return store.view(draft_id)
    except NotFound:
        raise _err(404, "not_found", "Draft not found.")


@app.patch("/api/v1/tender/drafts/{draft_id}")
def edit_draft(draft_id: str, req: DraftEditRequest):
    try:
        return store.edit(draft_id, req.edits, req.editor)
    except NotFound:
        raise _err(404, "not_found", "Draft not found.")
    except WrongState as e:
        raise _err(409, "already_approved", str(e))
    except UnknownPath as e:
        raise _err(422, "unknown_field", f"Unknown field path: {e}")
    except ValidationError as e:
        raise _err(422, "invalid_edit", "Edit failed validation; nothing was changed.", _details(e))


@app.post("/api/v1/tender/drafts/{draft_id}/approve")
def approve_draft(draft_id: str, req: ApproveRequest):
    try:
        return store.approve(draft_id, req.approver)
    except NotFound:
        raise _err(404, "not_found", "Draft not found.")
    except WrongState as e:
        raise _err(409, "already_approved", str(e))
    except NotReady as e:
        raise _err(422, "not_ready_for_approval", "The draft cannot be approved yet.", [{"message": r} for r in e.reasons])


@app.get("/api/v1/tender/drafts/{draft_id}/approved")
def get_approved(draft_id: str, version: int | None = None):
    try:
        return store.get_approved(draft_id, version)
    except NotFound:
        raise _err(404, "not_found", "No such approved version.")


@app.post("/api/v1/tender/drafts/{draft_id}/new-version", status_code=201)
def new_version(draft_id: str, req: NewVersionRequest):
    try:
        return store.new_version(draft_id, req.editor)
    except NotFound:
        raise _err(404, "not_found", "Draft not found.")
    except WrongState as e:
        raise _err(409, "not_approved", str(e))


# ---- column mapping (Modules 3, 6, 9) and supplier names (Modules 6, 9)
@app.post("/api/v1/columns/map")
def map_columns(req: ColumnMapRequest):
    mappings = suggest_column_mapping(req.columns, req.minimum_confidence, req.profile)
    return {"mappings": mappings, **check_mapping(mappings, req.profile)}


@app.post("/api/v1/suppliers/match")
def supplier(req: SupplierMatchRequest):
    return match_supplier(req.supplier_name, req.registry, req.minimum_confidence, req.minimum_margin)


@app.post("/api/v1/suppliers/reconcile")
def reconcile(req: SupplierReconcileRequest):
    return reconcile_suppliers(req.names, req.roster, req.minimum_confidence, req.minimum_margin)


@app.post("/api/v1/evaluation/field")
def evaluate(req: EvaluationRequest):
    try:
        return evaluate_field(req.predictions, req.ground_truth, req.field)
    except ValueError as e:
        raise _err(400, "bad_evaluation_set", str(e))

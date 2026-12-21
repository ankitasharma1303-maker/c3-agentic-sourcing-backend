from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from app.models import ExtractionRequest,ColumnMapRequest,SupplierMatchRequest,EvaluationRequest
from app.extraction import extract_tender_context,validate_llm_output
from app.mapping import suggest_column_mapping
from app.matching import match_supplier
from app.evaluation import evaluate_field

app=FastAPI(title="C3 Agentic Sourcing — Data & AI MVP",version="1.0.0")
@app.get("/health")
def health(): return {"status":"ok","service":"c3-data-ai-mvp"}
@app.post("/api/v1/tender/extract")
def extract(req:ExtractionRequest): return extract_tender_context(req.document_text,req.minimum_confidence)
@app.post("/api/v1/tender/validate-llm-output")
def validate(payload:dict,minimum_confidence:float=.85):
    try: return validate_llm_output(payload,minimum_confidence)
    except ValidationError as e: raise HTTPException(status_code=422,detail=e.errors())
@app.post("/api/v1/columns/map")
def map_columns(req:ColumnMapRequest): return {"mappings":suggest_column_mapping(req.columns,req.minimum_confidence)}
@app.post("/api/v1/suppliers/match")
def supplier(req:SupplierMatchRequest): return match_supplier(req.supplier_name,req.registry,req.minimum_confidence)
@app.post("/api/v1/evaluation/field")
def evaluate(req:EvaluationRequest):
    try: return evaluate_field(req.predictions,req.ground_truth,req.field)
    except ValueError as e: raise HTTPException(status_code=400,detail=str(e))

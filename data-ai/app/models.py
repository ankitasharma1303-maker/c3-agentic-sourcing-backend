from enum import Enum
from typing import Any
from pydantic import BaseModel, Field, ConfigDict

class ReviewStatus(str, Enum):
    approved = "approved"
    needs_review = "needs_review"
    rejected = "rejected"

class TenderContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_name: str | None = None
    category: str | None = None
    region: str | None = None
    currency: str | None = None
    submission_deadline: str | None = None
    requested_items: list[str] = Field(default_factory=list)
    evidence: dict[str, str] = Field(default_factory=dict)
    confidence: float = Field(default=0, ge=0, le=1)
    review_status: ReviewStatus = ReviewStatus.needs_review
    warnings: list[str] = Field(default_factory=list)

class ExtractionRequest(BaseModel):
    document_text: str = Field(min_length=1)
    minimum_confidence: float = Field(default=.85, ge=0, le=1)

class ColumnMapRequest(BaseModel):
    columns: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.80, ge=0, le=1)

class SupplierMatchRequest(BaseModel):
    supplier_name: str = Field(min_length=1)
    registry: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.90, ge=0, le=1)

class EvaluationRequest(BaseModel):
    predictions: list[dict[str, Any]]
    ground_truth: list[dict[str, Any]]
    field: str = "value"

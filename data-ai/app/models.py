import re
from datetime import date
from enum import Enum
from typing import Any
from pydantic import BaseModel, Field, ConfigDict, field_validator


class ReviewStatus(str, Enum):
    """auto_accepted = passed every automatic check; approved is reserved for a human reviewer."""
    auto_accepted = "auto_accepted"
    needs_review = "needs_review"
    approved = "approved"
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

    @field_validator("currency")
    @classmethod
    def _currency(cls, v):
        if v is not None and not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("currency must be a 3-letter uppercase ISO 4217 code")
        return v

    @field_validator("submission_deadline")
    @classmethod
    def _deadline(cls, v):
        if v is not None:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ValueError("submission_deadline must be a real date in YYYY-MM-DD format")
        return v


class ExtractionRequest(BaseModel):
    document_text: str = Field(min_length=1)
    minimum_confidence: float = Field(default=.85, ge=0, le=1)


class ColumnMapRequest(BaseModel):
    columns: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.90, ge=0, le=1)


class SupplierMatchRequest(BaseModel):
    supplier_name: str = Field(min_length=1)
    registry: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.95, ge=0, le=1)
    minimum_margin: float = Field(default=.05, ge=0, le=1)


class EvaluationRequest(BaseModel):
    predictions: list[dict[str, Any]]
    ground_truth: list[dict[str, Any]]
    field: str = "value"

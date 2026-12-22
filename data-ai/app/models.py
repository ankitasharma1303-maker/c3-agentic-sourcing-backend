import re
from datetime import date
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict, ValidationInfo, field_validator, model_validator


class ReviewStatus(str, Enum):
    """auto_accepted = passed every automatic check; approved is reserved for a human reviewer."""
    auto_accepted = "auto_accepted"
    needs_review = "needs_review"
    approved = "approved"
    rejected = "rejected"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


DATE_FIELDS = ["rfp_issue_date", "question_deadline", "proposal_deadline", "award_date", "contract_start_date"]
# Mandatory before a buyer can approve (proposed; to be confirmed with the business).
REQUIRED_FIELDS = ["metadata.tender_name", "metadata.category", "metadata.currency",
                   "timeline.proposal_deadline", "geography.regions"]


class TenderMetadata(Strict):
    tender_name: str | None = None
    category: str | None = None
    annual_spend: float | None = Field(default=None, ge=0)
    expected_supplier_count: int | None = Field(default=None, ge=0)
    item_count: int | None = Field(default=None, ge=0)
    currency: str | None = None
    contract_duration: str | None = None
    summary: str | None = None
    notes: str | None = None

    @field_validator("currency")
    @classmethod
    def _currency(cls, v):
        if v is not None and not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("currency must be a 3-letter uppercase ISO 4217 code")
        return v


class TenderTimeline(Strict):
    rfp_issue_date: str | None = None
    question_deadline: str | None = None
    proposal_deadline: str | None = None
    award_date: str | None = None
    contract_start_date: str | None = None

    @field_validator(*DATE_FIELDS)
    @classmethod
    def _real_date(cls, v):
        if v is not None:
            try:
                date.fromisoformat(v)
            except ValueError:
                raise ValueError("must be a real date in YYYY-MM-DD format")
        return v

    def order_problems(self) -> list[str]:
        """issue <= question deadline <= proposal deadline <= award <= contract start."""
        present = [(n, getattr(self, n)) for n in DATE_FIELDS if getattr(self, n)]
        return [f"{a} ({da}) is after {b} ({db})" for (a, da), (b, db) in zip(present, present[1:])
                if date.fromisoformat(da) > date.fromisoformat(db)]


class TenderGeography(Strict):
    regions: list[str] = Field(default_factory=list)
    countries: list[str] = Field(default_factory=list)
    market_coverage_notes: str | None = None


class TenderConfiguration(Strict):
    strategic_inputs: str | None = None
    customisation: str | None = None
    bid_sheet_defaults: str | None = None
    supplier_scope: str | None = None


GROUPS = ("metadata", "timeline", "geography", "configuration")


class TenderContext(Strict):
    """Four groups from the case study. Every populated value needs evidence and a confidence."""
    metadata: TenderMetadata = Field(default_factory=TenderMetadata)
    timeline: TenderTimeline = Field(default_factory=TenderTimeline)
    geography: TenderGeography = Field(default_factory=TenderGeography)
    configuration: TenderConfiguration = Field(default_factory=TenderConfiguration)
    requested_items: list[str] = Field(default_factory=list)
    evidence: dict[str, str] = Field(default_factory=dict)          # path -> source snippet
    field_confidence: dict[str, float] = Field(default_factory=dict)  # path -> 0..1
    confidence: float = Field(default=0, ge=0, le=1)               # share of required fields found
    review_status: ReviewStatus = ReviewStatus.needs_review
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _strict_dates(self, info: ValidationInfo):
        # Model output with contradictory dates must fail safely (HTTP 422).
        if info.context and info.context.get("strict_dates"):
            problems = self.timeline.order_problems()
            if problems:
                raise ValueError("Dates out of order: " + "; ".join(problems))
        return self

    def populated(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for g in GROUPS:
            for k, v in getattr(self, g).model_dump().items():
                if v not in (None, "", []):
                    out[f"{g}.{k}"] = v
        if self.requested_items:
            out["requested_items"] = list(self.requested_items)
        return out

    def missing_required(self) -> list[str]:
        have = self.populated()
        return [p for p in REQUIRED_FIELDS if p not in have]


ALL_PATHS = [f"{g}.{k}" for g, cls in zip(GROUPS, (TenderMetadata, TenderTimeline, TenderGeography, TenderConfiguration))
             for k in cls.model_fields] + ["requested_items"]


class ExtractionRequest(BaseModel):
    document_text: str = Field(min_length=1)
    minimum_confidence: float = Field(default=.85, ge=0, le=1)


class DraftEdit(BaseModel):
    path: str
    value: Any = None


class DraftEditRequest(BaseModel):
    edits: list[DraftEdit] = Field(min_length=1)
    editor: str = Field(min_length=1)


class ApproveRequest(BaseModel):
    approver: str = Field(min_length=1)


class NewVersionRequest(BaseModel):
    editor: str = Field(min_length=1)


class ColumnMapRequest(BaseModel):
    columns: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.90, ge=0, le=1)
    profile: Literal["bid", "requirements", "award"] = "bid"


class SupplierMatchRequest(BaseModel):
    supplier_name: str = Field(min_length=1)
    registry: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.95, ge=0, le=1)
    minimum_margin: float = Field(default=.05, ge=0, le=1)


class SupplierReconcileRequest(BaseModel):
    names: list[str] = Field(min_length=1)
    roster: list[str] = Field(min_length=1)
    minimum_confidence: float = Field(default=.95, ge=0, le=1)
    minimum_margin: float = Field(default=.05, ge=0, le=1)


class EvaluationRequest(BaseModel):
    predictions: list[dict[str, Any]]
    ground_truth: list[dict[str, Any]]
    field: str = "value"

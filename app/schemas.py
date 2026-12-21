from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class ScenarioType(str, Enum):
    best_price = "best_price"
    incumbent_only = "incumbent_only"
    custom_mix = "custom_mix"
    lowest_tco = "lowest_tco"
    sustainable = "sustainable"


class Item(BaseModel):
    item_id: str = Field(min_length=1)
    requested_quantity: Decimal = Field(gt=0)
    baseline_price: Decimal = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)


class Bid(BaseModel):
    supplier_id: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    item_id: str = Field(min_length=1)
    unit_price: Decimal = Field(gt=0)
    offered_quantity: Decimal = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    incumbent: bool = False
    logistics_per_unit: Decimal = Field(default=Decimal("0"), ge=0)
    duties_per_unit: Decimal = Field(default=Decimal("0"), ge=0)
    quality_score: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    esg_score: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    working_capital_per_unit: Decimal = Field(default=Decimal("0"), ge=0)


class ScenarioRequest(BaseModel):
    scenario: ScenarioType = ScenarioType.best_price
    reporting_currency: str = "EUR"
    fx_rates: Dict[str, Decimal] = Field(default_factory=lambda: {"EUR": Decimal("1")})
    items: List[Item] = Field(min_length=1)
    bids: List[Bid] = Field(min_length=1)
    supplier_cap: Optional[Decimal] = Field(default=None, gt=0, le=1)
    custom_mix: Dict[str, Decimal] = Field(default_factory=dict)
    sustainable_weights: Dict[str, Decimal] = Field(
        default_factory=lambda: {"price": Decimal("0.6"), "esg": Decimal("0.4")}
    )

    @field_validator("reporting_currency")
    @classmethod
    def upper_currency(cls, v):
        return v.upper()

    @model_validator(mode="after")
    def validate_references(self):
        item_ids = {i.item_id for i in self.items}
        unknown = sorted({b.item_id for b in self.bids} - item_ids)
        if unknown:
            raise ValueError(f"Bids reference unknown item_id(s): {', '.join(unknown)}")
        if len(item_ids) != len(self.items):
            raise ValueError("item_id values must be unique")
        if self.scenario == ScenarioType.custom_mix:
            if not self.custom_mix:
                raise ValueError("custom_mix scenario requires custom_mix supplier shares")
            if any(v < 0 or v > 1 for v in self.custom_mix.values()):
                raise ValueError("custom_mix shares must be between 0 and 1")
            if sum(self.custom_mix.values()) > Decimal("1.000001"):
                raise ValueError("custom_mix shares must sum to 1 or less")
        if self.scenario == ScenarioType.sustainable:
            if sum(self.sustainable_weights.values()) != Decimal("1"):
                raise ValueError("sustainable_weights must sum exactly to 1")
            if set(self.sustainable_weights) != {"price", "esg"}:
                raise ValueError("sustainable_weights must contain price and esg")
        if self.reporting_currency not in self.fx_rates:
            raise ValueError("FX rate for reporting_currency must be 1 and included")
        for bid in self.bids:
            if bid.currency not in self.fx_rates:
                raise ValueError(f"Missing FX rate for bid currency {bid.currency}")
        for item in self.items:
            if item.currency not in self.fx_rates:
                raise ValueError(f"Missing FX rate for baseline currency {item.currency}")
        return self


class AllocationLine(BaseModel):
    item_id: str
    supplier_id: str
    supplier_name: str
    awarded_quantity: Decimal
    unit_price_reporting_currency: Decimal
    extended_cost: Decimal
    source_currency: str
    source_unit_price: Decimal


class ScenarioResponse(BaseModel):
    scenario: ScenarioType
    reporting_currency: str
    allocation: List[AllocationLine]
    baseline_spend: Decimal
    awarded_spend: Decimal
    savings: Decimal
    savings_percent: Decimal
    supplier_spend: Dict[str, Decimal]
    supplier_share: Dict[str, Decimal]
    split_items: List[str]
    concentration_risk_suppliers: List[str]
    concentration_index: Decimal
    coverage_gaps: Dict[str, Decimal]
    warnings: List[str]
    explanation: List[str]

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


CORRELATION_KEY_SEPARATOR = "|"


class AssumptionEntryInput(BaseModel):
    asset_class: str = Field(..., min_length=1, max_length=30)
    expected_return_pct: Decimal = Field(
        ..., description="Expected annual return in percentage points, e.g. 11.0"
    )
    volatility_pct: Decimal = Field(
        ..., ge=0, description="Annual volatility in percentage points, e.g. 16.0"
    )


class AssumptionEntryResponse(AssumptionEntryInput):
    id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)


class AssumptionSetCreate(BaseModel):
    """
    A new VERSION of the capital-market assumptions.

    There is no update-in-place: saving always supersedes the current active set
    and creates version N+1, so history is never destroyed and every stored
    probability can name the set that produced it.
    """

    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    concentration_k: Decimal = Field(
        default=Decimal("0.5"),
        ge=0,
        description="Concentration volatility premium coefficient",
    )
    correlations: Dict[str, Decimal] = Field(
        default_factory=dict,
        description='Asset-class correlations keyed "equity|debt". Order-insensitive.',
    )
    entries: List[AssumptionEntryInput] = Field(..., min_length=1)

    @field_validator("entries")
    @classmethod
    def asset_classes_unique(
        cls, v: List[AssumptionEntryInput]
    ) -> List[AssumptionEntryInput]:
        seen = [e.asset_class for e in v]
        duplicates = {ac for ac in seen if seen.count(ac) > 1}
        if duplicates:
            raise ValueError(f"Duplicate asset classes in entries: {sorted(duplicates)}")
        return v

    @field_validator("correlations")
    @classmethod
    def correlations_well_formed(cls, v: Dict[str, Decimal]) -> Dict[str, Decimal]:
        for key, value in v.items():
            if CORRELATION_KEY_SEPARATOR not in key:
                raise ValueError(
                    f"Correlation key '{key}' must be of the form "
                    f"'assetA{CORRELATION_KEY_SEPARATOR}assetB'"
                )
            if value < Decimal("-1") or value > Decimal("1"):
                raise ValueError(f"Correlation '{key}' must be between -1 and 1, got {value}")
        return v

    @model_validator(mode="after")
    def correlations_reference_known_asset_classes(self) -> "AssumptionSetCreate":
        """
        Every correlation must name asset classes that exist in this set.

        A correlation pointing at an asset class with no return/volatility would
        never be read, which makes it a silent typo rather than an error - and
        silent gaps in assumptions are exactly what this product promises not to
        have.
        """
        known = {e.asset_class for e in self.entries}
        for key in self.correlations:
            a, _, b = key.partition(CORRELATION_KEY_SEPARATOR)
            unknown = {x for x in (a, b) if x not in known}
            if unknown:
                raise ValueError(
                    f"Correlation '{key}' references asset classes with no entry: "
                    f"{sorted(unknown)}"
                )
        return self


class AssumptionSetResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: Optional[str] = None
    version: int
    concentration_k: Decimal
    correlations_json: Dict[str, Decimal] = Field(default_factory=dict)
    is_active: bool
    effective_from: datetime
    superseded_by_id: Optional[uuid.UUID] = None
    created_by: uuid.UUID
    created_at: datetime
    entries: List[AssumptionEntryResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class AssumptionSetListResponse(BaseModel):
    items: List[AssumptionSetResponse] = Field(default_factory=list)
    total: int = 0

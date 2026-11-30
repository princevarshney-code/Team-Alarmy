from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.data_classification import DataClassification

FieldConfidenceStatus = Literal["reported", "estimated", "unknown"]

def require_nonempty(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be empty")
    return cleaned


class IncidentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    disaster_type: str = Field(min_length=1, max_length=100)
    severity: int = Field(ge=1, le=5)
    urgency: int = Field(ge=1, le=5)
    vulnerability: int = Field(ge=1, le=5)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    people_affected: int = Field(gt=0)

    @field_validator("title", "description", "disaster_type")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        return require_nonempty(value)


class IncidentUpdate(BaseModel):
    status: Literal["pending", "in_progress", "resolved", "cancelled"] | None = None
    severity: int | None = Field(default=None, ge=1, le=5)
    urgency: int | None = Field(default=None, ge=1, le=5)

    @model_validator(mode="after")
    def require_update_field(self) -> "IncidentUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("Update fields cannot be null")
        return self


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    disaster_type: str
    severity: int | None
    urgency: int | None
    vulnerability: int | None
    latitude: float
    longitude: float
    people_affected: int | None
    status: str
    created_at: datetime
    data_classification: DataClassification = DataClassification.UNKNOWN
    field_confidence: dict[str, FieldConfidenceStatus] = Field(default_factory=dict)
    confidence_warnings: list[str] = Field(default_factory=list)
    possible_duplicate: bool = False
    possible_duplicate_of_id: int | None = None
    duplicate_reason: str | None = None

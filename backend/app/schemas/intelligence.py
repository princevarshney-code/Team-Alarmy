from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.data_classification import DataClassification


class IncidentAnalysisInput(BaseModel):
    title: str | None = None
    description: str | None = None
    disaster_type: str | None = None
    severity: int | str | None = None
    urgency: int | str | None = None
    vulnerability: int | str | None = None
    latitude: float | str | None = None
    longitude: float | str | None = None
    people_affected: int | str | None = None
    people_trapped: int | str | None = None
    status: str | None = None
    immediate_danger: bool | None = None


class IntelligenceRequest(BaseModel):
    incident_id: int | None = Field(default=None, gt=0)
    incident: IncidentAnalysisInput | None = None

    @model_validator(mode="after")
    def require_exactly_one_input(self) -> "IntelligenceRequest":
        if (self.incident_id is None) == (self.incident is None):
            raise ValueError("Provide exactly one of incident_id or incident.")
        return self


class ValidationResponse(BaseModel):
    is_valid: bool
    errors: list[str]
    warnings: list[str]


class TriageResponse(BaseModel):
    priority: str
    recommended_severity: int | None
    reasoning: str


class RecommendedResource(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    resource_type: str
    capability: str
    capacity: int
    latitude: float
    longitude: float
    availability: bool
    data_classification: DataClassification = DataClassification.UNKNOWN
    approval_status: Literal["ADVISORY"] = "ADVISORY"


class RoutingEstimate(BaseModel):
    resource_id: int
    distance_km: float
    method: str


class DispatchRecommendation(BaseModel):
    recommendation: str
    recommended_resource_ids: list[int]
    dispatch_performed: bool


class IntelligenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    incident: dict[str, Any]
    validation: ValidationResponse
    triage: TriageResponse | None
    recommended_resources: list[RecommendedResource]
    resource_matching_reason: str
    routing_estimates: list[RoutingEstimate]
    dispatch_recommendation: DispatchRecommendation | None

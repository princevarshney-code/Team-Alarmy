from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AssignmentRecommendationRequest(BaseModel):
    incident_id: int = Field(gt=0)


class AssignmentDecisionRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    comments: str | None = Field(default=None, max_length=1000)


class AssignmentStatusUpdate(BaseModel):
    status: Literal["ACTIVE", "COMPLETED", "CANCELLED"]


class AssignmentRouteStatusUpdate(BaseModel):
    route_status: Literal["UNKNOWN", "CLEAR", "BLOCKED"]


class AssignmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_id: int
    resource_id: int
    status: str
    approval_status: str
    estimated_distance_km: float
    assignment_reason: str
    route_status: str
    proposed_by: int | None
    approved_by: int | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssignmentDecisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    assignment_id: int
    operator_id: int | None
    decision: str
    comments: str | None
    decided_at: datetime


class ReplanHistoryResponse(BaseModel):
    id: int
    incident_id: int | None
    triggered_by: int | None
    trigger_reason: str
    previous_recommendation: list[dict[str, Any]]
    revised_recommendation: list[dict[str, Any]]
    created_at: datetime


class EvaluationMetrics(BaseModel):
    incident_coverage_percent: float
    allocation_conflicts: int
    estimated_travel_cost_km: float
    recommendation_latency_ms: float
    resource_utilization_percent: float
    replanning_attempts: int
    replanning_successes: int
    replanning_success_percent: float
    explainability_percent: float


class StrategyEvaluation(BaseModel):
    strategy: str
    metrics: EvaluationMetrics


class ScenarioEvaluation(BaseModel):
    scenario: str
    data_label: Literal["SIMULATED"]
    incident_count: int
    available_resource_count: int
    strategies: list[StrategyEvaluation]


class EvaluationResponse(BaseModel):
    distance_method: str
    interpretation: str
    scenarios: list[ScenarioEvaluation]
    summary: list[StrategyEvaluation]

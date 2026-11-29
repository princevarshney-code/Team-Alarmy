from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.data_classification import DataClassification
from app.schemas.incident import IncidentResponse

FieldConfidenceStatus = Literal["reported", "estimated", "unknown"]


class IngestionSourceDefinition(BaseModel):
    source: str
    description: str
    documentation_url: str
    configured: bool
    enabled: bool
    interval_seconds: int
    configuration_required: str | None


class IngestionSourceStatus(BaseModel):
    source: str
    description: str
    documentation_url: str
    configured: bool
    enabled: bool
    interval_seconds: int
    configuration_required: str | None
    last_attempt_at: datetime | None = None
    last_successful_fetch_at: datetime | None = None
    events_fetched: int = 0
    incidents_created: int = 0
    incidents_updated: int = 0
    duplicates_skipped: int = 0
    records_skipped: int = 0
    last_error: str | None = None


class IngestionStatusResponse(BaseModel):
    enabled: bool
    scheduler_running: bool
    sources: list[IngestionSourceStatus]


class IngestionSourceRunResult(BaseModel):
    source: str
    status: Literal["success", "error", "disabled"]
    error: str | None = None
    events_fetched: int = 0
    incidents_created: int = 0
    incidents_updated: int = 0
    duplicates_skipped: int = 0
    records_skipped: int = 0
    analysis_failures: int = 0


class IngestionRunResponse(BaseModel):
    status: Literal["success", "partial", "error", "disabled"]
    started_at: datetime
    completed_at: datetime
    sources: list[IngestionSourceRunResult]


class IngestedSourceAttribution(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    data_classification: DataClassification = DataClassification.UNKNOWN
    source_event_id: str
    source_event_url: str | None
    source_updated_at: datetime | None
    event_time: datetime | None
    source_confidence: str | None
    alert_level: str | None
    event_status: Literal["open", "closed", "historical", "unknown"] | None = None
    metadata: dict[str, Any]
    field_confidence: dict[str, FieldConfidenceStatus]
    confidence_warnings: list[str]
    analysis_status: str
    analysis_error: str | None
    analysis: dict[str, Any] | None
    ingested_at: datetime
    last_fetched_at: datetime


class IngestedIncidentResponse(BaseModel):
    incident: IncidentResponse
    data_classification: DataClassification = DataClassification.UNKNOWN
    sources: list[IngestedSourceAttribution]
    field_confidence: dict[str, FieldConfidenceStatus]
    confidence_warnings: list[str]


class IngestedIncidentPage(BaseModel):
    items: list[IngestedIncidentResponse]
    total: int
    offset: int
    limit: int

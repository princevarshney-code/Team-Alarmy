from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.data_classification import DataClassification

FieldConfidence = Literal["reported", "estimated", "unknown"]
CONFIDENCE_FIELDS = (
    "severity",
    "urgency",
    "vulnerability",
    "people_affected",
    "immediate_danger",
    "latitude",
    "longitude",
)


def classify_field_confidence(
    values: dict[str, Any], metadata: dict[str, Any] | None = None
) -> dict[str, FieldConfidence]:
    source_metadata = metadata or {}
    unknown_fields = source_metadata.get("unknown_fields", [])
    estimated_fields = source_metadata.get("estimated_fields", [])
    unknown = (
        {field for field in unknown_fields if isinstance(field, str)}
        if isinstance(unknown_fields, (list, tuple, set))
        else set()
    )
    estimated = (
        {field for field in estimated_fields if isinstance(field, str)}
        if isinstance(estimated_fields, (list, tuple, set))
        else set()
    )
    coordinates_estimated = source_metadata.get("coordinates_are_estimated") is True
    confidence: dict[str, FieldConfidence] = {}
    for field in CONFIDENCE_FIELDS:
        if values.get(field) is None:
            confidence[field] = "unknown"
        elif field == "people_affected" and (
            field in unknown or source_metadata.get("people_affected_note")
        ):
            confidence[field] = "unknown"
        elif field in estimated or (
            coordinates_estimated and field in {"latitude", "longitude"}
        ):
            confidence[field] = "estimated"
        elif field in unknown:
            confidence[field] = "unknown"
        else:
            confidence[field] = "reported"
    return confidence


def field_confidence_warnings(
    confidence: dict[str, FieldConfidence], metadata: dict[str, Any] | None = None
) -> list[str]:
    warnings = []
    for field, status in confidence.items():
        if status == "estimated":
            warnings.append(f"{field} is estimated; it is not source-reported.")
        elif status == "unknown" and field == "people_affected":
            warnings.append(
                "people_affected is unknown; no population count was reported by the source."
            )
        elif status == "unknown" and field == "immediate_danger":
            warnings.append(
                "immediate_danger is unknown; triage will not infer it from urgency."
            )
        elif status == "unknown":
            warnings.append(f"{field} is unknown and will not be treated as reported.")
    return warnings


@dataclass(frozen=True)
class NormalizedEvent:
    source: str
    source_event_id: str
    source_event_url: str | None
    source_updated_at: datetime | None
    event_time: datetime | None
    title: str
    description: str
    disaster_type: str
    severity: int
    urgency: int
    vulnerability: int
    latitude: float
    longitude: float
    people_affected: int
    immediate_danger: bool | None
    source_confidence: str | None
    alert_level: str | None
    data_classification: DataClassification = DataClassification.UNKNOWN
    metadata: dict[str, Any] = field(default_factory=dict)
    magnitude: float | None = None

    def incident_data(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "description": self.description,
            "disaster_type": self.disaster_type,
            "severity": self.severity,
            "urgency": self.urgency,
            "vulnerability": self.vulnerability,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "people_affected": self.people_affected,
            "status": "pending",
            "immediate_danger": self.immediate_danger,
            "data_classification": self.data_classification.value,
        }

    def analysis_data(self) -> dict[str, Any]:
        data = self.incident_data()
        confidence = classify_field_confidence(data, self.metadata)
        data["field_confidence"] = confidence
        data["confidence_warnings"] = field_confidence_warnings(
            confidence, self.metadata
        )
        return data


@dataclass
class SourceBatch:
    events: list[NormalizedEvent]
    fetched_count: int
    skipped_count: int = 0
    warnings: list[str] = field(default_factory=list)


class SourceFeedError(Exception):
    """A safe, client-facing source ingestion error without response contents."""

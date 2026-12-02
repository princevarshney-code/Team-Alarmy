from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.data_classification import DATA_CLASSIFICATION_VALUES, DataClassification


_CLASSIFICATION_VALUES_SQL = ", ".join(
    f"'{value}'" for value in DATA_CLASSIFICATION_VALUES
)


class Base(DeclarativeBase):
    pass


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("severity BETWEEN 1 AND 5", name="ck_incident_severity"),
        CheckConstraint("urgency BETWEEN 1 AND 5", name="ck_incident_urgency"),
        CheckConstraint("vulnerability BETWEEN 1 AND 5", name="ck_incident_vulnerability"),
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_incident_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_incident_longitude"),
        CheckConstraint("people_affected > 0", name="ck_incident_people_affected"),
        CheckConstraint(
            f"data_classification IN ({_CLASSIFICATION_VALUES_SQL})",
            name="ck_incident_data_classification",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    disaster_type: Mapped[str] = mapped_column(String(100), nullable=False)
    severity: Mapped[int] = mapped_column(Integer, nullable=False)
    urgency: Mapped[int] = mapped_column(Integer, nullable=False)
    vulnerability: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    people_affected: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    data_classification: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DataClassification.UNKNOWN.value,
        server_default=text("'UNKNOWN'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_resource_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_resource_longitude"),
        CheckConstraint("capacity > 0", name="ck_resource_capacity"),
        CheckConstraint(
            f"data_classification IN ({_CLASSIFICATION_VALUES_SQL})",
            name="ck_resource_data_classification",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    availability: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    capability: Mapped[str] = mapped_column(String(255), nullable=False)
    data_classification: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DataClassification.UNKNOWN.value,
        server_default=text("'UNKNOWN'"),
    )


class IngestedEvent(Base):
    __tablename__ = "ingested_events"
    __table_args__ = (
        UniqueConstraint("source", "source_event_id", name="uq_ingested_source_event"),
        CheckConstraint(
            f"data_classification IN ({_CLASSIFICATION_VALUES_SQL})",
            name="ck_ingested_event_data_classification",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    data_classification: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DataClassification.UNKNOWN.value,
        server_default=text("'UNKNOWN'"),
    )
    source_event_id: Mapped[str] = mapped_column(String(255), nullable=False)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_event_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    source_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    magnitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_confidence: Mapped[str | None] = mapped_column(String(100), nullable=True)
    alert_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    analysis_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    analysis_signature: Mapped[str] = mapped_column(String(64), nullable=False)
    analysis_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    analysis_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    last_fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class IngestionSourceState(Base):
    __tablename__ = "ingestion_source_states"

    source: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_successful_fetch_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    events_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incidents_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    incidents_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'DISPATCHER', 'ANALYST', 'VIEWER')",
            name="ck_user_role",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(254), nullable=True, unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    before_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    after_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class IncidentDuplicateMatch(Base):
    __tablename__ = "incident_duplicate_matches"
    __table_args__ = (
        UniqueConstraint("incident_id", name="uq_incident_duplicate_match_incident"),
        CheckConstraint("distance_km >= 0", name="ck_duplicate_distance"),
        CheckConstraint(
            "description_similarity BETWEEN 0 AND 1",
            name="ck_duplicate_description_similarity",
        ),
        CheckConstraint(
            "time_difference_minutes >= 0", name="ck_duplicate_time_difference"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    possible_duplicate_of_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    description_similarity: Mapped[float] = mapped_column(Float, nullable=False)
    time_difference_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PROPOSED', 'APPROVED', 'REJECTED', 'ACTIVE', 'COMPLETED', 'CANCELLED')",
            name="ck_assignment_status",
        ),
        CheckConstraint(
            "approval_status IN ('PENDING', 'APPROVED', 'REJECTED')",
            name="ck_assignment_approval_status",
        ),
        CheckConstraint(
            "route_status IN ('UNKNOWN', 'CLEAR', 'BLOCKED')",
            name="ck_assignment_route_status",
        ),
        CheckConstraint(
            "estimated_distance_km >= 0", name="ck_assignment_estimated_distance"
        ),
        Index(
            "uq_assignment_committed_resource",
            "resource_id",
            unique=True,
            sqlite_where=text("status IN ('APPROVED', 'ACTIVE')"),
            postgresql_where=text("status IN ('APPROVED', 'ACTIVE')"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    incident_id: Mapped[int] = mapped_column(
        ForeignKey("incidents.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    resource_id: Mapped[int] = mapped_column(
        ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="PROPOSED")
    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING"
    )
    estimated_distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    assignment_reason: Mapped[str] = mapped_column(Text, nullable=False)
    route_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="UNKNOWN"
    )
    proposed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class AssignmentDecision(Base):
    __tablename__ = "assignment_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    decision: Mapped[str] = mapped_column(String(20), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )


class ReplanHistory(Base):
    __tablename__ = "replan_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    incident_id: Mapped[int | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    triggered_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    trigger_reason: Mapped[str] = mapped_column(Text, nullable=False)
    previous_recommendation_json: Mapped[str] = mapped_column(Text, nullable=False)
    revised_recommendation_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )

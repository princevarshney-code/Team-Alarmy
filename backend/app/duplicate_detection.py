import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import estimate_distance_km
from app.database.models import Incident, IngestedEvent


@dataclass(frozen=True)
class DuplicateDetectionSettings:
    radius_km: float = 10.0
    time_window_minutes: int = 180
    description_similarity: float = 0.35

    @classmethod
    def from_environment(cls) -> "DuplicateDetectionSettings":
        try:
            settings = cls(
                radius_km=float(os.getenv("DISASTER_DUPLICATE_RADIUS_KM", "10")),
                time_window_minutes=int(
                    os.getenv("DISASTER_DUPLICATE_TIME_WINDOW_MINUTES", "180")
                ),
                description_similarity=float(
                    os.getenv("DISASTER_DUPLICATE_DESCRIPTION_SIMILARITY", "0.35")
                ),
            )
        except ValueError as error:
            raise RuntimeError("Duplicate-detection settings are invalid.") from error
        if (
            not math.isfinite(settings.radius_km)
            or settings.radius_km <= 0
            or settings.time_window_minutes <= 0
            or not 0 <= settings.description_similarity <= 1
        ):
            raise RuntimeError("Duplicate-detection settings are outside valid ranges.")
        return settings


@dataclass(frozen=True)
class DuplicateCandidate:
    incident: Incident
    distance_km: float
    description_similarity: float
    time_difference_minutes: float
    reason: str


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(
        timezone.utc
    )


def _description_similarity(left: str, right: str) -> float:
    left_words = set(re.findall(r"[a-z0-9]+", left.lower()))
    right_words = set(re.findall(r"[a-z0-9]+", right.lower()))
    union = left_words | right_words
    return len(left_words & right_words) / len(union) if union else 0.0


def _incident_time(db: Session, incident: Incident) -> datetime:
    source_time = db.scalar(
        select(IngestedEvent.event_time)
        .where(
            IngestedEvent.incident_id == incident.id,
            IngestedEvent.event_time.is_not(None),
        )
        .order_by(IngestedEvent.event_time.desc(), IngestedEvent.id.desc())
        .limit(1)
    )
    return _as_utc(source_time or incident.created_at)


def find_possible_duplicate(
    db: Session,
    *,
    disaster_type: str,
    description: str,
    latitude: float,
    longitude: float,
    reported_at: datetime | None = None,
    settings: DuplicateDetectionSettings | None = None,
) -> DuplicateCandidate | None:
    config = settings or DuplicateDetectionSettings.from_environment()
    event_time = _as_utc(reported_at or datetime.now(timezone.utc))
    normalized_type = disaster_type.strip().lower()
    candidates = db.scalars(
        select(Incident)
        .where(func.lower(Incident.disaster_type) == normalized_type)
        .order_by(Incident.id)
    ).all()
    matches: list[DuplicateCandidate] = []
    for candidate in candidates:
        candidate_time = _incident_time(db, candidate)
        difference_minutes = abs((event_time - candidate_time).total_seconds()) / 60
        if difference_minutes > config.time_window_minutes:
            continue
        distance = estimate_distance_km(
            latitude, longitude, candidate.latitude, candidate.longitude
        )
        if distance > config.radius_km:
            continue
        similarity = _description_similarity(description, candidate.description)
        if similarity < config.description_similarity:
            continue
        reason = (
            f"Same disaster type; approximately {distance:.2f} km apart and "
            f"{difference_minutes:.1f} minutes apart; description similarity "
            f"{similarity:.0%} meets the {config.description_similarity:.0%} threshold."
        )
        matches.append(
            DuplicateCandidate(
                incident=candidate,
                distance_km=distance,
                description_similarity=similarity,
                time_difference_minutes=difference_minutes,
                reason=reason,
            )
        )
    if not matches:
        return None
    return max(
        matches,
        key=lambda item: (
            item.description_similarity,
            -item.distance_km,
            -item.time_difference_minutes,
            -item.incident.id,
        ),
    )

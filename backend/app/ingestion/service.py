import asyncio
import hashlib
import json
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.agents import estimate_distance_km
from app.data_classification import DataClassification
from app.database.models import Incident, IngestedEvent, IngestionSourceState
from app.ingestion.config import IngestionSettings
from app.ingestion.sources import (
    SOURCE_DESCRIPTIONS,
    SOURCE_DOCUMENTATION,
    SOURCE_NAMES,
    default_adapters,
)
from app.ingestion.types import NormalizedEvent, SourceBatch, SourceFeedError
from app.workflows.intelligence import analyze_incident


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _normalized_datetime(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc) if value is not None else None
    return value.astimezone(timezone.utc)


def _json_text(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True, default=str)


def _analysis_signature(event: NormalizedEvent) -> str:
    analysis_inputs = {
        "incident": event.analysis_data(),
        "source_confidence": event.source_confidence,
        "alert_level": event.alert_level,
        "magnitude": event.magnitude,
    }
    return hashlib.sha256(_json_text(analysis_inputs).encode("utf-8")).hexdigest()


def _serialize_analysis(incident_id: int, state: dict[str, Any]) -> dict[str, Any]:
    validation = state.get("validation")
    triage = state.get("triage")
    resources = state.get("resources", [])
    return {
        "incident_id": incident_id,
        "validation": validation.model_dump() if validation is not None else None,
        "triage": triage.model_dump() if triage is not None else None,
        "recommended_resources": [
            {
                "id": resource.id,
                "name": resource.name,
                "resource_type": resource.resource_type,
                "capacity": resource.capacity,
                "capability": resource.capability,
                "latitude": resource.latitude,
                "longitude": resource.longitude,
                "availability": resource.availability,
                "data_classification": resource.data_classification,
            }
            for resource in resources
        ],
        "resource_matching_reason": state.get("resource_reason", ""),
        "routing_estimates": state.get("routing_estimates", []),
        "dispatch_recommendation": state.get("dispatch"),
    }


def _safe_failure(source: str, error: Exception) -> str:
    if isinstance(error, httpx.TimeoutException):
        return f"{source} request timed out."
    if isinstance(error, httpx.ConnectError):
        return (
            f"{source} connection failed; check DNS, network access, TLS/proxy "
            "configuration, and provider availability."
        )
    if isinstance(error, httpx.RequestError):
        return (
            f"{source} network request failed ({type(error).__name__}); "
            "check connectivity and provider availability."
        )
    if isinstance(error, httpx.HTTPStatusError):
        return f"{source} returned HTTP {error.response.status_code}."
    if isinstance(error, SourceFeedError):
        return str(error)
    if isinstance(error, SQLAlchemyError):
        return f"Database persistence failed for {source}."
    return f"{source} ingestion failed ({type(error).__name__})."


class IngestionService:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: IngestionSettings,
        adapters: dict[str, Any] | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.settings = settings
        self.adapters = adapters or default_adapters()
        self._source_locks = {source: asyncio.Lock() for source in SOURCE_NAMES}
        self._scheduler_task: asyncio.Task[None] | None = None
        self._source_tasks: list[asyncio.Task[None]] = []
        self._stopping = asyncio.Event()

    @property
    def scheduler_running(self) -> bool:
        return self._scheduler_task is not None and not self._scheduler_task.done()

    def source_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "source": source,
                "description": SOURCE_DESCRIPTIONS[source],
                "documentation_url": SOURCE_DOCUMENTATION[source],
                "configured": self.settings.source_configured(source),
                "enabled": self.settings.source_enabled(source),
                "interval_seconds": self.settings.intervals[source],
                "configuration_required": (
                    "NASA_FIRMS_MAP_KEY"
                    if source == "nasa_firms"
                    and not self.settings.source_configured(source)
                    else None
                ),
            }
            for source in SOURCE_NAMES
        ]

    async def start(self) -> None:
        if not self.settings.enabled or self.scheduler_running:
            return
        self._stopping = asyncio.Event()
        self._scheduler_task = asyncio.create_task(
            self._run_scheduler(), name="disaster-ingestion-scheduler"
        )

    async def stop(self) -> None:
        if self._scheduler_task is None:
            return
        self._stopping.set()
        await self._scheduler_task
        self._scheduler_task = None

    async def _run_scheduler(self) -> None:
        self._source_tasks = [
            asyncio.create_task(
                self._poll_source(source),
                name=f"disaster-ingestion-{source}",
            )
            for source in SOURCE_NAMES
            if self.settings.source_enabled(source)
        ]
        if self._source_tasks:
            try:
                await asyncio.gather(*self._source_tasks)
            finally:
                for task in self._source_tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*self._source_tasks, return_exceptions=True)
                self._source_tasks = []

    async def _poll_source(self, source: str) -> None:
        while not self._stopping.is_set():
            try:
                await self.run_source(source)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                await asyncio.to_thread(
                    self._record_source_failure,
                    source,
                    _safe_failure(source, error),
                )
            try:
                await asyncio.wait_for(
                    self._stopping.wait(),
                    timeout=self.settings.intervals[source],
                )
            except asyncio.TimeoutError:
                continue

    async def run_once(self) -> dict[str, Any]:
        if not self.settings.enabled:
            return {
                "status": "disabled",
                "started_at": _now_utc(),
                "completed_at": _now_utc(),
                "sources": [
                    {
                        "source": source,
                        "status": "disabled",
                        "error": "Ingestion is disabled by configuration.",
                    }
                    for source in SOURCE_NAMES
                ],
            }
        async with AsyncExitStack() as stack:
            for source in SOURCE_NAMES:
                await stack.enter_async_context(self._source_locks[source])
            return await self._run_sources(list(SOURCE_NAMES))

    async def run_source(self, source: str) -> dict[str, Any]:
        if source not in self.adapters:
            raise ValueError(f"Unknown ingestion source: {source}")
        if not self.settings.source_enabled(source):
            return {
                "source": source,
                "status": "disabled",
                "error": self._disabled_reason(source),
                "events_fetched": 0,
                "incidents_created": 0,
                "incidents_updated": 0,
                "duplicates_skipped": 0,
                "records_skipped": 0,
            }
        async with self._source_locks[source]:
            result = await self._run_sources([source])
        return result["sources"][0]

    async def _run_sources(self, sources: list[str]) -> dict[str, Any]:
        started_at = _now_utc()
        disabled_results = {
            source: {
                "source": source,
                "status": "disabled",
                "error": self._disabled_reason(source),
                "events_fetched": 0,
                "incidents_created": 0,
                "incidents_updated": 0,
                "duplicates_skipped": 0,
                "records_skipped": 0,
                "analysis_failures": 0,
            }
            for source in sources
            if not self.settings.source_enabled(source)
        }
        active_sources = [
            source for source in sources if self.settings.source_enabled(source)
        ]
        timeout = httpx.Timeout(self.settings.timeout_seconds)
        fetched: list[tuple[SourceBatch | None, Exception | None]] = []
        if active_sources:
            async with httpx.AsyncClient(
                timeout=timeout,
                headers={"User-Agent": "DisasterReliefEngine/1.0"},
            ) as client:
                fetched = await asyncio.gather(
                    *(self._fetch_source(source, client) for source in active_sources)
                )

        results_by_source = dict(disabled_results)
        for source, (batch, error) in zip(active_sources, fetched):
            if error is not None:
                safe_error = _safe_failure(source, error)
                await asyncio.to_thread(
                    self._record_source_failure, source, safe_error
                )
                results_by_source[source] = {
                    "source": source,
                    "status": "error",
                    "error": safe_error,
                    "events_fetched": 0,
                    "incidents_created": 0,
                    "incidents_updated": 0,
                    "duplicates_skipped": 0,
                    "records_skipped": 0,
                    "analysis_failures": 0,
                }
                continue
            try:
                counts = await asyncio.to_thread(self._persist_batch, source, batch)
            except SQLAlchemyError as error:
                safe_error = _safe_failure(source, error)
                await asyncio.to_thread(
                    self._record_source_failure, source, safe_error
                )
                results_by_source[source] = {
                    "source": source,
                    "status": "error",
                    "error": safe_error,
                    "events_fetched": batch.fetched_count,
                    "incidents_created": 0,
                    "incidents_updated": 0,
                    "duplicates_skipped": 0,
                    "records_skipped": batch.skipped_count,
                    "analysis_failures": 0,
                }
                continue
            results_by_source[source] = {
                "source": source,
                "status": "success",
                "error": counts["error"],
                "events_fetched": batch.fetched_count,
                "incidents_created": counts["created"],
                "incidents_updated": counts["updated"],
                "duplicates_skipped": counts["duplicates"],
                "records_skipped": batch.skipped_count + counts["records_skipped"],
                "analysis_failures": counts["analysis_failures"],
            }

        source_results = [results_by_source[source] for source in sources]
        failures = sum(item["status"] == "error" for item in source_results)
        successes = sum(item["status"] == "success" for item in source_results)
        status_value = (
            "partial"
            if failures and successes
            else "error"
            if failures
            else "success"
        )
        return {
            "status": status_value,
            "started_at": started_at,
            "completed_at": _now_utc(),
            "sources": source_results,
        }

    async def _fetch_source(
        self, source: str, client: httpx.AsyncClient
    ) -> tuple[SourceBatch | None, Exception | None]:
        if not self.settings.source_enabled(source):
            return None, SourceFeedError(self._disabled_reason(source))
        try:
            return await self.adapters[source].fetch(client, self.settings), None
        except Exception as error:
            return None, error

    def _disabled_reason(self, source: str) -> str:
        if not self.settings.enabled:
            return "Ingestion is disabled by configuration."
        if source == "nasa_firms" and not self.settings.firms_map_key:
            return "NASA FIRMS is disabled because NASA_FIRMS_MAP_KEY is not configured."
        return f"{source} is disabled by configuration."

    def _record_source_failure(self, source: str, message: str) -> None:
        with self.session_factory() as session:
            state = session.get(IngestionSourceState, source)
            if state is None:
                state = IngestionSourceState(source=source)
                session.add(state)
            state.last_attempt_at = _now_utc()
            state.last_error = message[:255]
            state.events_fetched = 0
            state.incidents_created = 0
            state.incidents_updated = 0
            state.duplicates_skipped = 0
            state.records_skipped = 0
            session.commit()

    def _persist_batch(self, source: str, batch: SourceBatch) -> dict[str, Any]:
        counts = {
            "created": 0,
            "updated": 0,
            "duplicates": 0,
            "error": None,
            "records_skipped": 0,
            "analysis_failures": 0,
        }
        analysis_failures = 0
        with self.session_factory() as session:
            state = session.get(IngestionSourceState, source)
            if state is None:
                state = IngestionSourceState(source=source)
                session.add(state)
                session.flush()
            for event in batch.events:
                try:
                    outcome, analysis_failed = self._persist_event(session, event)
                    counts[outcome] += 1
                    analysis_failures += int(analysis_failed)
                except SQLAlchemyError:
                    session.rollback()
                    raise
                except (TypeError, ValueError, KeyError) as error:
                    session.rollback()
                    counts["records_skipped"] += 1
                    counts["error"] = (
                        f"{source} record could not be processed ({type(error).__name__})."
                    )
                    continue
            state.last_attempt_at = _now_utc()
            state.last_successful_fetch_at = _now_utc()
            state.events_fetched = batch.fetched_count
            state.incidents_created = counts["created"]
            state.incidents_updated = counts["updated"]
            state.duplicates_skipped = counts["duplicates"]
            state.records_skipped = batch.skipped_count + counts["records_skipped"]
            if analysis_failures:
                state.last_error = (
                    f"{analysis_failures} intelligence workflow(s) failed."
                )
            elif batch.skipped_count:
                state.last_error = (
                    f"Skipped {batch.skipped_count} malformed or unsupported record(s)."
                )
            else:
                state.last_error = counts["error"]
            counts["analysis_failures"] = analysis_failures
            if analysis_failures:
                counts["error"] = (
                    f"{analysis_failures} intelligence workflow(s) failed."
                )
            session.commit()
        return counts

    def _persist_event(
        self, session: Session, event: NormalizedEvent
    ) -> tuple[str, bool]:
        current_time = _now_utc()
        signature = _analysis_signature(event)
        metadata_json = _json_text(event.metadata)
        existing = session.scalar(
            select(IngestedEvent).where(
                IngestedEvent.source == event.source,
                IngestedEvent.source_event_id == event.source_event_id,
            )
        )
        if existing is not None:
            existing.last_fetched_at = current_time
            existing.metadata_json = metadata_json
            existing.source_updated_at = _normalized_datetime(event.source_updated_at)
            existing.event_time = _normalized_datetime(event.event_time)
            existing.source_event_url = event.source_event_url
            existing.source_confidence = event.source_confidence
            existing.alert_level = event.alert_level
            existing.magnitude = event.magnitude
            existing.data_classification = event.data_classification.value
            incident = session.get(Incident, existing.incident_id)
            if (
                incident is not None
                and event.data_classification is DataClassification.REAL_API
            ):
                incident.data_classification = event.data_classification.value
            changed = existing.analysis_signature != signature
            if changed and incident is not None:
                self._update_incident(incident, event)
                existing.analysis_signature = signature
                existing.analysis_status = "pending"
                existing.analysis_error = None
            retry_analysis = existing.analysis_json is None
            if incident is not None and (changed or retry_analysis):
                session.commit()
                analysis_failed = self._analyze_and_save(session, existing, incident, event)
                return ("updated" if changed else "duplicates", analysis_failed)
            session.commit()
            return "duplicates", False

        incident = self._find_correlated_incident(session, event)
        is_cross_source_duplicate = incident is not None
        if incident is None:
            incident = Incident(**{
                key: value
                for key, value in event.incident_data().items()
                if key != "immediate_danger"
            })
            session.add(incident)
            session.flush()
        elif event.data_classification is DataClassification.REAL_API:
            incident.data_classification = event.data_classification.value
        ingested = IngestedEvent(
            source=event.source,
            data_classification=event.data_classification.value,
            source_event_id=event.source_event_id,
            incident_id=incident.id,
            source_event_url=event.source_event_url,
            source_updated_at=_normalized_datetime(event.source_updated_at),
            event_time=_normalized_datetime(event.event_time),
            magnitude=event.magnitude,
            source_confidence=event.source_confidence,
            alert_level=event.alert_level,
            metadata_json=metadata_json,
            analysis_signature=signature,
            analysis_status="pending",
            ingested_at=current_time,
            last_fetched_at=current_time,
        )
        session.add(ingested)
        session.commit()
        if is_cross_source_duplicate:
            prior_analysis = session.scalar(
                select(IngestedEvent.analysis_json)
                .where(
                    IngestedEvent.incident_id == incident.id,
                    IngestedEvent.id != ingested.id,
                    IngestedEvent.analysis_json.is_not(None),
                )
                .limit(1)
            )
            if prior_analysis is not None:
                ingested.analysis_json = prior_analysis
                ingested.analysis_status = "complete"
                session.commit()
            return "duplicates", False
        analysis_failed = self._analyze_and_save(session, ingested, incident, event)
        return "created", analysis_failed

    @staticmethod
    def _update_incident(incident: Incident, event: NormalizedEvent) -> None:
        data = event.incident_data()
        for field in (
            "title",
            "description",
            "disaster_type",
            "severity",
            "urgency",
            "vulnerability",
            "latitude",
            "longitude",
            "people_affected",
        ):
            setattr(incident, field, data[field])

    def _analyze_and_save(
        self,
        session: Session,
        ingested: IngestedEvent,
        incident: Incident,
        event: NormalizedEvent,
    ) -> bool:
        try:
            state = analyze_incident(
                session,
                event.analysis_data(),
                resource_radius_km=self.settings.resource_radius_km,
            )
            ingested.analysis_json = _json_text(_serialize_analysis(incident.id, state))
            ingested.analysis_status = "complete"
            ingested.analysis_error = None
            session.commit()
            return False
        except Exception as error:
            session.rollback()
            refreshed = session.get(IngestedEvent, ingested.id)
            if refreshed is not None:
                refreshed.analysis_json = None
                refreshed.analysis_status = "failed"
                refreshed.analysis_error = (
                    f"Intelligence workflow failed ({type(error).__name__})."
                )
                session.commit()
            return True

    @staticmethod
    def _find_correlated_incident(
        session: Session, event: NormalizedEvent
    ) -> Incident | None:
        if (
            event.disaster_type != "earthquake"
            or event.magnitude is None
            or event.event_time is None
        ):
            return None
        candidates = session.execute(
            select(IngestedEvent, Incident)
            .join(Incident, Incident.id == IngestedEvent.incident_id)
            .where(
                IngestedEvent.source != event.source,
                IngestedEvent.event_time.is_not(None),
                Incident.disaster_type == "earthquake",
            )
        ).all()
        event_time = _normalized_datetime(event.event_time)
        for prior_event, incident in candidates:
            prior_time = _normalized_datetime(prior_event.event_time)
            if (
                prior_time is None
                or prior_event.magnitude is None
                or abs((prior_time - event_time).total_seconds()) > 600
                or abs(prior_event.magnitude - event.magnitude) > 0.1
            ):
                continue
            distance = estimate_distance_km(
                incident.latitude,
                incident.longitude,
                event.latitude,
                event.longitude,
            )
            if distance <= 5:
                return incident
        return None

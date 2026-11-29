import csv
import html
import io
import json
import math
import re
from urllib.parse import quote, urljoin, urlsplit
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.data_classification import DataClassification
from app.ingestion.config import IngestionSettings
from app.ingestion.types import NormalizedEvent, SourceBatch, SourceFeedError

USGS_URL = (
    "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
)
GDACS_URL = "https://www.gdacs.org/xml/rss.xml"
GDACS_ACCEPT = (
    "application/rss+xml, application/atom+xml, application/xml, text/xml"
)
EONET_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
FIRMS_API_URL = "https://firms.modaps.eosdis.nasa.gov/api/area"
FIRMS_INFO_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/"
SOURCE_NAMES = ("usgs", "gdacs", "nasa_firms", "nasa_eonet")
SOURCE_DESCRIPTIONS = {
    "usgs": "USGS magnitude 2.5+ earthquakes from the past day (GeoJSON).",
    "gdacs": "GDACS near-real-time global disaster alerts (RSS).",
    "nasa_firms": "NASA FIRMS satellite fire detections; hotspots are unconfirmed.",
    "nasa_eonet": "NASA EONET open natural-event reports within the configured recency window (v3 JSON).",
}
SOURCE_DOCUMENTATION = {
    "usgs": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php",
    "gdacs": "https://www.gdacs.org/xml/rss.xml",
    "nasa_firms": FIRMS_INFO_URL,
    "nasa_eonet": "https://eonet.gsfc.nasa.gov/docs/v3",
}


def _utc_datetime(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            return None
        try:
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    cleaned = value.strip()
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        for date_format in (
            "%a, %d %b %Y %H:%M:%S %Z",
            "%Y-%m-%d",
        ):
            try:
                parsed = datetime.strptime(cleaned, date_format).replace(
                    tzinfo=timezone.utc
                )
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _valid_coordinates(latitude: Any, longitude: Any) -> tuple[float, float] | None:
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(lat) or not math.isfinite(lon):
        return None
    if not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    return lat, lon


def _integer_population(value: Any) -> int | None:
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(amount) or amount <= 0:
        return None
    return max(1, math.ceil(amount))


def _severity_from_magnitude(magnitude: float | None) -> int:
    if magnitude is None:
        return 3
    if magnitude >= 6:
        return 5
    if magnitude >= 5:
        return 4
    if magnitude >= 4:
        return 3
    return 2


def _require_enabled(source: str, settings: IngestionSettings) -> None:
    if not settings.enabled:
        raise SourceFeedError(f"{source} is disabled by configuration.")


class UsgsAdapter:
    name = "usgs"

    async def fetch(
        self, client: httpx.AsyncClient, settings: IngestionSettings
    ) -> SourceBatch:
        _require_enabled(self.name, settings)
        response = await client.get(USGS_URL)
        response.raise_for_status()
        try:
            payload = response.json()
        except (json.JSONDecodeError, ValueError) as error:
            raise SourceFeedError("USGS returned invalid JSON.") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
            raise SourceFeedError("USGS response did not contain a GeoJSON feature list.")

        events: list[NormalizedEvent] = []
        skipped = 0
        for feature in payload["features"]:
            try:
                events.append(self._normalize(feature))
            except (KeyError, TypeError, ValueError, OverflowError):
                skipped += 1
        return SourceBatch(
            events=events,
            fetched_count=len(payload["features"]),
            skipped_count=skipped,
        )

    @staticmethod
    def _normalize(feature: Any) -> NormalizedEvent:
        if not isinstance(feature, dict):
            raise ValueError("Invalid USGS feature.")
        properties = feature.get("properties")
        geometry = feature.get("geometry")
        if not isinstance(properties, dict) or not isinstance(geometry, dict):
            raise ValueError("USGS feature is missing properties or geometry.")
        coordinates = geometry.get("coordinates")
        if not isinstance(coordinates, list) or len(coordinates) < 2:
            raise ValueError("USGS feature has no point coordinates.")
        lat_lon = _valid_coordinates(coordinates[1], coordinates[0])
        event_id = feature.get("id")
        if lat_lon is None or not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("USGS feature is missing an ID or valid coordinates.")

        magnitude_value = properties.get("mag")
        try:
            magnitude = float(magnitude_value) if magnitude_value is not None else None
        except (TypeError, ValueError):
            magnitude = None
        if magnitude is not None and not math.isfinite(magnitude):
            magnitude = None
        severity = _severity_from_magnitude(magnitude)
        tsunami = properties.get("tsunami") == 1
        alert = properties.get("alert")
        alert_text = str(alert).lower() if alert is not None else None
        title = str(properties.get("title") or properties.get("place") or "Earthquake")
        place = properties.get("place") or "location not specified"
        detail_parts = [f"USGS-reported earthquake near {place}."]
        if magnitude is not None:
            detail_parts.append(f"Reported magnitude: {magnitude:g}.")
        if tsunami:
            detail_parts.append("USGS tsunami flag is set.")

        metadata = {
            "magnitude": magnitude,
            "depth_km": coordinates[2] if len(coordinates) > 2 else None,
            "usgs_alert": alert,
            "significance": properties.get("sig"),
            "tsunami": tsunami,
            "unknown_fields": [
                "urgency",
                "vulnerability",
                "people_affected",
                "immediate_danger",
            ],
            "estimated_fields": ["severity", "urgency", "vulnerability", "people_affected"],
            "people_affected_note": "1 is a schema-compatible placeholder, not a reported count.",
        }
        immediate_danger = True if tsunami or alert_text == "red" else None
        if immediate_danger is not None:
            metadata["estimated_fields"].append("immediate_danger")
        return NormalizedEvent(
            source="usgs",
            source_event_id=event_id.strip(),
            source_event_url=properties.get("url"),
            source_updated_at=_utc_datetime(properties.get("updated")),
            event_time=_utc_datetime(properties.get("time")),
            title=title[:200],
            description=" ".join(detail_parts),
            disaster_type="earthquake",
            severity=severity,
            urgency=min(5, max(2, severity)),
            vulnerability=3,
            latitude=lat_lon[0],
            longitude=lat_lon[1],
            people_affected=1,
            immediate_danger=immediate_danger,
            source_confidence=None,
            alert_level=str(alert) if alert is not None else None,
            data_classification=DataClassification.REAL_API,
            metadata=metadata,
            magnitude=magnitude,
        )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1]


def _child(element: ET.Element, name: str) -> ET.Element | None:
    return next(
        (item for item in element.iter() if item is not element and _local_name(item.tag) == name),
        None,
    )


def _child_text(element: ET.Element, name: str) -> str | None:
    found = _child(element, name)
    if found is None or found.text is None:
        return None
    return found.text.strip() or None


def _parse_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _gdacs_response_details(response: httpx.Response) -> str:
    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip()
    content_type = content_type or "unknown"
    redirect_hops = []
    for item in response.history:
        location = item.headers.get("location")
        try:
            target_host = (
                urlsplit(urljoin(str(item.url), location)).hostname
                if location
                else None
            )
        except ValueError:
            target_host = None
        redirect_hops.append(
            f"HTTP {item.status_code} {item.url.host}"
            + (f" -> {target_host}" if target_host else "")
        )
    if not redirect_hops and response.is_redirect:
        location = response.headers.get("location")
        try:
            target_host = (
                urlsplit(urljoin(str(response.url), location)).hostname
                if location
                else None
            )
        except ValueError:
            target_host = None
        redirect_hops.append(
            f"HTTP {response.status_code} {response.url.host}"
            + (f" -> {target_host}" if target_host else "")
        )
    redirects = " -> ".join(redirect_hops) or "none"
    return f"content-type {content_type}; redirects {redirects}"


def _sanitized_html_preview(content: bytes) -> str:
    preview = content[:1024].decode("utf-8", errors="replace")
    preview = re.sub(r"<[^>]*>", " ", preview)
    preview = html.unescape(preview)
    preview = re.sub(r"https?://\S+", "[url]", preview)
    preview = re.sub(
        r"(?i)\b(api[_ -]?key|token|secret|password|authorization)\b[\s:=]+\S+",
        "[redacted]",
        preview,
    )
    preview = re.sub(r"\b[A-Za-z0-9._~+/-]{20,}\b", "[redacted]", preview)
    preview = re.sub(r"[\x00-\x1f\x7f]+", " ", preview)
    return " ".join(preview.split())[:120]


class GdacsAdapter:
    name = "gdacs"
    disaster_types = {
        "EQ": "earthquake",
        "FL": "flood",
        "WF": "wildfire",
        "TC": "storm",
        "TS": "storm",
        "LS": "landslide",
    }

    async def fetch(
        self, client: httpx.AsyncClient, settings: IngestionSettings
    ) -> SourceBatch:
        _require_enabled(self.name, settings)
        try:
            response = await client.get(
                GDACS_URL,
                headers={
                    "Accept": GDACS_ACCEPT,
                    "User-Agent": "DisasterReliefEngine/1.0",
                },
                timeout=httpx.Timeout(settings.timeout_seconds),
            )
        except httpx.TimeoutException as error:
            raise SourceFeedError(
                "GDACS request timed out; check endpoint availability and retry."
            ) from error
        except httpx.RequestError as error:
            raise SourceFeedError(
                "GDACS request failed; check network access and endpoint availability."
            ) from error

        content_type = response.headers.get("content-type", "").split(";", 1)[0]
        body_start = response.content[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
        is_html = content_type.strip().lower() == "text/html" or (
            b"<html" in body_start or b"<!doctype html" in body_start
        )
        response_details = _gdacs_response_details(response)
        if response.status_code == 429:
            raise SourceFeedError(
                f"GDACS rate limited the request (HTTP 429; {response_details})."
            )
        if not response.is_success:
            raise SourceFeedError(
                f"GDACS feed is unavailable (HTTP {response.status_code}; "
                f"{response_details}); "
                "check endpoint availability and network access."
            )

        if is_html:
            raise SourceFeedError(
                f"GDACS feed is unavailable: received HTML instead of XML "
                f"(HTTP {response.status_code}); {response_details}; "
                f"preview: {_sanitized_html_preview(response.content)}; "
                "check GDACS access and network policy."
            )
        try:
            root = ET.fromstring(response.content)
        except ET.ParseError as error:
            raise SourceFeedError("GDACS returned invalid XML.") from error

        root_name = _local_name(root.tag)
        if root_name == "rss":
            channel = next(
                (child for child in root if _local_name(child.tag) == "channel"),
                None,
            )
            if channel is None:
                raise SourceFeedError("GDACS RSS feed is missing its channel.")
            records = [
                child for child in channel if _local_name(child.tag) == "item"
            ]
        elif root_name == "feed":
            records = [
                child for child in root if _local_name(child.tag) == "entry"
            ]
        else:
            raise SourceFeedError("GDACS returned an unsupported XML feed format.")

        events: list[NormalizedEvent] = []
        skipped = 0
        for item in records:
            current = _child_text(item, "iscurrent")
            if current is not None and current.lower() == "false":
                skipped += 1
                continue
            try:
                events.append(self._normalize(item))
            except (KeyError, TypeError, ValueError):
                skipped += 1
        return SourceBatch(
            events=events, fetched_count=len(records), skipped_count=skipped
        )

    @classmethod
    def _normalize(cls, item: ET.Element) -> NormalizedEvent:
        event_type = (_child_text(item, "eventtype") or "").upper()
        disaster_type = cls.disaster_types.get(event_type)
        event_id = (
            _child_text(item, "eventid")
            or _child_text(item, "guid")
            or _child_text(item, "id")
        )
        episode_id = _child_text(item, "episodeid") or ""
        if disaster_type is None or not event_id:
            raise ValueError("Unsupported or unidentified GDACS event.")

        lat_text = _child_text(item, "lat")
        lon_text = _child_text(item, "long")
        if lat_text is None or lon_text is None:
            point = _child_text(item, "point")
            if point:
                parts = point.split()
                if len(parts) >= 2:
                    lat_text, lon_text = parts[0], parts[1]
        lat_lon = _valid_coordinates(lat_text, lon_text)
        if lat_lon is None:
            raise ValueError("GDACS event has invalid coordinates.")

        alert = _child_text(item, "alertlevel") or "unknown"
        alert_rank = {"green": 2, "orange": 4, "red": 5}.get(alert.lower(), 3)
        severity = alert_rank
        population_element = _child(item, "population")
        population = (
            _integer_population(population_element.attrib.get("value"))
            if population_element is not None
            else None
        )
        population = population or 1
        severity_element = _child(item, "severity")
        raw_severity = (
            {
                "value": severity_element.attrib.get("value"),
                "unit": severity_element.attrib.get("unit"),
                "description": severity_element.text.strip()
                if severity_element.text
                else None,
            }
            if severity_element is not None
            else None
        )
        title = _child_text(item, "title") or f"GDACS {disaster_type} alert"
        description = (
            _child_text(item, "description") or _child_text(item, "summary") or title
        )
        link_element = _child(item, "link")
        event_url = _child_text(item, "link")
        if event_url is None and link_element is not None:
            event_url = link_element.attrib.get("href")
        metadata = {
            "event_type": event_type,
            "episode_id": episode_id or None,
            "reported_severity": raw_severity,
            "reported_population": (
                population_element.attrib.get("value")
                if population_element is not None
                else None
            ),
            "country_or_region": _child_text(item, "country"),
            "unknown_fields": ["vulnerability", "immediate_danger"],
            "estimated_fields": [
                "severity",
                "urgency",
                "vulnerability",
                "immediate_danger",
            ],
        }
        if population == 1 and (
            population_element is None
            or _integer_population(population_element.attrib.get("value")) is None
        ):
            metadata["unknown_fields"].append("people_affected")
            metadata["estimated_fields"].append("people_affected")
            metadata["people_affected_note"] = (
                "1 is a schema-compatible placeholder, not a reported count."
            )
        source_id = f"{event_type}:{event_id}:{episode_id}".strip(":")
        return NormalizedEvent(
            source="gdacs",
            source_event_id=source_id,
            source_event_url=event_url,
            source_updated_at=_utc_datetime(
                _child_text(item, "datemodified") or _child_text(item, "updated")
            ),
            event_time=_utc_datetime(
                _child_text(item, "fromdate") or _child_text(item, "published")
            ),
            title=title[:200],
            description=description,
            disaster_type=disaster_type,
            severity=severity,
            urgency=alert_rank,
            vulnerability=3,
            latitude=lat_lon[0],
            longitude=lat_lon[1],
            people_affected=population,
            immediate_danger=True if alert.lower() == "red" else None,
            source_confidence=None,
            alert_level=alert,
            data_classification=DataClassification.REAL_API,
            metadata=metadata,
            magnitude=_parse_float(
                severity_element.attrib.get("value")
                if severity_element is not None and severity_element.attrib.get("unit") == "M"
                else None
            ),
        )


EONET_TYPES = {
    "wildfires": "wildfire",
    "wildfire": "wildfire",
    "severe storms": "storm",
    "severe storms (convective)": "storm",
    "severestorms": "storm",
    "floods": "flood",
    "flood": "flood",
    "earthquakes": "earthquake",
    "landslides": "landslide",
    "landslide": "landslide",
}


def _geometry_centroid(coordinates: Any) -> tuple[float, float] | None:
    positions: list[tuple[float, float]] = []

    def collect(value: Any) -> None:
        if not isinstance(value, (list, tuple)):
            return
        if (
            len(value) >= 2
            and isinstance(value[0], (int, float))
            and not isinstance(value[0], bool)
            and isinstance(value[1], (int, float))
            and not isinstance(value[1], bool)
        ):
            positions.append((float(value[0]), float(value[1])))
            return
        for item in value:
            collect(item)

    collect(coordinates)
    valid_positions = [
        position
        for position in positions
        if _valid_coordinates(position[1], position[0]) is not None
    ]
    if not valid_positions:
        return None
    return (
        sum(position[1] for position in valid_positions) / len(valid_positions),
        sum(position[0] for position in valid_positions) / len(valid_positions),
    )


class EonetAdapter:
    name = "nasa_eonet"

    async def fetch(
        self, client: httpx.AsyncClient, settings: IngestionSettings
    ) -> SourceBatch:
        _require_enabled(self.name, settings)
        response = await client.get(
            EONET_URL,
            params={
                "status": "open",
                "days": settings.eonet_recency_days,
                "limit": 500,
            },
        )
        response.raise_for_status()
        try:
            payload = response.json()
        except (json.JSONDecodeError, ValueError) as error:
            raise SourceFeedError("NASA EONET returned invalid JSON.") from error
        if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
            raise SourceFeedError("NASA EONET response did not contain an event list.")
        events: list[NormalizedEvent] = []
        skipped = 0
        recency_cutoff = datetime.now(timezone.utc) - timedelta(
            days=settings.eonet_recency_days
        )
        for item in payload["events"]:
            try:
                normalized = self._normalize(item)
                if (
                    normalized is None
                    or normalized.event_time is None
                    or normalized.event_time < recency_cutoff
                ):
                    skipped += 1
                else:
                    events.append(normalized)
            except (KeyError, TypeError, ValueError):
                skipped += 1
        return SourceBatch(
            events=events,
            fetched_count=len(payload["events"]),
            skipped_count=skipped,
        )

    @staticmethod
    def _normalize(item: Any) -> NormalizedEvent | None:
        if not isinstance(item, dict):
            raise ValueError("Invalid EONET event.")
        if "closed" in item and item["closed"] is not None:
            return None
        categories = item.get("categories")
        if not isinstance(categories, list) or not categories:
            return None
        category = categories[0]
        if not isinstance(category, dict):
            return None
        category_name = str(
            category.get("title") or category.get("id") or ""
        ).strip().lower()
        disaster_type = EONET_TYPES.get(category_name)
        if disaster_type is None:
            return None
        event_id = item.get("id")
        geometries = item.get("geometry")
        if not isinstance(event_id, str) or not isinstance(geometries, list):
            raise ValueError("EONET event is missing an ID or geometry.")
        chosen: tuple[datetime | None, tuple[float, float], bool] | None = None
        for geometry in geometries:
            if not isinstance(geometry, dict):
                continue
            centroid = _geometry_centroid(geometry.get("coordinates"))
            if centroid is None:
                continue
            date = _utc_datetime(geometry.get("date"))
            is_point = geometry.get("type") == "Point"
            if chosen is None or (date or datetime.min.replace(tzinfo=timezone.utc)) > (
                chosen[0] or datetime.min.replace(tzinfo=timezone.utc)
            ):
                chosen = (date, centroid, not is_point)
        if chosen is None:
            raise ValueError("EONET event has no usable coordinates.")
        event_time, (latitude, longitude), derived_coordinates = chosen
        title = str(item.get("title") or f"NASA EONET {disaster_type} event")
        description = str(item.get("description") or title)
        sources = item.get("sources") if isinstance(item.get("sources"), list) else []
        metadata = {
            "category": category,
            "sources": sources,
            "eonet_event_status": "open",
            "closed": item.get("closed"),
            "coordinates_are_estimated": derived_coordinates,
            "unknown_fields": [
                "severity",
                "urgency",
                "vulnerability",
                "people_affected",
                "immediate_danger",
            ],
            "estimated_fields": [
                "severity",
                "urgency",
                "vulnerability",
                "people_affected",
                "immediate_danger",
            ],
            "people_affected_note": "1 is a schema-compatible placeholder, not a reported count.",
        }
        return NormalizedEvent(
            source="nasa_eonet",
            source_event_id=event_id.strip(),
            source_event_url=item.get("link"),
            source_updated_at=event_time,
            event_time=event_time,
            title=title[:200],
            description=f"NASA EONET report; source information is unverified. {description}",
            disaster_type=disaster_type,
            severity=3,
            urgency=3,
            vulnerability=3,
            latitude=latitude,
            longitude=longitude,
            people_affected=1,
            immediate_danger=None,
            source_confidence=None,
            alert_level=None,
            data_classification=DataClassification.REAL_API,
            metadata=metadata,
        )


class FirmsAdapter:
    name = "nasa_firms"

    async def fetch(
        self, client: httpx.AsyncClient, settings: IngestionSettings
    ) -> SourceBatch:
        _require_enabled(self.name, settings)
        if not settings.firms_map_key:
            raise SourceFeedError(
                "NASA FIRMS is disabled because NASA_FIRMS_MAP_KEY is not configured."
            )
        map_key = quote(settings.firms_map_key, safe="")
        url = (
            f"{FIRMS_API_URL}/csv/{map_key}/"
            f"{settings.firms_product}/world/1"
        )
        response = await client.get(
            url, timeout=httpx.Timeout(settings.timeout_seconds)
        )
        response.raise_for_status()
        try:
            text = response.content.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text))
            rows = list(reader)
        except (UnicodeDecodeError, csv.Error) as error:
            raise SourceFeedError("NASA FIRMS returned invalid CSV.") from error
        required = {"latitude", "longitude", "acq_date", "acq_time"}
        headers = {
            str(name).strip().lower()
            for name in (reader.fieldnames or [])
            if name is not None
        }
        if not required.issubset(headers):
            raise SourceFeedError("NASA FIRMS CSV is missing required columns.")

        events: list[NormalizedEvent] = []
        skipped = 0
        for row in rows:
            try:
                events.append(self._normalize(row, settings.firms_product))
            except (KeyError, TypeError, ValueError):
                skipped += 1
        return SourceBatch(events=events, fetched_count=len(rows), skipped_count=skipped)

    @staticmethod
    def _normalize(row: dict[str, Any], product: str) -> NormalizedEvent:
        normalized_row = {
            str(key).strip().lower(): value for key, value in row.items() if key is not None
        }
        lat_lon = _valid_coordinates(
            normalized_row.get("latitude"), normalized_row.get("longitude")
        )
        if lat_lon is None:
            raise ValueError("FIRMS hotspot has invalid coordinates.")
        date_text = str(normalized_row.get("acq_date") or "").strip()
        time_text = str(normalized_row.get("acq_time") or "").strip().zfill(4)
        try:
            event_time = datetime.strptime(
                f"{date_text} {time_text}", "%Y-%m-%d %H%M"
            ).replace(tzinfo=timezone.utc)
        except ValueError as error:
            raise ValueError("FIRMS hotspot has invalid acquisition time.") from error

        satellite = str(
            normalized_row.get("satellite")
            or normalized_row.get("instrument")
            or product
        ).strip()
        latitude, longitude = lat_lon
        source_id = (
            f"{product}:{satellite}:{date_text}:{time_text}:"
            f"{latitude:.5f}:{longitude:.5f}"
        )
        confidence = str(normalized_row.get("confidence") or "").strip() or None
        title = f"Possible satellite fire detection at {latitude:.4f}, {longitude:.4f}"
        metadata = {
            "product": product,
            "satellite": satellite,
            "acquisition_time": event_time.isoformat(),
            "confidence": confidence,
            "brightness": normalized_row.get("bright_ti4")
            or normalized_row.get("bright_ti5"),
            "fire_radiative_power": normalized_row.get("frp"),
            "daynight": normalized_row.get("daynight"),
            "unknown_fields": [
                "confirmed_fire",
                "severity",
                "urgency",
                "vulnerability",
                "people_affected",
                "immediate_danger",
            ],
            "estimated_fields": [
                "severity",
                "urgency",
                "vulnerability",
                "people_affected",
            ],
            "people_affected_note": "1 is a schema-compatible placeholder, not a reported count.",
            "unconfirmed_hotspot": True,
        }
        return NormalizedEvent(
            source="nasa_firms",
            source_event_id=source_id,
            source_event_url=FIRMS_INFO_URL,
            source_updated_at=event_time,
            event_time=event_time,
            title=title[:200],
            description=(
                "NASA FIRMS satellite hotspot detection; this is unconfirmed and is "
                "not proof of a wildfire or an emergency incident."
            ),
            disaster_type="wildfire",
            severity=2,
            urgency=2,
            vulnerability=3,
            latitude=latitude,
            longitude=longitude,
            people_affected=1,
            immediate_danger=None,
            source_confidence=confidence,
            alert_level=None,
            data_classification=DataClassification.REAL_API,
            metadata=metadata,
        )


def default_adapters() -> dict[str, Any]:
    return {
        "usgs": UsgsAdapter(),
        "gdacs": GdacsAdapter(),
        "nasa_firms": FirmsAdapter(),
        "nasa_eonet": EonetAdapter(),
    }

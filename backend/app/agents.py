import math
import re
from typing import Any

from pydantic import BaseModel

from app.database.models import Resource
from app.ingestion.config import DEFAULT_RESOURCE_RADIUS_KM
from app.ingestion.types import (
    FieldConfidence,
    classify_field_confidence,
    field_confidence_warnings,
)

DISASTER_TYPES = {
    "cold_wave",
    "earthquake",
    "fire",
    "flood",
    "heatwave",
    "landslide",
    "storm",
    "wildfire",
}
INCIDENT_STATUSES = {"pending", "in_progress", "resolved", "cancelled"}
NEARBY_RESOURCE_RADIUS_KM = DEFAULT_RESOURCE_RADIUS_KM

RESOURCE_PRIORITY_BY_DISASTER = {
    "cold_wave": {
        "shelter": 0,
        "medical_team": 1,
        "generator": 2,
        "supply_truck": 3,
        "bus": 4,
    },
    "earthquake": {
        "rescue_team": 0,
        "search_and_rescue": 0,
        "medical_team": 1,
        "earthmover": 2,
        "earthmoving_team": 2,
        "helicopter": 3,
        "shelter": 4,
        "water_tanker": 5,
        "supply_truck": 5,
        "generator": 5,
        "communications": 6,
        "bus": 6,
    },
    "fire": {
        "fire_engine": 0,
        "fire_truck": 0,
        "firefighting_team": 0,
        "fire_fighting_team": 0,
        "fire_team": 0,
        "water_tender": 1,
        "water_tanker": 1,
        "rescue_team": 2,
        "search_and_rescue": 2,
        "medical_team": 3,
        "helicopter": 4,
        "shelter": 5,
        "communications": 6,
        "bus": 7,
    },
    "flood": {
        "boat": 0,
        "rescue_team": 1,
        "flood_rescue_team": 1,
        "water_rescue_team": 1,
        "search_and_rescue": 1,
        "medical_team": 2,
        "shelter": 3,
        "supply_truck": 4,
    },
    "heatwave": {
        "medical_team": 0,
        "water_tanker": 1,
        "shelter": 2,
        "generator": 3,
        "bus": 4,
    },
    "landslide": {
        "rescue_team": 0,
        "search_and_rescue": 0,
        "earthmover": 1,
        "earthmoving_team": 1,
        "medical_team": 2,
        "helicopter": 3,
        "shelter": 4,
        "bus": 5,
    },
    "storm": {
        "rescue_team": 0,
        "search_and_rescue": 0,
        "fire_engine": 1,
        "fire_truck": 1,
        "firefighting_team": 1,
        "fire_fighting_team": 1,
        "medical_team": 2,
        "shelter": 3,
        "generator": 4,
        "communications": 5,
        "supply_truck": 6,
        "helicopter": 7,
        "bus": 8,
    },
    "wildfire": {
        "fire_engine": 0,
        "fire_truck": 0,
        "firefighting_team": 0,
        "fire_fighting_team": 0,
        "fire_team": 0,
        "water_tender": 1,
        "water_tanker": 1,
        "rescue_team": 2,
        "search_and_rescue": 2,
        "medical_team": 3,
        "helicopter": 4,
        "shelter": 5,
        "communications": 6,
        "bus": 7,
    },
}
CAPABILITY_KEYWORDS_BY_DISASTER = {
    "flood": {
        "boat": ("floodwater", "water rescue", "flood rescue", "boat", "water transport"),
        "rescue_team": ("water rescue", "flood rescue", "swift water", "search and rescue"),
        "flood_rescue_team": ("water rescue", "flood rescue", "swift water"),
        "water_rescue_team": ("water rescue", "flood rescue", "swift water"),
        "search_and_rescue": ("water rescue", "flood rescue", "swift water", "search and rescue"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
        "shelter": ("shelter", "temporary", "evacuation"),
        "supply_truck": ("food", "supply", "relief"),
    },
    "earthquake": {
        "rescue_team": ("search and rescue", "urban search", "rubble rescue", "structural rescue"),
        "search_and_rescue": ("search and rescue", "urban search", "rubble rescue", "structural rescue"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
        "earthmover": ("debris", "earthmoving", "rubble"),
        "earthmoving_team": ("debris", "earthmoving", "rubble"),
    },
    "wildfire": {
        "fire_engine": ("firefighting", "fire fighting", "fire suppression", "wildfire"),
        "fire_truck": ("firefighting", "fire fighting", "fire suppression", "wildfire"),
        "firefighting_team": ("firefighting", "fire fighting", "fire suppression", "wildfire"),
        "fire_fighting_team": ("firefighting", "fire fighting", "fire suppression", "wildfire"),
        "fire_team": ("firefighting", "fire fighting", "fire suppression", "wildfire"),
        "water_tender": ("fire suppression", "water tender", "wildfire"),
        "water_tanker": ("fire suppression", "water tender", "wildfire"),
        "rescue_team": ("search and rescue", "evacuation", "rescue"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
    },
    "fire": {
        "fire_engine": ("firefighting", "fire fighting", "fire suppression", "fire"),
        "fire_truck": ("firefighting", "fire fighting", "fire suppression", "fire"),
        "firefighting_team": ("firefighting", "fire fighting", "fire suppression", "fire"),
        "fire_fighting_team": ("firefighting", "fire fighting", "fire suppression", "fire"),
        "fire_team": ("firefighting", "fire fighting", "fire suppression", "fire"),
        "water_tender": ("fire suppression", "water tender", "fire"),
        "water_tanker": ("fire suppression", "water tender", "fire"),
        "rescue_team": ("search and rescue", "evacuation", "rescue"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
    },
    "landslide": {
        "rescue_team": ("search and rescue", "landslide rescue", "structural rescue"),
        "search_and_rescue": ("search and rescue", "landslide rescue", "structural rescue"),
        "earthmover": ("debris", "earthmoving", "rubble"),
        "earthmoving_team": ("debris", "earthmoving", "rubble"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
    },
    "heatwave": {
        "medical_team": ("first aid", "triage", "medical", "clinic", "heat"),
        "water_tanker": ("potable water", "water delivery", "drinking water"),
        "shelter": ("cooling", "shelter", "temporary"),
    },
    "cold_wave": {
        "shelter": ("warm", "cold-weather shelter", "temporary shelter"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
        "generator": ("emergency power", "generator"),
    },
    "storm": {
        "rescue_team": ("search and rescue", "storm rescue", "evacuation"),
        "search_and_rescue": ("search and rescue", "storm rescue", "evacuation"),
        "fire_engine": ("firefighting", "fire fighting", "fire suppression"),
        "fire_truck": ("firefighting", "fire fighting", "fire suppression"),
        "firefighting_team": ("firefighting", "fire fighting", "fire suppression"),
        "fire_fighting_team": ("firefighting", "fire fighting", "fire suppression"),
        "medical_team": ("first aid", "triage", "medical", "clinic"),
        "communications": ("radio", "communications", "network"),
    },
}


class ValidationResult(BaseModel):
    is_valid: bool
    errors: list[str]
    warnings: list[str]


class TriageResult(BaseModel):
    priority: str
    recommended_severity: int | None
    reasoning: str


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_incident(incident: dict[str, Any]) -> ValidationResult:
    errors: list[str] = []
    warnings: list[str] = []
    confidence = _incident_field_confidence(incident)
    supplied_warnings = incident.get("confidence_warnings")
    if isinstance(supplied_warnings, list):
        warnings.extend(
            warning for warning in supplied_warnings if isinstance(warning, str)
        )
    else:
        warnings.extend(
            field_confidence_warnings(confidence, incident.get("source_metadata"))
        )

    required_text_fields = ("title", "description", "disaster_type")
    for field in required_text_fields:
        value = incident.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is required and must not be empty.")

    disaster_type = incident.get("disaster_type")
    if isinstance(disaster_type, str) and disaster_type.strip():
        if disaster_type.strip().lower() not in DISASTER_TYPES:
            errors.append(
                f"disaster_type must be one of: {', '.join(sorted(DISASTER_TYPES))}."
            )

    for field in ("severity", "urgency", "vulnerability"):
        value = incident.get(field)
        if value is None and confidence[field] == "unknown":
            continue
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{field} is required and must be an integer from 1 to 5.")
        elif not 1 <= value <= 5:
            errors.append(f"{field} must be between 1 and 5.")

    people_affected = incident.get("people_affected")
    if people_affected is None and confidence["people_affected"] == "unknown":
        pass
    elif not isinstance(people_affected, int) or isinstance(people_affected, bool):
        errors.append("people_affected is required and must be a positive integer.")
    elif people_affected <= 0:
        errors.append("people_affected must be greater than zero.")

    people_trapped = incident.get("people_trapped")
    if people_trapped is not None:
        if not isinstance(people_trapped, int) or isinstance(people_trapped, bool):
            errors.append("people_trapped must be a non-negative integer when provided.")
        elif people_trapped < 0:
            errors.append("people_trapped must be a non-negative integer.")
        elif isinstance(people_affected, int) and people_trapped > people_affected:
            errors.append("people_trapped cannot exceed people_affected.")

    for field, minimum, maximum in (
        ("latitude", -90, 90),
        ("longitude", -180, 180),
    ):
        value = incident.get(field)
        if not _is_number(value) or not math.isfinite(value):
            errors.append(f"{field} is required and must be a finite number.")
        elif not minimum <= value <= maximum:
            errors.append(f"{field} must be between {minimum} and {maximum}.")

    status = incident.get("status", "pending")
    if not isinstance(status, str) or status.lower() not in INCIDENT_STATUSES:
        errors.append(f"status must be one of: {', '.join(sorted(INCIDENT_STATUSES))}.")

    immediate_danger = incident.get("immediate_danger")
    if immediate_danger is not None and not isinstance(immediate_danger, bool):
        errors.append("immediate_danger must be a boolean when provided.")
    elif immediate_danger is not None and isinstance(incident.get("urgency"), int):
        if immediate_danger is False and incident["urgency"] >= 4:
            warnings.append(
                "immediate_danger is false despite an urgency rating of 4 or 5."
            )
        elif immediate_danger is True and incident["urgency"] <= 2:
            warnings.append(
                "immediate_danger is true despite an urgency rating of 1 or 2."
            )

    return ValidationResult(is_valid=not errors, errors=errors, warnings=warnings)


def triage_incident(incident: dict[str, Any]) -> TriageResult:
    confidence = _incident_field_confidence(incident)
    severity_value = incident.get("severity")
    urgency_value = incident.get("urgency")
    vulnerability_value = incident.get("vulnerability")
    affected = incident.get("people_affected")
    people_trapped = incident.get("people_trapped", 0)
    immediate_danger = incident.get("immediate_danger")
    severity = severity_value if isinstance(severity_value, int) else 0
    urgency = urgency_value if isinstance(urgency_value, int) else 0
    vulnerability = (
        vulnerability_value if isinstance(vulnerability_value, int) else 0
    )
    severity_points = severity * 2 if confidence["severity"] != "unknown" else 0
    urgency_points = urgency * 2 if confidence["urgency"] != "unknown" else 0
    vulnerability_points = (
        vulnerability if confidence["vulnerability"] != "unknown" else 0
    )
    population_known = (
        isinstance(affected, int)
        and not isinstance(affected, bool)
        and confidence["people_affected"] != "unknown"
    )
    population_points = (
        6 if affected >= 100 else 4 if affected >= 25 else 2 if affected >= 5 else 0
    ) if population_known else 0
    trapped_points = (
        min(6, people_trapped * 2)
        if isinstance(people_trapped, int) and not isinstance(people_trapped, bool)
        else 0
    )
    danger_points = (
        4
        if immediate_danger is True
        and confidence["immediate_danger"] != "unknown"
        else 0
    )
    score = (
        severity_points
        + urgency_points
        + vulnerability_points
        + population_points
        + trapped_points
        + danger_points
    )

    priority_unassessed = (
        confidence["severity"] == "unknown" or confidence["urgency"] == "unknown"
    )
    if priority_unassessed:
        priority = "UNASSESSED"
    elif score >= 20:
        priority = "P1"
    elif score >= 15:
        priority = "P2"
    elif score >= 10:
        priority = "P3"
    else:
        priority = "P4"

    if confidence["severity"] == "unknown":
        score_detail = "severity is unknown and was excluded"
    elif confidence["severity"] == "estimated":
        score_detail = "severity is estimated"
    else:
        score_detail = "severity is source-reported"
    if confidence["urgency"] == "unknown":
        score_detail += "; urgency is unknown and was excluded"
    elif confidence["urgency"] == "estimated":
        score_detail += "; urgency is estimated"
    else:
        score_detail += "; urgency is source-reported"
    population_detail = (
        f"population contributes {population_points}"
        if population_known
        else "population was excluded because people_affected is unknown"
    )
    danger_detail = (
        f"immediate danger contributes {danger_points}"
        if confidence["immediate_danger"] != "unknown"
        else "immediate danger was unknown and no danger points were inferred"
    )

    reasoning = (
        f"Score {score}: {score_detail}; severity contributes {severity_points} "
        f"(severity x2), urgency contributes {urgency_points} (urgency x2), "
        f"vulnerability contributes {vulnerability_points}, {population_detail}, "
        f"people trapped contribute {trapped_points}, and {danger_detail}. "
        "Priority thresholds: P1 >= 20, P2 >= 15, P3 >= 10, otherwise P4. "
    )
    if priority_unassessed:
        reasoning += (
            "Priority is unassessed because severity or urgency is unknown. "
        )
    elif confidence["severity"] == "estimated" or confidence["urgency"] == "estimated":
        reasoning += "Priority is provisional because severity or urgency is estimated. "
    reasoning += (
        "Recommended severity is not presented when its value is unknown; "
        "priority is a separate assessment."
    )
    return TriageResult(
        priority=priority,
        recommended_severity=(
            severity_value if confidence["severity"] != "unknown" else None
        ),
        reasoning=reasoning,
    )


def _incident_field_confidence(
    incident: dict[str, Any],
) -> dict[str, FieldConfidence]:
    supplied = incident.get("field_confidence")
    defaults = classify_field_confidence(incident)
    if not isinstance(supplied, dict):
        return defaults
    return {
        field: supplied[field]
        if supplied.get(field) in {"reported", "estimated", "unknown"}
        else defaults[field]
        for field in defaults
    }


def match_resources(
    incident: dict[str, Any],
    resources: list[Resource],
    nearby_radius_km: float = NEARBY_RESOURCE_RADIUS_KM,
) -> tuple[list[Resource], str]:
    if not math.isfinite(nearby_radius_km) or nearby_radius_km <= 0:
        raise ValueError("nearby_radius_km must be a positive finite number.")

    disaster_type = incident["disaster_type"].strip().lower()
    type_ranks = RESOURCE_PRIORITY_BY_DISASTER[disaster_type]
    capability_keywords = CAPABILITY_KEYWORDS_BY_DISASTER.get(disaster_type, {})

    def normalized_type(resource_type: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", resource_type.strip().lower()).strip("_")

    def suitability(resource: Resource) -> tuple[int, int] | None:
        resource_type = normalized_type(resource.resource_type)
        capability = re.sub(r"[^a-z0-9]+", " ", resource.capability.lower()).strip()
        direct_rank = type_ranks.get(resource_type)
        capability_matches = [
            (type_ranks[role], capability_rank)
            for role, keywords in capability_keywords.items()
            if role in type_ranks
            for capability_rank, keyword in enumerate(keywords)
            if re.sub(r"[^a-z0-9]+", " ", keyword).strip() in capability
        ]
        if direct_rank is not None:
            keywords = capability_keywords.get(resource_type, ())
            direct_keywords = [
                capability_rank
                for capability_rank, keyword in enumerate(keywords)
                if re.sub(r"[^a-z0-9]+", " ", keyword).strip() in capability
            ]
            capability_rank = min(
                direct_keywords,
                default=len(keywords) if keywords else 0,
            )
            return direct_rank, capability_rank
        if capability_matches:
            return min(capability_matches)
        return None

    if not resources:
        return [], "No resources are registered in the database."

    compatible = [
        (resource, suitability(resource))
        for resource in resources
    ]
    compatible = [
        (resource, ranking)
        for resource, ranking in compatible
        if ranking is not None
    ]
    if not compatible:
        return [], "No database resources have a type or capability suitable for this disaster."

    available = [
        (resource, ranking)
        for resource, ranking in compatible
        if resource.availability and resource.capacity > 0
    ]
    if not available:
        return [], "Compatible resource types exist, but none are available with positive capacity."

    distances = {
        resource.id: estimate_distance_km(
            incident["latitude"],
            incident["longitude"],
            resource.latitude,
            resource.longitude,
        )
        for resource, _ in available
    }
    nearby = [
        (resource, ranking)
        for resource, ranking in available
        if distances[resource.id] <= nearby_radius_km
    ]
    if not nearby:
        nearest_distance = min(distances.values())
        return [], (
            f"No nearby suitable resource was found within {nearby_radius_km:g} km. "
            f"The nearest compatible available resource is {nearest_distance:.2f} km away; "
            "distant resources are not recommended as nearby assistance."
        )

    nearby.sort(
        key=lambda item: (
            item[1][0],
            item[1][1],
            -item[0].capacity,
            distances[item[0].id],
            item[0].id,
        )
    )
    return [resource for resource, _ in nearby], (
        f"Found {len(nearby)} compatible resource(s) within {nearby_radius_km:g} km. "
        "Ordered by incident suitability, capability, capacity, then estimated "
        "straight-line distance; unavailable, zero-capacity, and distant resources are excluded."
    )


def estimate_distance_km(
    latitude_a: float, longitude_a: float, latitude_b: float, longitude_b: float
) -> float:
    coordinates = (latitude_a, longitude_a, latitude_b, longitude_b)
    if not all(math.isfinite(value) for value in coordinates):
        raise ValueError("Coordinates must be finite numbers.")
    if not -90 <= latitude_a <= 90 or not -90 <= latitude_b <= 90:
        raise ValueError("Latitude must be between -90 and 90.")
    if not -180 <= longitude_a <= 180 or not -180 <= longitude_b <= 180:
        raise ValueError("Longitude must be between -180 and 180.")

    earth_radius_km = 6371.0
    lat_a, lat_b = math.radians(latitude_a), math.radians(latitude_b)
    delta_lat = math.radians(latitude_b - latitude_a)
    delta_lon = math.radians(longitude_b - longitude_a)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(min(1.0, haversine)))


def estimate_resource_routes(
    incident: dict[str, Any], resources: list[Resource]
) -> list[dict[str, Any]]:
    return [
        {
            "resource_id": resource.id,
            "distance_km": round(
                estimate_distance_km(
                    incident["latitude"],
                    incident["longitude"],
                    resource.latitude,
                    resource.longitude,
                ),
                2,
            ),
            "method": "Estimated straight-line distance (Haversine); not a road route.",
        }
        for resource in resources
    ]


def coordinate_dispatch_recommendation(
    priority: str,
    routing_estimates: list[dict[str, Any]],
    resource_reason: str,
) -> dict[str, Any]:
    resource_ids = [estimate["resource_id"] for estimate in routing_estimates]
    if resource_ids:
        message = (
            f"{priority} recommendation: review the listed compatible available resources "
            "in suitability order (distance breaks ties). No emergency resources have "
            "been assigned or dispatched."
        )
    else:
        message = (
            f"{priority} recommendation: {resource_reason} No emergency resources "
            "have been assigned or dispatched."
        )
    return {
        "recommendation": message,
        "recommended_resource_ids": resource_ids,
        "dispatch_performed": False,
    }

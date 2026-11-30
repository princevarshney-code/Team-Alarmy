import pytest
from fastapi.testclient import TestClient

from app.agents import (
    coordinate_dispatch_recommendation,
    estimate_distance_km,
    estimate_resource_routes,
    match_resources,
    triage_incident,
    validate_incident,
)
from app.database.models import Resource
from app.ingestion.types import classify_field_confidence, field_confidence_warnings
from app.main import create_app
from tests.auth_helpers import authenticate_client


def valid_incident(**overrides):
    return {
        "title": "Fictional flood alert",
        "description": "A simulated flood incident for testing.",
        "disaster_type": "flood",
        "severity": 5,
        "urgency": 5,
        "vulnerability": 4,
        "latitude": 12.5,
        "longitude": 45.25,
        "people_affected": 180,
        "status": "pending",
        "immediate_danger": True,
    } | overrides


def resource(resource_id, resource_type, **overrides):
    data = {
        "id": resource_id,
        "name": f"Fictional {resource_type}",
        "resource_type": resource_type,
        "latitude": 12.0,
        "longitude": 45.0,
        "capacity": 10,
        "availability": True,
        "capability": "Simulated response capability",
    } | overrides
    return Resource(**data)


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        authenticate_client(test_client)
        yield test_client


def test_validation_reports_missing_fields_and_invalid_values():
    result = validate_incident(
        valid_incident(disaster_type="unknown", severity=6, latitude=91, status="active")
    )
    assert result.is_valid is False
    assert len(result.errors) == 4
    assert result.warnings == []

    missing = validate_incident({})
    assert missing.is_valid is False
    assert any("title" in error for error in missing.errors)
    assert any("latitude" in error for error in missing.errors)
    assert any("people_affected is unknown" in warning for warning in missing.warnings)

    inconsistent = validate_incident(valid_incident(immediate_danger=False))
    assert inconsistent.is_valid is True
    assert any("despite an urgency rating" in warning for warning in inconsistent.warnings)

    trapped_exceeds_affected = validate_incident(
        valid_incident(people_affected=2, people_trapped=3)
    )
    assert trapped_exceeds_affected.is_valid is False
    assert any("cannot exceed people_affected" in error for error in trapped_exceeds_affected.errors)


def test_missing_people_affected_is_unknown_and_excluded_from_triage():
    incident = valid_incident(people_affected=None, immediate_danger=None)
    confidence = classify_field_confidence(incident)
    incident["field_confidence"] = confidence
    incident["confidence_warnings"] = field_confidence_warnings(confidence)

    validation = validate_incident(incident)
    triage = triage_incident(incident)

    assert validation.is_valid is True
    assert any("people_affected is unknown" in warning for warning in validation.warnings)
    assert "population was excluded" in triage.reasoning
    assert "no danger points were inferred" in triage.reasoning


def test_placeholder_population_is_not_treated_as_a_reported_count():
    incident = valid_incident(people_affected=1)
    metadata = {
        "unknown_fields": ["people_affected"],
        "estimated_fields": ["people_affected"],
        "people_affected_note": (
            "1 is a schema-compatible placeholder, not a reported count."
        ),
    }
    confidence = classify_field_confidence(incident, metadata)
    incident["field_confidence"] = confidence
    incident["confidence_warnings"] = field_confidence_warnings(
        confidence, metadata
    )

    validation = validate_incident(incident)
    triage = triage_incident(incident)

    assert confidence["people_affected"] == "unknown"
    assert (
        "people_affected is unknown; no population count was reported by the source."
        in validation.warnings
    )
    assert "population was excluded" in triage.reasoning
    assert "population contributes 0" not in triage.reasoning


def test_validation_and_triage_distinguish_reported_and_estimated_fields():
    incident = valid_incident()
    metadata = {"estimated_fields": ["urgency"]}
    confidence = classify_field_confidence(incident, metadata)
    incident["field_confidence"] = confidence
    incident["confidence_warnings"] = field_confidence_warnings(
        confidence, metadata
    )

    validation = validate_incident(incident)
    triage = triage_incident(incident)

    assert confidence["severity"] == "reported"
    assert confidence["urgency"] == "estimated"
    assert any("urgency is estimated" in warning for warning in validation.warnings)
    assert "severity is source-reported" in triage.reasoning
    assert "urgency is estimated" in triage.reasoning
    assert "Priority is provisional" in triage.reasoning


def test_unknown_severity_prevents_a_confident_priority_assignment():
    incident = valid_incident(severity=None)
    confidence = classify_field_confidence(incident)
    incident["field_confidence"] = confidence
    incident["confidence_warnings"] = field_confidence_warnings(confidence)

    validation = validate_incident(incident)
    triage = triage_incident(incident)

    assert validation.is_valid is True
    assert triage.priority == "UNASSESSED"
    assert triage.recommended_severity is None
    assert "severity or urgency is unknown" in triage.reasoning


def test_triage_assigns_high_and_low_priority_consistently():
    high = triage_incident(valid_incident())
    low = triage_incident(
        valid_incident(
            disaster_type="cold_wave",
            severity=1,
            urgency=1,
            vulnerability=1,
            people_affected=1,
            immediate_danger=False,
        )
    )
    assert high.priority == "P1"
    assert high.recommended_severity == 5
    assert "Score" in high.reasoning
    assert low.priority == "P4"
    assert low.recommended_severity == 1


def test_triage_assigns_all_priority_bands_and_preserves_reported_severity():
    p1_incident = valid_incident(
        severity=1,
        urgency=2,
        vulnerability=4,
        people_affected=189,
        immediate_danger=True,
    )
    p1 = triage_incident(p1_incident)
    without_immediate_danger = triage_incident(
        p1_incident | {"immediate_danger": False}
    )
    trapped_people = triage_incident(
        p1_incident | {"immediate_danger": False, "people_trapped": 2}
    )
    p2 = triage_incident(
        valid_incident(
            severity=3,
            urgency=3,
            vulnerability=2,
            people_affected=25,
            immediate_danger=False,
        )
    )
    p3 = triage_incident(
        valid_incident(
            severity=2,
            urgency=2,
            vulnerability=2,
            people_affected=20,
            immediate_danger=False,
        )
    )

    assert p1.priority == "P1"
    assert p1.recommended_severity == 1
    assert without_immediate_danger.priority == "P2"
    assert trapped_people.priority == "P1"
    assert p2.priority == "P2"
    assert p3.priority == "P3"


def test_resource_matching_uses_type_and_availability():
    available = resource(1, "rescue_team")
    unavailable = resource(2, "boat", availability=False)
    incompatible = resource(3, "generator")
    matches, reason = match_resources(
        valid_incident(), [available, unavailable, incompatible]
    )
    assert [item.id for item in matches] == [1]
    assert "Found 1 compatible resource(s)" in reason

    none, reason = match_resources(valid_incident(), [unavailable, incompatible])
    assert none == []
    assert "none are available" in reason


def test_flood_resources_rank_suitability_before_distance_and_filter_unusable():
    incident = valid_incident(latitude=27.796, longitude=78.8337)
    resources = [
        resource(
            1,
            "boat",
            latitude=27.9,
            longitude=78.9,
            capacity=12,
            capability="Floodwater transport",
        ),
        resource(
            2,
            "boat",
            latitude=27.81,
            longitude=78.84,
            capacity=12,
            capability="Floodwater transport",
        ),
        resource(
            11,
            "boat",
            latitude=27.91,
            longitude=78.95,
            capacity=24,
            capability="Floodwater transport",
        ),
        resource(
            3,
            "rescue_team",
            latitude=27.8,
            longitude=78.8,
            capability="Urban search and rescue",
        ),
        resource(4, "rescue_team", latitude=27.8, longitude=78.8, capability="Water rescue"),
        resource(5, "medical_team", latitude=27.8, longitude=78.8, capability="First aid and triage"),
        resource(6, "shelter", latitude=27.8, longitude=78.8, capability="Temporary shelter"),
        resource(7, "supply_truck", latitude=27.8, longitude=78.8, capability="Food and supply delivery"),
        resource(8, "boat", latitude=27.8, longitude=78.8, availability=False),
        resource(9, "boat", latitude=27.8, longitude=78.8, capacity=0),
        resource(10, "helicopter", latitude=27.8, longitude=78.8),
    ]

    matches, reason = match_resources(incident, resources)
    estimates = estimate_resource_routes(incident, matches)

    assert [item.id for item in matches] == [11, 2, 1, 4, 3, 5, 6, 7]
    assert [item["resource_id"] for item in estimates] == [item.id for item in matches]
    assert estimates[0]["distance_km"] > estimates[1]["distance_km"]
    assert "suitability" in reason
    assert all(item.id not in {8, 9, 10} for item in matches)


def test_resource_matching_works_at_different_global_coordinates():
    london_incident = valid_incident(
        latitude=51.5074, longitude=-0.1278, immediate_danger=False
    )
    london_boat = resource(
        1,
        "boat",
        latitude=51.5155,
        longitude=-0.09,
        capability="Floodwater transport",
    )
    london_matches, _ = match_resources(london_incident, [london_boat])
    london_distance = estimate_resource_routes(london_incident, london_matches)[0][
        "distance_km"
    ]

    new_york_incident = london_incident | {
        "latitude": 40.7128,
        "longitude": -74.006,
    }
    new_york_boat = resource(
        2,
        "boat",
        latitude=40.72,
        longitude=-74.0,
        capability="Floodwater transport",
    )
    new_york_matches, _ = match_resources(new_york_incident, [new_york_boat])
    new_york_distance = estimate_resource_routes(new_york_incident, new_york_matches)[
        0
    ]["distance_km"]
    london_to_new_york = estimate_resource_routes(new_york_incident, [london_boat])[0][
        "distance_km"
    ]

    assert london_matches == [london_boat]
    assert new_york_matches == [new_york_boat]
    assert 0 < london_distance < 10
    assert 0 < new_york_distance < 10
    assert london_to_new_york > 5000


def test_far_resources_are_not_recommended_as_nearby():
    incident = valid_incident(latitude=40.7128, longitude=-74.006)
    remote_boat = resource(
        1,
        "boat",
        latitude=35.6762,
        longitude=139.6503,
        capability="Floodwater transport",
    )

    matches, reason = match_resources(incident, [remote_boat])

    assert matches == []
    assert "No nearby suitable resource was found within 100 km" in reason
    assert "distant resources are not recommended" in reason


def test_configured_service_radius_is_enforced_by_intelligence_api(monkeypatch):
    monkeypatch.setenv("DISASTER_RESOURCE_RADIUS_KM", "25")
    application = create_app("sqlite://", enable_ingestion=False)

    with TestClient(application) as client:
        authenticate_client(client)
        response = client.post(
            "/api/resources",
            json={
                "name": "Fictional nearby test boat",
                "resource_type": "boat",
                "latitude": 0.0,
                "longitude": 0.5,
                "capacity": 4,
                "availability": True,
                "capability": "Floodwater transport",
            },
        )
        assert response.status_code == 201
        analysis = client.post(
            "/intelligence/analyze",
            json={
                "incident": valid_incident(
                    latitude=0.0,
                    longitude=0.0,
                    immediate_danger=False,
                )
            },
        )

    assert analysis.status_code == 200
    result = analysis.json()
    assert result["recommended_resources"] == []
    assert "within 25 km" in result["resource_matching_reason"]
    assert result["dispatch_recommendation"]["dispatch_performed"] is False


@pytest.mark.parametrize(
    ("disaster_type", "resource_type", "capability"),
    [
        ("fire", "fire_truck", "Fire suppression"),
        ("wildfire", "fire_truck", "Wildfire fire suppression"),
        ("fire", "field_team", "Firefighting crew"),
        ("wildfire", "field_team", "Wildfire firefighting crew"),
        ("earthquake", "search_and_rescue", "Urban search and rescue"),
        ("earthquake", "medical_team", "Trauma triage and first aid"),
        ("heatwave", "water_tanker", "Potable water delivery"),
    ],
)
def test_incident_types_match_relevant_types_and_capabilities(
    disaster_type, resource_type, capability
):
    incident = valid_incident(
        disaster_type=disaster_type,
        latitude=40.7128,
        longitude=-74.006,
    )
    suitable = resource(
        1,
        resource_type,
        latitude=40.72,
        longitude=-74.0,
        capability=capability,
    )
    incompatible = resource(
        2,
        "administrative_unit",
        latitude=40.72,
        longitude=-74.0,
        capability="Administrative office",
    )

    matches, _ = match_resources(incident, [incompatible, suitable])

    assert matches == [suitable]


@pytest.mark.parametrize("disaster_type", ["flood", "wildfire", "earthquake", "heatwave"])
def test_triage_is_location_and_incident_type_independent(disaster_type):
    incident = valid_incident(
        disaster_type=disaster_type,
        severity=4,
        urgency=4,
        vulnerability=3,
        people_affected=50,
        immediate_danger=False,
    )
    assert triage_incident(incident).priority == "P1"


def test_haversine_distance_and_invalid_coordinates():
    assert estimate_distance_km(0, 0, 0, 1) == pytest.approx(111.195, abs=0.01)
    with pytest.raises(ValueError, match="Latitude"):
        estimate_distance_km(91, 0, 0, 0)

    near_sahawar = estimate_distance_km(27.796, 78.8337, 27.81, 78.84)
    assert 0 < near_sahawar < 5


def test_dispatch_is_recommendation_only_and_no_resource_is_explicit():
    estimate = {"resource_id": 7, "distance_km": 10.0}
    recommendation = coordinate_dispatch_recommendation(
        "P2", [estimate], "resource reason"
    )
    assert recommendation["recommended_resource_ids"] == [7]
    assert recommendation["dispatch_performed"] is False
    assert "No emergency resources have been assigned or dispatched" in recommendation["recommendation"]

    empty = coordinate_dispatch_recommendation("P3", [], "No suitable resources.")
    assert empty["recommended_resource_ids"] == []
    assert "No suitable resources" in empty["recommendation"]


def test_analysis_endpoint_runs_complete_graph(client):
    incident_id = client.post(
        "/api/incidents",
        json={
            key: value
            for key, value in valid_incident().items()
            if key != "immediate_danger"
        },
    ).json()["id"]
    client.post(
        "/api/resources",
        json={
            "name": "Fictional rescue team",
            "resource_type": "rescue_team",
            "latitude": 12.0,
            "longitude": 45.0,
            "capacity": 8,
            "availability": True,
            "capability": "Urban search and rescue",
        },
    )

    response = client.post(
        "/intelligence/analyze", json={"incident_id": incident_id}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["validation"]["is_valid"] is True
    assert result["triage"]["priority"] == "P1"
    assert [item["resource_type"] for item in result["recommended_resources"]] == [
        "rescue_team"
    ]
    assert result["recommended_resources"][0]["approval_status"] == "ADVISORY"
    assert result["routing_estimates"][0]["distance_km"] > 0
    assert "straight-line" in result["routing_estimates"][0]["method"]
    assert result["dispatch_recommendation"]["dispatch_performed"] is False


def test_analysis_endpoint_stops_on_invalid_incident(client):
    response = client.post(
        "/intelligence/analyze",
        json={
            "incident": {
                **valid_incident(),
                "disaster_type": "unknown",
                "longitude": 181,
            }
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["validation"]["is_valid"] is False
    assert len(result["validation"]["errors"]) == 2
    assert result["triage"] is None
    assert result["recommended_resources"] == []
    assert result["routing_estimates"] == []
    assert result["dispatch_recommendation"] is None


def test_analysis_endpoint_handles_missing_incident_and_empty_resources(client):
    assert (
        client.post("/intelligence/analyze", json={"incident_id": 999}).status_code
        == 404
    )
    result = client.post(
        "/intelligence/analyze", json={"incident": valid_incident()}
    ).json()
    assert result["recommended_resources"] == []
    assert "No resources are registered" in result["resource_matching_reason"]
    assert result["dispatch_recommendation"]["dispatch_performed"] is False


def test_analysis_endpoint_explains_when_resources_are_outside_nearby_radius(client):
    client.post(
        "/api/resources",
        json={
            "name": "Fictional remote boat",
            "resource_type": "boat",
            "latitude": 35.6762,
            "longitude": 139.6503,
            "capacity": 10,
            "availability": True,
            "capability": "Floodwater transport",
        },
    )
    response = client.post(
        "/intelligence/analyze",
        json={
            "incident": valid_incident(
                latitude=40.7128,
                longitude=-74.006,
            )
        },
    )

    assert response.status_code == 200
    result = response.json()
    assert result["recommended_resources"] == []
    assert "No nearby suitable resource was found within 100 km" in result[
        "resource_matching_reason"
    ]

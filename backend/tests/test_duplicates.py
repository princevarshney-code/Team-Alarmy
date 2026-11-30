from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.models import Incident, IncidentDuplicateMatch
from app.main import create_app
from tests.auth_helpers import authenticate_client


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        authenticate_client(test_client)
        yield test_client


def incident_payload(**overrides):
    return {
        "title": "Flood report near the north bridge",
        "description": "Flood water blocks the north bridge and nearby road.",
        "disaster_type": "flood",
        "severity": 3,
        "urgency": 3,
        "vulnerability": 2,
        "latitude": 12.0,
        "longitude": 45.0,
        "people_affected": 20,
    } | overrides


def test_possible_duplicate_is_flagged_and_exposed_without_merging(client):
    original = client.post("/api/incidents", json=incident_payload())
    assert original.status_code == 201
    original_id = original.json()["id"]
    assert original.json()["possible_duplicate"] is False

    duplicate = client.post(
        "/api/incidents",
        json=incident_payload(
            title="Another north bridge flood report",
            description="Flood water blocks the north bridge and nearby road today.",
            latitude=12.01,
            longitude=45.01,
        ),
    )
    assert duplicate.status_code == 201
    duplicate_data = duplicate.json()
    assert duplicate_data["id"] != original_id
    assert duplicate_data["possible_duplicate"] is True
    assert duplicate_data["possible_duplicate_of_id"] == original_id
    assert "description similarity" in duplicate_data["duplicate_reason"]

    listed = client.get("/api/incidents").json()
    assert len(listed) == 2
    assert listed[1]["possible_duplicate"] is True
    fetched = client.get(f"/api/incidents/{duplicate_data['id']}").json()
    assert fetched["duplicate_reason"] == duplicate_data["duplicate_reason"]
    with client.app.state.session_factory() as session:
        assert session.query(Incident).count() == 2
        assert session.query(IncidentDuplicateMatch).count() == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"disaster_type": "earthquake"},
        {"latitude": 30.0, "longitude": 45.0},
        {"description": "A completely unrelated communications outage."},
    ],
)
def test_different_type_location_or_description_is_not_flagged(client, overrides):
    client.post("/api/incidents", json=incident_payload())
    response = client.post("/api/incidents", json=incident_payload(**overrides))
    assert response.status_code == 201
    assert response.json()["possible_duplicate"] is False
    assert response.json()["possible_duplicate_of_id"] is None


def test_incident_outside_duplicate_time_window_is_not_flagged(client):
    old_incident = Incident(
        title="Old flood report",
        description="Flood water blocks the north bridge and nearby road.",
        disaster_type="flood",
        severity=3,
        urgency=3,
        vulnerability=2,
        latitude=12.0,
        longitude=45.0,
        people_affected=20,
        created_at=datetime.now(timezone.utc) - timedelta(hours=4),
    )
    with client.app.state.session_factory() as session:
        session.add(old_incident)
        session.commit()

    response = client.post("/api/incidents", json=incident_payload())
    assert response.status_code == 201
    assert response.json()["possible_duplicate"] is False

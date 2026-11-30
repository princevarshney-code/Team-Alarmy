import pytest
from fastapi.testclient import TestClient

from app.database.models import Assignment, ReplanHistory
from app.main import create_app
from tests.auth_helpers import authenticate_client


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        authenticate_client(test_client)
        yield test_client


def _incident(client):
    response = client.post(
        "/api/incidents",
        json={
            "title": "Replanning flood incident",
            "description": "Floodwater blocks the north road.",
            "disaster_type": "flood",
            "severity": 3,
            "urgency": 3,
            "vulnerability": 2,
            "latitude": 12.0,
            "longitude": 45.0,
            "people_affected": 20,
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _resource(client, name, latitude):
    response = client.post(
        "/api/resources",
        json={
            "name": name,
            "resource_type": "boat",
            "latitude": latitude,
            "longitude": 45.0,
            "capacity": 10,
            "availability": True,
            "capability": "Floodwater transport",
        },
    )
    assert response.status_code == 201
    return response.json()["id"]


def _proposals(client, incident_id):
    response = client.post(
        "/api/assignments/recommendations", json={"incident_id": incident_id}
    )
    assert response.status_code == 201
    return response.json()


def _approve(client, assignment_id):
    response = client.post(
        f"/api/assignments/{assignment_id}/decision",
        json={"decision": "APPROVE"},
    )
    assert response.status_code == 200
    return response.json()


def test_resource_failure_cancels_commitment_and_proposes_replacement(client):
    incident_id = _incident(client)
    failed_resource_id = _resource(client, "Failed boat", 12.01)
    replacement_id = _resource(client, "Replacement boat", 12.02)
    proposals = _proposals(client, incident_id)
    original = next(
        assignment
        for assignment in proposals
        if assignment["resource_id"] == failed_resource_id
    )
    _approve(client, original["id"])

    unavailable = client.patch(
        f"/api/resources/{failed_resource_id}/availability",
        json={"availability": False},
    )
    assert unavailable.status_code == 200
    stored = client.get(f"/api/assignments/{original['id']}").json()
    assert stored["status"] == "CANCELLED"
    assert stored["approval_status"] == "APPROVED"
    replacement_proposals = client.get(
        "/api/assignments",
        params={"incident_id": incident_id, "assignment_status": "PROPOSED"},
    ).json()
    assert [item["resource_id"] for item in replacement_proposals] == [
        replacement_id
    ]

    history = client.get(f"/api/assignments/replans/{incident_id}").json()
    assert len(history) == 1
    assert "became unavailable" in history[0]["trigger_reason"]
    assert history[0]["previous_recommendation"]
    assert history[0]["revised_recommendation"][0]["resource_id"] == replacement_id


def test_severity_change_records_and_refreshes_recommendations(client):
    incident_id = _incident(client)
    resource_id = _resource(client, "Severity-change boat", 12.01)
    second_resource_id = _resource(client, "Alternative boat", 12.02)
    initial = _proposals(client, incident_id)
    approved = next(item for item in initial if item["resource_id"] == resource_id)
    _approve(client, approved["id"])

    updated = client.patch(
        f"/api/incidents/{incident_id}", json={"severity": 5}
    )
    assert updated.status_code == 200
    assert updated.json()["severity"] == 5

    history = client.get(f"/api/assignments/replans/{incident_id}").json()
    assert len(history) == 1
    assert "severity changed from 3 to 5" in history[0]["trigger_reason"]
    assert any(
        item["assignment_id"] == approved["id"]
        and item["status"] == "APPROVED"
        for item in history[0]["revised_recommendation"]
    )
    assert any(
        item["resource_id"] == second_resource_id
        and item["approval_status"] == "PENDING"
        for item in history[0]["revised_recommendation"]
    )
    with client.app.state.session_factory() as session:
        assert session.query(ReplanHistory).count() == 1


def test_severity_change_without_tracked_assignments_does_not_create_proposals(client):
    incident_id = _incident(client)
    _resource(client, "Available but unassigned boat", 12.01)

    updated = client.patch(
        f"/api/incidents/{incident_id}", json={"severity": 5}
    )

    assert updated.status_code == 200
    assert client.get(
        "/api/assignments", params={"incident_id": incident_id}
    ).json() == []
    assert client.get(f"/api/assignments/replans/{incident_id}").json() == []


def test_blocked_route_cancels_assignment_and_recommends_an_alternative(client):
    incident_id = _incident(client)
    blocked_resource = _resource(client, "Blocked-route boat", 12.01)
    alternative_resource = _resource(client, "Open-route boat", 12.02)
    proposal = next(
        item
        for item in _proposals(client, incident_id)
        if item["resource_id"] == blocked_resource
    )
    _approve(client, proposal["id"])

    response = client.patch(
        f"/api/assignments/{proposal['id']}/route-status",
        json={"route_status": "BLOCKED"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"
    history = client.get(f"/api/assignments/replans/{incident_id}").json()
    assert len(history) == 1
    assert "reported blocked" in history[0]["trigger_reason"]
    assert history[0]["revised_recommendation"][0]["resource_id"] == alternative_resource


def test_replanning_records_no_replacement_when_none_is_suitable(client):
    incident_id = _incident(client)
    only_resource = _resource(client, "Only flood boat", 12.01)
    proposal = _proposals(client, incident_id)[0]
    _approve(client, proposal["id"])

    assert (
        client.patch(
            f"/api/resources/{only_resource}/availability",
            json={"availability": False},
        ).status_code
        == 200
    )
    history = client.get(f"/api/assignments/replans/{incident_id}").json()
    assert len(history) == 1
    assert history[0]["revised_recommendation"] == []
    with client.app.state.session_factory() as session:
        assignment = session.get(Assignment, proposal["id"])
        assert assignment is not None
        assert assignment.status == "CANCELLED"

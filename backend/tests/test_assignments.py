import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.auth.schemas import Role
from app.assignments import committed_resource_ids
from app.database.models import Assignment, AssignmentDecision, AuditLog
from app.main import create_app
from tests.auth_helpers import TEST_PASSWORD, authenticate_client, create_test_user


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        authenticate_client(test_client)
        yield test_client


def _login(client, username):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": TEST_PASSWORD},
    )
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def _create_incident(client, **overrides):
    return client.post(
        "/api/incidents",
        json={
            "title": "Assignment flood incident",
            "description": "Floodwater blocks the north road.",
            "disaster_type": "flood",
            "severity": 4,
            "urgency": 4,
            "vulnerability": 2,
            "latitude": 12.0,
            "longitude": 45.0,
            "people_affected": 20,
        }
        | overrides,
    ).json()


def _create_resource(client, **overrides):
    return client.post(
        "/api/resources",
        json={
            "name": "Available flood boat",
            "resource_type": "boat",
            "latitude": 12.01,
            "longitude": 45.01,
            "capacity": 12,
            "availability": True,
            "capability": "Floodwater transport",
        }
        | overrides,
    ).json()


def _recommend(client, incident_id):
    response = client.post(
        "/api/assignments/recommendations", json={"incident_id": incident_id}
    )
    assert response.status_code == 201
    return response.json()


def test_recommendations_require_matching_available_resources(client):
    incident = _create_incident(client)
    compatible = _create_resource(client)
    _create_resource(
        client,
        name="Unavailable flood boat",
        availability=False,
        latitude=12.02,
    )
    _create_resource(
        client,
        name="Incompatible truck",
        resource_type="helicopter",
        capability="Administrative office",
    )

    proposals = _recommend(client, incident["id"])
    assert [item["resource_id"] for item in proposals] == [compatible["id"]]
    assert proposals[0]["status"] == "PROPOSED"
    assert proposals[0]["approval_status"] == "PENDING"
    assert "capacity is 12" in proposals[0]["assignment_reason"]
    assert proposals[0]["estimated_distance_km"] > 0

    repeated = _recommend(client, incident["id"])
    assert repeated == []


def test_approval_is_audited_reserves_resource_and_completion_releases_it(client):
    incident = _create_incident(client)
    resource = _create_resource(client)
    proposal = _recommend(client, incident["id"])[0]
    admin_id = client.get("/api/auth/me").json()["id"]

    assert client.get("/api/resources/available").json()[0]["id"] == resource["id"]
    approved = client.post(
        f"/api/assignments/{proposal['id']}/decision",
        json={"decision": "APPROVE", "comments": "Reviewed by dispatcher."},
    )
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "APPROVED"
    assert approved.json()["status"] == "APPROVED"
    assert client.get("/api/resources/available").json() == []
    with client.app.state.session_factory() as session:
        assert resource["id"] in committed_resource_ids(session)

    active = client.patch(
        f"/api/assignments/{proposal['id']}/status", json={"status": "ACTIVE"}
    )
    assert active.status_code == 200
    assert client.get("/api/resources/available").json() == []
    completed = client.patch(
        f"/api/assignments/{proposal['id']}/status", json={"status": "COMPLETED"}
    )
    assert completed.status_code == 200
    assert client.get("/api/resources/available").json()[0]["id"] == resource["id"]

    decisions = client.get(f"/api/assignments/{proposal['id']}/decisions")
    assert decisions.status_code == 200
    assert decisions.json()[0]["operator_id"] == admin_id
    assert decisions.json()[0]["comments"] == "Reviewed by dispatcher."
    with client.app.state.session_factory() as session:
        assert session.query(AssignmentDecision).count() == 1
        assert session.query(AuditLog).filter_by(action="approve").count() == 1


def test_committed_resource_is_excluded_from_new_recommendations_and_analysis(client):
    incident = _create_incident(client)
    resource = _create_resource(client)
    proposal = _recommend(client, incident["id"])[0]
    assert (
        client.post(
            f"/api/assignments/{proposal['id']}/decision",
            json={"decision": "APPROVE"},
        ).status_code
        == 200
    )

    assert _recommend(client, incident["id"]) == []
    analysis = client.post(
        "/intelligence/analyze", json={"incident_id": incident["id"]}
    )
    assert analysis.status_code == 200
    assert analysis.json()["recommended_resources"] == []
    assert resource["id"] not in analysis.json()["dispatch_recommendation"][
        "recommended_resource_ids"
    ]


def test_rejection_is_persisted_and_cannot_be_activated(client):
    incident = _create_incident(client)
    _create_resource(client)
    proposal = _recommend(client, incident["id"])[0]
    rejected = client.post(
        f"/api/assignments/{proposal['id']}/decision",
        json={"decision": "REJECT", "comments": "Not suitable for this shift."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["approval_status"] == "REJECTED"
    assert (
        client.patch(
            f"/api/assignments/{proposal['id']}/status",
            json={"status": "ACTIVE"},
        ).status_code
        == 409
    )


def test_committed_assignment_prevents_double_booking(client):
    first_incident = _create_incident(client, title="First flood")
    second_incident = _create_incident(client, title="Second flood")
    resource = _create_resource(client)
    first = _recommend(client, first_incident["id"])[0]
    second = _recommend(client, second_incident["id"])[0]

    first_approval = client.post(
        f"/api/assignments/{first['id']}/decision",
        json={"decision": "APPROVE"},
    )
    assert first_approval.status_code == 200
    conflict = client.post(
        f"/api/assignments/{second['id']}/decision",
        json={"decision": "APPROVE"},
    )
    assert conflict.status_code == 409

    with client.app.state.session_factory() as session:
        with pytest.raises(IntegrityError):
            session.execute(
                update(Assignment)
                .where(Assignment.id == second["id"])
                .values(status="APPROVED", approval_status="APPROVED")
            )
            session.commit()
        session.rollback()
        approved = session.scalars(
            select(Assignment).where(
                Assignment.resource_id == resource["id"],
                Assignment.status == "APPROVED",
            )
        ).all()
        assert len(approved) == 1


def test_only_admins_and_dispatchers_can_create_or_decide(client):
    incident = _create_incident(client)
    _create_resource(client)

    analyst = create_test_user(
        client.app, username="allocation-analyst", role=Role.ANALYST
    )
    _login(client, analyst.username)
    assert (
        client.post(
            "/api/assignments/recommendations", json={"incident_id": incident["id"]}
        ).status_code
        == 403
    )

    dispatcher = create_test_user(
        client.app, username="allocation-dispatcher", role=Role.DISPATCHER
    )
    _login(client, dispatcher.username)
    proposal = _recommend(client, incident["id"])[0]
    assert (
        client.post(
            f"/api/assignments/{proposal['id']}/decision",
            json={"decision": "APPROVE"},
        ).status_code
        == 200
    )

    viewer = create_test_user(
        client.app, username="allocation-viewer", role=Role.VIEWER
    )
    _login(client, viewer.username)
    assert client.get("/api/assignments").status_code == 200
    assert (
        client.post(
            f"/api/assignments/{proposal['id']}/decision",
            json={"decision": "REJECT"},
        ).status_code
        == 403
    )


def test_unauthenticated_assignment_access_is_rejected(client):
    client.headers.pop("Authorization", None)
    assert client.get("/api/assignments").status_code == 401

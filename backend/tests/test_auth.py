from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.schemas import Role
from app.auth.security import verify_password
from app.database.models import AuditLog, Incident, Resource, User
from app.main import create_app
from tests.auth_helpers import TEST_PASSWORD, create_test_user


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        yield test_client


def _login(client, username: str, password: str = TEST_PASSWORD) -> str:
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return token


def _seed_records(client) -> tuple[int, int]:
    with client.app.state.session_factory() as session:
        incident = Incident(
            title="Auth test incident",
            description="Test incident for authorization.",
            disaster_type="flood",
            severity=3,
            urgency=3,
            vulnerability=2,
            latitude=12.0,
            longitude=45.0,
            people_affected=10,
        )
        resource = Resource(
            name="Auth test resource",
            resource_type="boat",
            latitude=12.0,
            longitude=45.0,
            capacity=2,
            availability=True,
            capability="Flood response",
        )
        session.add_all([incident, resource])
        session.commit()
        return incident.id, resource.id


def test_login_current_user_and_password_hash_are_safe(client):
    user = create_test_user(client.app, username="admin-test", role=Role.ADMIN)

    token = _login(client, user.username)
    assert token
    assert user.hashed_password.startswith("$argon2id$")
    assert verify_password(TEST_PASSWORD, user.hashed_password)

    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["username"] == user.username
    assert response.json()["role"] == "ADMIN"
    assert "hashed_password" not in response.json()
    assert "email" not in response.json()


@pytest.mark.parametrize(
    "credentials",
    [
        {"username": "admin-test", "password": "wrong-password"},
        {"username": "unknown-user", "password": TEST_PASSWORD},
    ],
)
def test_login_rejects_bad_credentials_without_disclosing_user_state(client, credentials):
    create_test_user(client.app, username="admin-test", role=Role.ADMIN)
    response = client.post("/api/auth/login", json=credentials)
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password."


def test_inactive_user_cannot_login(client):
    create_test_user(
        client.app, username="inactive-user", role=Role.VIEWER, is_active=False
    )
    response = client.post(
        "/api/auth/login",
        json={"username": "inactive-user", "password": TEST_PASSWORD},
    )
    assert response.status_code == 401


def test_missing_invalid_and_expired_tokens_return_401(client):
    user = create_test_user(client.app, username="token-user", role=Role.VIEWER)
    assert client.get("/api/dashboard/summary").status_code == 401

    assert client.get(
        "/api/auth/me", headers={"Authorization": "Bearer not-a-token"}
    ).status_code == 401
    expired = jwt.encode(
        {
            "sub": str(user.id),
            "token_type": "access",
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        },
        "test-only-signing-key-never-use-outside-automated-tests",
        algorithm="HS256",
    )
    response = client.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {expired}"}
    )
    assert response.status_code == 401


def test_admin_user_management_enforces_uniqueness_and_records_audit(client):
    admin = create_test_user(client.app, username="manage-admin", role=Role.ADMIN)
    _login(client, admin.username)
    payload = {
        "username": "new-analyst",
        "email": "analyst@example.test",
        "password": "another-secure-password",
        "role": "ANALYST",
    }

    created = client.post("/api/auth/users", json=payload)
    assert created.status_code == 201
    assert created.json()["role"] == "ANALYST"
    assert "hashed_password" not in created.json()

    duplicate = client.post("/api/auth/users", json=payload)
    assert duplicate.status_code == 409
    user_id = created.json()["id"]
    changed = client.patch(
        f"/api/auth/users/{user_id}/role", json={"role": "VIEWER"}
    )
    assert changed.status_code == 200
    assert changed.json()["role"] == "VIEWER"
    assert client.get("/api/auth/users").status_code == 200

    with client.app.state.session_factory() as session:
        stored = session.get(User, user_id)
        assert stored is not None
        assert stored.hashed_password != payload["password"]
        assert verify_password(payload["password"], stored.hashed_password)
        audits = session.query(AuditLog).filter_by(entity_type="user").all()
        assert {audit.action for audit in audits} == {"create", "update_role"}
        assert all(payload["password"] not in (audit.before_json or "") + (audit.after_json or "") for audit in audits)


def test_incident_resource_and_ingestion_actions_are_audited(client):
    admin = create_test_user(client.app, username="audit-admin", role=Role.ADMIN)
    _login(client, admin.username)
    incident = client.post(
        "/api/incidents",
        json={
            "title": "Audited incident",
            "description": "A test incident.",
            "disaster_type": "flood",
            "severity": 3,
            "urgency": 3,
            "vulnerability": 2,
            "latitude": 12.0,
            "longitude": 45.0,
            "people_affected": 10,
        },
    )
    incident_id = incident.json()["id"]
    assert client.patch(
        f"/api/incidents/{incident_id}", json={"severity": 4}
    ).status_code == 200
    assert client.delete(f"/api/incidents/{incident_id}").status_code == 204

    resource = client.post(
        "/api/resources",
        json={
            "name": "Audited resource",
            "resource_type": "boat",
            "latitude": 12.0,
            "longitude": 45.0,
            "capacity": 2,
            "capability": "Flood response",
        },
    )
    resource_id = resource.json()["id"]
    assert client.patch(
        f"/api/resources/{resource_id}/availability",
        json={"availability": False},
    ).status_code == 200
    assert client.delete(f"/api/resources/{resource_id}").status_code == 204
    assert client.post("/ingestion/run").status_code == 200

    with client.app.state.session_factory() as session:
        audit_rows = session.query(AuditLog).order_by(AuditLog.id).all()
        assert [(row.entity_type, row.action) for row in audit_rows] == [
            ("incident", "create"),
            ("incident", "update"),
            ("incident", "delete"),
            ("resource", "create"),
            ("resource", "update_availability"),
            ("resource", "delete"),
            ("ingestion", "trigger"),
        ]
        assert all(row.user_id == admin.id for row in audit_rows)


@pytest.mark.parametrize(
    ("role", "can_write", "can_delete", "can_analyze", "can_ingest", "can_manage_users"),
    [
        (Role.ADMIN, True, True, True, True, True),
        (Role.DISPATCHER, True, False, True, False, False),
        (Role.ANALYST, False, False, True, False, False),
        (Role.VIEWER, False, False, False, False, False),
    ],
)
def test_role_permissions_on_application_endpoints(
    client, role, can_write, can_delete, can_analyze, can_ingest, can_manage_users
):
    user = create_test_user(
        client.app, username=f"role-{role.value.lower()}", role=role
    )
    _login(client, user.username)
    incident_id, resource_id = _seed_records(client)

    assert client.get("/api/dashboard/summary").status_code == 200
    assert client.get("/api/incidents").status_code == 200
    assert client.get("/api/resources").status_code == 200
    assert (client.get("/api/auth/users").status_code == 200) is can_manage_users

    incident_update = client.patch(
        f"/api/incidents/{incident_id}", json={"severity": 4}
    )
    resource_update = client.patch(
        f"/api/resources/{resource_id}/availability", json={"availability": False}
    )
    assert incident_update.status_code == (200 if can_write else 403)
    assert resource_update.status_code == (200 if can_write else 403)

    incident_delete = client.delete(f"/api/incidents/{incident_id}")
    resource_delete = client.delete(f"/api/resources/{resource_id}")
    assert incident_delete.status_code == (204 if can_delete else 403)
    assert resource_delete.status_code == (204 if can_delete else 403)

    analysis = client.post(
        "/intelligence/analyze",
        json={
            "incident": {
                "title": "Auth test analysis",
                "description": "A valid test incident.",
                "disaster_type": "flood",
                "severity": 3,
                "urgency": 3,
                "vulnerability": 2,
                "latitude": 12.0,
                "longitude": 45.0,
                "people_affected": 10,
                "immediate_danger": False,
            }
        },
    )
    assert analysis.status_code == (200 if can_analyze else 403)

    ingestion = client.post("/ingestion/run")
    assert ingestion.status_code == (200 if can_ingest else 403)


def test_dispatcher_can_create_incident_and_resource_but_analyst_cannot(client):
    dispatcher = create_test_user(
        client.app, username="write-dispatcher", role=Role.DISPATCHER
    )
    _login(client, dispatcher.username)
    incident_payload = {
        "title": "Dispatcher-created incident",
        "description": "Incident creation is permitted for dispatchers.",
        "disaster_type": "flood",
        "severity": 3,
        "urgency": 3,
        "vulnerability": 2,
        "latitude": 12.0,
        "longitude": 45.0,
        "people_affected": 10,
    }
    resource_payload = {
        "name": "Dispatcher-created resource",
        "resource_type": "boat",
        "latitude": 12.0,
        "longitude": 45.0,
        "capacity": 2,
        "capability": "Flood response",
    }
    assert client.post("/api/incidents", json=incident_payload).status_code == 201
    assert client.post("/api/resources", json=resource_payload).status_code == 201

    analyst = create_test_user(client.app, username="write-analyst", role=Role.ANALYST)
    _login(client, analyst.username)
    assert client.post("/api/incidents", json=incident_payload).status_code == 403
    assert client.post("/api/resources", json=resource_payload).status_code == 403


def test_admin_user_routes_require_authentication_and_admin_role(client):
    assert client.post(
        "/api/auth/users",
        json={
            "username": "public-admin",
            "password": "another-secure-password",
            "role": "ADMIN",
        },
    ).status_code == 401

    viewer = create_test_user(client.app, username="user-viewer", role=Role.VIEWER)
    _login(client, viewer.username)
    assert client.post(
        "/api/auth/users",
        json={
            "username": "forbidden-user",
            "password": "another-secure-password",
            "role": "ADMIN",
        },
    ).status_code == 403

import pytest
from fastapi.testclient import TestClient

from app.auth.schemas import Role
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
        "/api/auth/login", json={"username": username, "password": TEST_PASSWORD}
    )
    assert response.status_code == 200
    client.headers["Authorization"] = f"Bearer {response.json()['access_token']}"


def _resource_payload(name):
    return {
        "name": name,
        "resource_type": "medical_team",
        "latitude": 11.5,
        "longitude": 46.25,
        "capacity": 6,
        "availability": True,
        "capability": "First aid and triage",
    }


def test_admin_can_read_paginated_persisted_audit_metadata(client):
    first = client.post(
        "/api/resources", json=_resource_payload("First audit test resource")
    )
    second = client.post(
        "/api/resources", json=_resource_payload("Second audit test resource")
    )
    assert first.status_code == 201
    assert second.status_code == 201

    latest = client.get("/api/audit-logs", params={"limit": 1})
    assert latest.status_code == 200
    latest_page = latest.json()
    assert latest_page["total"] == 2
    assert latest_page["offset"] == 0
    assert latest_page["limit"] == 1
    assert len(latest_page["items"]) == 1
    assert latest_page["items"][0]["entity_id"] == str(second.json()["id"])
    assert latest_page["items"][0]["username"] == "test-admin"
    assert latest_page["items"][0]["action"] == "create"
    assert set(latest_page["items"][0]) == {
        "id",
        "user_id",
        "username",
        "action",
        "entity_type",
        "entity_id",
        "created_at",
    }

    previous = client.get("/api/audit-logs", params={"offset": 1, "limit": 1})
    assert previous.status_code == 200
    assert previous.json()["items"][0]["entity_id"] == str(first.json()["id"])


def test_audit_logs_require_authentication_and_admin_role(client):
    client.headers.pop("Authorization", None)
    assert client.get("/api/audit-logs").status_code == 401

    for role in (Role.DISPATCHER, Role.ANALYST, Role.VIEWER):
        user = create_test_user(
            client.app, username=f"audit-test-{role.value.lower()}", role=role
        )
        _login(client, user.username)
        assert client.get("/api/audit-logs").status_code == 403

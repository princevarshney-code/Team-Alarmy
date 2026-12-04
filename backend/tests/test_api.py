import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.data_classification import DataClassification
from app.database.models import IngestedEvent
from app.main import create_app
from tests.auth_helpers import authenticate_client


@pytest.fixture
def client():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        authenticate_client(test_client)
        yield test_client


def incident_payload(**overrides):
    payload = {
        "title": "Fictional bridge access incident",
        "description": "A simulated access issue for API testing.",
        "disaster_type": "flood",
        "severity": 4,
        "urgency": 3,
        "vulnerability": 2,
        "latitude": 12.5,
        "longitude": 45.25,
        "people_affected": 25,
    }
    return payload | overrides


def resource_payload(**overrides):
    payload = {
        "name": "Fictional medical team",
        "resource_type": "medical_team",
        "latitude": 11.5,
        "longitude": 46.25,
        "capacity": 6,
        "availability": True,
        "capability": "First aid and triage",
    }
    return payload | overrides


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_uses_configured_frontend_origins(monkeypatch):
    monkeypatch.setattr("app.main.load_dotenv", lambda **_kwargs: None)
    monkeypatch.setenv(
        "FRONTEND_ORIGINS",
        " https://frontend.example.com, , http://localhost:3000, *, ",
    )

    application = create_app("sqlite://", enable_ingestion=False)
    cors_options = next(
        middleware.kwargs
        for middleware in application.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert cors_options["allow_origins"] == [
        "https://frontend.example.com",
        "http://localhost:3000",
    ]
    assert cors_options["allow_credentials"] is True
    assert cors_options["allow_methods"] == ["*"]
    assert cors_options["allow_headers"] == ["*"]
    application.state.engine.dispose()


def test_cors_defaults_to_localhost_origins_when_not_configured(monkeypatch):
    monkeypatch.setattr("app.main.load_dotenv", lambda **_kwargs: None)
    monkeypatch.delenv("FRONTEND_ORIGINS", raising=False)

    application = create_app("sqlite://", enable_ingestion=False)
    cors_options = next(
        middleware.kwargs
        for middleware in application.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert cors_options["allow_origins"] == [
        "https://disaster-relief-frontend-pearl.vercel.app",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ]
    application.state.engine.dispose()


def test_cors_allows_production_frontend_preflight(monkeypatch):
    monkeypatch.setattr("app.main.load_dotenv", lambda **_kwargs: None)
    monkeypatch.delenv("FRONTEND_ORIGINS", raising=False)

    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as test_client:
        response = test_client.options(
            "/api/auth/login",
            headers={
                "Origin": "https://disaster-relief-frontend-pearl.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == (
        "https://disaster-relief-frontend-pearl.vercel.app"
    )


def test_create_and_retrieve_incidents(client):
    created = client.post(
        "/api/incidents",
        json=incident_payload(data_classification="VERIFIED_MANUAL"),
    )
    assert created.status_code == 201
    incident_id = created.json()["id"]
    assert created.json()["status"] == "pending"
    assert (
        created.json()["data_classification"] == DataClassification.UNKNOWN.value
    )
    assert client.get("/api/incidents").json()[0]["id"] == incident_id
    assert client.get(f"/api/incidents/{incident_id}").status_code == 200


def test_update_incident(client):
    incident_id = client.post("/api/incidents", json=incident_payload()).json()["id"]
    response = client.patch(
        f"/api/incidents/{incident_id}",
        json={"status": "in_progress", "severity": 5, "urgency": 4},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    assert response.json()["severity"] == 5
    assert response.json()["urgency"] == 4


def test_deleting_incident_cascades_its_ingested_events(client):
    incident_id = client.post("/api/incidents", json=incident_payload()).json()["id"]
    with client.app.state.session_factory() as session:
        session.add(
            IngestedEvent(
                source="usgs",
                source_event_id="temporary-delete-cascade-check",
                incident_id=incident_id,
                analysis_signature="test-signature",
            )
        )
        session.commit()

    response = client.delete(f"/api/incidents/{incident_id}")

    assert response.status_code == 204
    with client.app.state.session_factory() as session:
        assert session.get(IngestedEvent, 1) is None


def test_rejects_invalid_severity_and_coordinates(client):
    assert (
        client.post("/api/incidents", json=incident_payload(severity=6)).status_code == 422
    )
    assert (
        client.post("/api/incidents", json=incident_payload(latitude=91)).status_code == 422
    )
    assert (
        client.post("/api/incidents", json=incident_payload(longitude=-181)).status_code
        == 422
    )


def test_creates_lists_and_updates_resources(client):
    created = client.post("/api/resources", json=resource_payload())
    assert created.status_code == 201
    assert (
        created.json()["data_classification"] == DataClassification.UNKNOWN.value
    )
    resource_id = created.json()["id"]
    assert len(client.get("/api/resources/available").json()) == 1
    updated = client.patch(
        f"/api/resources/{resource_id}/availability", json={"availability": False}
    )
    assert updated.status_code == 200
    assert updated.json()["availability"] is False
    assert client.get("/api/resources/available").json() == []
    assert client.get(f"/api/resources/{resource_id}").status_code == 200


def test_dashboard_summary_uses_database_values(client):
    client.post("/api/incidents", json=incident_payload(severity=5))
    client.post(
        "/api/incidents",
        json=incident_payload(title="Second fictional incident", severity=2),
    )
    client.post("/api/resources", json=resource_payload())
    client.post(
        "/api/resources",
        json=resource_payload(name="Fictional transport team", availability=False),
    )
    assert client.get("/api/dashboard/summary").json() == {
        "total_incidents": 2,
        "pending_incidents": 2,
        "critical_incidents": 1,
        "total_resources": 2,
        "available_resources": 1,
        "unavailable_resources": 1,
    }


@pytest.mark.parametrize(
    ("path", "method", "payload"),
    [
        ("/api/incidents/999", "get", None),
        ("/api/incidents/999", "patch", {"severity": 2}),
        ("/api/incidents/999", "delete", None),
        ("/api/resources/999", "get", None),
        ("/api/resources/999/availability", "patch", {"availability": True}),
        ("/api/resources/999", "delete", None),
    ],
)
def test_missing_records_return_404(client, path, method, payload):
    response = getattr(client, method)(path, json=payload) if payload else getattr(client, method)(path)
    assert response.status_code == 404
    assert response.json()["detail"].endswith("not found")

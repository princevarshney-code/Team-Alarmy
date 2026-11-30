import math

from fastapi.testclient import TestClient

from app.main import create_app
from tests.auth_helpers import authenticate_client


def test_scenario_evaluation_computes_metrics_for_all_required_disaster_types():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as client:
        authenticate_client(client)
        response = client.get("/api/evaluation/scenarios")

    assert response.status_code == 200
    result = response.json()
    assert result["distance_method"].startswith("Estimated straight-line")
    assert "advisory" in result["interpretation"]
    assert {item["scenario"] for item in result["scenarios"]} == {
        "Flood response",
        "Earthquake response",
        "Fire response",
    }
    assert all(item["data_label"] == "SIMULATED" for item in result["scenarios"])
    assert len(result["summary"]) == 2
    existing, baseline = result["summary"]
    assert existing["strategy"] == "Existing independent matcher"
    assert baseline["strategy"] == "Greedy conflict-free baseline"
    assert baseline["metrics"]["allocation_conflicts"] == 0
    assert existing["metrics"]["allocation_conflicts"] >= 0
    for strategy in result["summary"]:
        metrics = strategy["metrics"]
        assert 0 <= metrics["incident_coverage_percent"] <= 100
        assert metrics["allocation_conflicts"] >= 0
        assert metrics["estimated_travel_cost_km"] >= 0
        assert metrics["recommendation_latency_ms"] >= 0
        assert 0 <= metrics["resource_utilization_percent"] <= 100
        assert metrics["replanning_attempts"] >= metrics["replanning_successes"]
        assert 0 <= metrics["replanning_success_percent"] <= 100
        assert math.isfinite(metrics["recommendation_latency_ms"])
        assert metrics["explainability_percent"] == 100


def test_scenario_evaluation_requires_authentication():
    application = create_app("sqlite://", enable_ingestion=False)
    with TestClient(application) as client:
        response = client.get("/api/evaluation/scenarios")
    assert response.status_code == 401

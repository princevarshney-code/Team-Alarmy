from collections import Counter
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from app.agents import estimate_distance_km, match_resources, triage_incident
from app.database.models import Resource
from app.schemas.operations import (
    EvaluationMetrics,
    EvaluationResponse,
    ScenarioEvaluation,
    StrategyEvaluation,
)

DISTANCE_METHOD = "Estimated straight-line Haversine distance; not road travel."


@dataclass(frozen=True)
class EvaluationScenario:
    name: str
    incidents: list[dict[str, Any]]
    resources: list[Resource]


def _scenario_data() -> list[EvaluationScenario]:
    return [
        EvaluationScenario(
            name="Flood response",
            incidents=[
                {
                    "id": 1,
                    "title": "Flooded north bridge",
                    "description": "Floodwater blocks the north bridge.",
                    "disaster_type": "flood",
                    "severity": 5,
                    "urgency": 5,
                    "vulnerability": 3,
                    "latitude": 12.0,
                    "longitude": 45.0,
                    "people_affected": 120,
                },
                {
                    "id": 2,
                    "title": "Flooded east road",
                    "description": "Floodwater blocks the east road.",
                    "disaster_type": "flood",
                    "severity": 4,
                    "urgency": 4,
                    "vulnerability": 3,
                    "latitude": 12.02,
                    "longitude": 45.02,
                    "people_affected": 70,
                },
            ],
            resources=[
                Resource(
                    id=1,
                    name="Simulated boat A",
                    resource_type="boat",
                    latitude=12.01,
                    longitude=45.01,
                    capacity=16,
                    availability=True,
                    capability="Floodwater transport",
                ),
                Resource(
                    id=2,
                    name="Simulated boat B",
                    resource_type="boat",
                    latitude=12.04,
                    longitude=45.01,
                    capacity=10,
                    availability=True,
                    capability="Floodwater transport",
                ),
                Resource(
                    id=3,
                    name="Simulated rescue team",
                    resource_type="rescue_team",
                    latitude=12.03,
                    longitude=45.03,
                    capacity=8,
                    availability=True,
                    capability="Water rescue",
                ),
            ],
        ),
        EvaluationScenario(
            name="Earthquake response",
            incidents=[
                {
                    "id": 3,
                    "title": "Damaged school",
                    "description": "Earthquake damage at a school.",
                    "disaster_type": "earthquake",
                    "severity": 5,
                    "urgency": 5,
                    "vulnerability": 4,
                    "latitude": 28.0,
                    "longitude": 77.0,
                    "people_affected": 80,
                },
                {
                    "id": 4,
                    "title": "Collapsed clinic",
                    "description": "Earthquake damage at a clinic.",
                    "disaster_type": "earthquake",
                    "severity": 5,
                    "urgency": 4,
                    "vulnerability": 4,
                    "latitude": 28.02,
                    "longitude": 77.01,
                    "people_affected": 55,
                },
            ],
            resources=[
                Resource(
                    id=4,
                    name="Simulated search team A",
                    resource_type="search_and_rescue",
                    latitude=28.01,
                    longitude=77.0,
                    capacity=20,
                    availability=True,
                    capability="Urban search and rescue",
                ),
                Resource(
                    id=5,
                    name="Simulated search team B",
                    resource_type="rescue_team",
                    latitude=28.03,
                    longitude=77.02,
                    capacity=12,
                    availability=True,
                    capability="Rubble rescue",
                ),
                Resource(
                    id=6,
                    name="Simulated medical team",
                    resource_type="medical_team",
                    latitude=28.0,
                    longitude=77.03,
                    capacity=30,
                    availability=True,
                    capability="First aid and triage",
                ),
            ],
        ),
        EvaluationScenario(
            name="Fire response",
            incidents=[
                {
                    "id": 5,
                    "title": "Warehouse fire",
                    "description": "Fire reported at a warehouse.",
                    "disaster_type": "fire",
                    "severity": 5,
                    "urgency": 5,
                    "vulnerability": 3,
                    "latitude": 19.0,
                    "longitude": 72.0,
                    "people_affected": 35,
                },
                {
                    "id": 6,
                    "title": "Market fire",
                    "description": "Fire reported at a market.",
                    "disaster_type": "fire",
                    "severity": 4,
                    "urgency": 4,
                    "vulnerability": 2,
                    "latitude": 19.02,
                    "longitude": 72.01,
                    "people_affected": 50,
                },
            ],
            resources=[
                Resource(
                    id=7,
                    name="Simulated fire engine A",
                    resource_type="fire_engine",
                    latitude=19.01,
                    longitude=72.0,
                    capacity=12,
                    availability=True,
                    capability="Fire suppression",
                ),
                Resource(
                    id=8,
                    name="Simulated fire engine B",
                    resource_type="fire_truck",
                    latitude=19.03,
                    longitude=72.02,
                    capacity=10,
                    availability=True,
                    capability="Fire suppression",
                ),
                Resource(
                    id=9,
                    name="Simulated medical team",
                    resource_type="medical_team",
                    latitude=19.0,
                    longitude=72.03,
                    capacity=25,
                    availability=True,
                    capability="First aid and triage",
                ),
            ],
        ),
    ]


def _priority_key(incident: dict[str, Any]) -> tuple[int, int]:
    priority = triage_incident(incident).priority
    return (int(priority[1:]) if priority.startswith("P") else 5, incident["id"])


def _evaluate_scenario(
    scenario: EvaluationScenario, *, greedy: bool
) -> tuple[EvaluationMetrics, dict[str, int]]:
    started = perf_counter()
    recommendations: list[tuple[dict[str, Any], Resource, str]] = []
    allocated_resource_ids: set[int] = set()
    incidents = sorted(scenario.incidents, key=_priority_key) if greedy else scenario.incidents
    for incident in incidents:
        resources = [
            resource
            for resource in scenario.resources
            if not greedy or resource.id not in allocated_resource_ids
        ]
        matches, reason = match_resources(incident, resources)
        if matches:
            selected = matches[0]
            recommendations.append((incident, selected, reason))
            allocated_resource_ids.add(selected.id)

    elapsed_ms = (perf_counter() - started) * 1000
    recommendation_count = len(recommendations)
    resource_uses = Counter(resource.id for _, resource, _ in recommendations)
    conflicts = sum(count - 1 for count in resource_uses.values() if count > 1)
    travel_cost_km = sum(
        estimate_distance_km(
            incident["latitude"],
            incident["longitude"],
            resource.latitude,
            resource.longitude,
        )
        for incident, resource, _ in recommendations
    )
    explanation_count = sum(bool(reason.strip()) for _, _, reason in recommendations)
    replan_successes = 0
    for incident, failed_resource, _ in recommendations:
        reserved_elsewhere = (
            allocated_resource_ids - {failed_resource.id} if greedy else set()
        )
        alternatives = [
            resource
            for resource in scenario.resources
            if resource.id != failed_resource.id
            and resource.id not in reserved_elsewhere
        ]
        replacements, _ = match_resources(incident, alternatives)
        replan_successes += bool(replacements)

    available_resource_count = sum(
        resource.availability and resource.capacity > 0
        for resource in scenario.resources
    )
    metrics = EvaluationMetrics(
        incident_coverage_percent=round(
            recommendation_count / len(scenario.incidents) * 100, 2
        ),
        allocation_conflicts=conflicts,
        estimated_travel_cost_km=round(travel_cost_km, 2),
        recommendation_latency_ms=round(elapsed_ms, 3),
        resource_utilization_percent=round(
            len({resource.id for _, resource, _ in recommendations})
            / available_resource_count
            * 100,
            2,
        )
        if available_resource_count
        else 0.0,
        replanning_attempts=recommendation_count,
        replanning_successes=replan_successes,
        replanning_success_percent=round(
            replan_successes / recommendation_count * 100, 2
        )
        if recommendation_count
        else 0.0,
        explainability_percent=round(
            explanation_count / recommendation_count * 100, 2
        )
        if recommendation_count
        else 0.0,
    )
    counts = {
        "incidents": len(scenario.incidents),
        "available_resources": available_resource_count,
        "recommended": recommendation_count,
        "unique_resources": len({resource.id for _, resource, _ in recommendations}),
        "explained": explanation_count,
    }
    return metrics, counts


def evaluate_scenarios() -> EvaluationResponse:
    scenarios = []
    summary_counts: dict[str, dict[str, float]] = {
        "Existing independent matcher": {
            "incidents": 0,
            "resources": 0,
            "recommended": 0,
            "unique_resources": 0,
            "conflicts": 0,
            "travel": 0,
            "latency": 0,
            "replan_attempts": 0,
            "replan_successes": 0,
            "explained": 0,
        },
        "Greedy conflict-free baseline": {
            "incidents": 0,
            "resources": 0,
            "recommended": 0,
            "unique_resources": 0,
            "conflicts": 0,
            "travel": 0,
            "latency": 0,
            "replan_attempts": 0,
            "replan_successes": 0,
            "explained": 0,
        },
    }
    for scenario in _scenario_data():
        strategies = []
        for greedy, name in (
            (False, "Existing independent matcher"),
            (True, "Greedy conflict-free baseline"),
        ):
            metrics, counts = _evaluate_scenario(scenario, greedy=greedy)
            strategies.append(StrategyEvaluation(strategy=name, metrics=metrics))
            aggregate = summary_counts[name]
            aggregate["incidents"] += counts["incidents"]
            aggregate["resources"] += counts["available_resources"]
            aggregate["recommended"] += counts["recommended"]
            aggregate["unique_resources"] += counts["unique_resources"]
            aggregate["conflicts"] += metrics.allocation_conflicts
            aggregate["travel"] += metrics.estimated_travel_cost_km
            aggregate["latency"] += metrics.recommendation_latency_ms
            aggregate["replan_attempts"] += metrics.replanning_attempts
            aggregate["replan_successes"] += metrics.replanning_successes
            aggregate["explained"] += counts["explained"]
        scenarios.append(
            ScenarioEvaluation(
                scenario=scenario.name,
                data_label="SIMULATED",
                incident_count=len(scenario.incidents),
                available_resource_count=sum(
                    resource.availability and resource.capacity > 0
                    for resource in scenario.resources
                ),
                strategies=strategies,
            )
        )

    summary = []
    for name, aggregate in summary_counts.items():
        attempts = int(aggregate["replan_attempts"])
        recommendations = int(aggregate["recommended"])
        summary.append(
            StrategyEvaluation(
                strategy=name,
                metrics=EvaluationMetrics(
                    incident_coverage_percent=round(
                        recommendations / aggregate["incidents"] * 100, 2
                    ),
                    allocation_conflicts=int(aggregate["conflicts"]),
                    estimated_travel_cost_km=round(aggregate["travel"], 2),
                    recommendation_latency_ms=round(aggregate["latency"], 3),
                    resource_utilization_percent=round(
                        aggregate["unique_resources"] / aggregate["resources"] * 100,
                        2,
                    )
                    if aggregate["resources"]
                    else 0.0,
                    replanning_attempts=attempts,
                    replanning_successes=int(aggregate["replan_successes"]),
                    replanning_success_percent=round(
                        aggregate["replan_successes"] / attempts * 100, 2
                    )
                    if attempts
                    else 0.0,
                    explainability_percent=round(
                        aggregate["explained"] / recommendations * 100, 2
                    )
                    if recommendations
                    else 0.0,
                ),
            )
        )
    return EvaluationResponse(
        distance_method=DISTANCE_METHOD,
        interpretation=(
            "All scenarios are simulated. The existing matcher is advisory; its "
            "conflict count measures repeated first-choice recommendations, not "
            "committed assignments. The greedy baseline is also simulated."
        ),
        scenarios=scenarios,
        summary=summary,
    )

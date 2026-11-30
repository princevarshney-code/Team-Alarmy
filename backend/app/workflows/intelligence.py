from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import (
    TriageResult,
    ValidationResult,
    coordinate_dispatch_recommendation,
    estimate_resource_routes,
    match_resources,
    NEARBY_RESOURCE_RADIUS_KM,
    triage_incident,
    validate_incident,
)
from app.database.models import Assignment, Resource


class IntelligenceState(TypedDict, total=False):
    db: Session
    incident: dict[str, Any]
    resource_radius_km: float
    validation: ValidationResult
    triage: TriageResult
    resources: list[Resource]
    resource_reason: str
    routing_estimates: list[dict[str, Any]]
    dispatch: dict[str, Any]


def validate_node(state: IntelligenceState) -> dict[str, Any]:
    return {"validation": validate_incident(state["incident"])}


def continue_after_validation(state: IntelligenceState) -> str:
    return "continue" if state["validation"].is_valid else "stop"


def triage_node(state: IntelligenceState) -> dict[str, Any]:
    return {"triage": triage_incident(state["incident"])}


def resource_matching_node(state: IntelligenceState) -> dict[str, Any]:
    committed_resources = (
        select(Assignment.resource_id)
        .where(Assignment.status.in_(("APPROVED", "ACTIVE")))
    )
    resources = list(
        state["db"]
        .scalars(
            select(Resource)
            .where(Resource.id.not_in(committed_resources))
            .order_by(Resource.id)
        )
        .all()
    )
    matches, reason = match_resources(
        state["incident"],
        resources,
        state.get("resource_radius_km", NEARBY_RESOURCE_RADIUS_KM),
    )
    return {"resources": matches, "resource_reason": reason}


def routing_node(state: IntelligenceState) -> dict[str, Any]:
    estimates = estimate_resource_routes(state["incident"], state["resources"])
    return {"routing_estimates": estimates}


def dispatch_node(state: IntelligenceState) -> dict[str, Any]:
    dispatch = coordinate_dispatch_recommendation(
        state["triage"].priority,
        state["routing_estimates"],
        state["resource_reason"],
    )
    return {"dispatch": dispatch}


def build_intelligence_graph():
    graph = StateGraph(IntelligenceState)
    graph.add_node("incident_validation", validate_node)
    graph.add_node("triage", triage_node)
    graph.add_node("resource_matching", resource_matching_node)
    graph.add_node("routing", routing_node)
    graph.add_node("dispatch_coordination", dispatch_node)
    graph.add_edge(START, "incident_validation")
    graph.add_conditional_edges(
        "incident_validation",
        continue_after_validation,
        {"continue": "triage", "stop": END},
    )
    graph.add_edge("triage", "resource_matching")
    graph.add_edge("resource_matching", "routing")
    graph.add_edge("routing", "dispatch_coordination")
    graph.add_edge("dispatch_coordination", END)
    return graph.compile()


intelligence_graph = build_intelligence_graph()


def analyze_incident(
    db: Session,
    incident: dict[str, Any],
    resource_radius_km: float = NEARBY_RESOURCE_RADIUS_KM,
) -> IntelligenceState:
    return intelligence_graph.invoke(
        {
            "db": db,
            "incident": incident,
            "resource_radius_km": resource_radius_km,
        }
    )

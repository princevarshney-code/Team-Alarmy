import os

import pandas as pd
import streamlit as st

from api_client import APIClient, ApiError
from report_generator import generate_report


st.set_page_config(
    page_title="Disaster Relief Engine - Insights",
    page_icon="DR",
    layout="wide",
)

if "api" not in st.session_state:
    st.session_state.api = APIClient()
if "token" not in st.session_state:
    st.session_state.token = None
if "user" not in st.session_state:
    st.session_state.user = None
if "snapshot" not in st.session_state:
    st.session_state.snapshot = {}


def logout():
    st.session_state.token = None
    st.session_state.user = None
    st.session_state.snapshot = {}
    st.session_state.api.set_token(None)


def safe_get(client, path, params=None, context="data"):
    try:
        return client.get(path, params=params), None
    except ApiError as error:
        return None, f"{context}: {error}"


if not st.session_state.token:
    st.title("Disaster Relief Engine Insights")
    st.caption("Secure read-only analytics through the existing FastAPI API")
    with st.form("login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        if not username or not password:
            st.error("Enter both username and password.")
        else:
            try:
                token_data = st.session_state.api.login(username, password)
                token = token_data["access_token"]
                st.session_state.api.set_token(token)
                user = st.session_state.api.get("/api/auth/me")
                st.session_state.token = token
                st.session_state.user = user
                st.success("Signed in.")
                st.rerun()
            except ApiError as error:
                st.error(str(error))
            except KeyError:
                st.error("The login response did not contain an access token.")
    st.stop()

api = st.session_state.api
user = st.session_state.user
role = user.get("role") if isinstance(user, dict) else None

st.sidebar.title("Disaster Relief Engine")
st.sidebar.write(f"{user.get('username', 'User')} ({role})")
page = st.sidebar.radio(
    "Navigation",
    [
        "Overall Dashboard",
        "Incident Insights",
        "Resource Insights",
        "Intelligence Insights",
        "Assignment Insights",
        "Ingestion Insights",
        "Evaluation Insights",
        "Audit Insights",
    ],
)
if st.sidebar.button("Refresh data"):
    st.session_state.snapshot = {}
if st.sidebar.button("Logout"):
    logout()
    st.rerun()

with st.spinner("Loading accessible system data..."):
    snapshot = st.session_state.snapshot
    if not snapshot:
        errors = {}
        dashboard, error = safe_get(api, "/api/dashboard/summary", context="Dashboard")
        if error:
            errors["dashboard"] = error
        incidents, error = safe_get(api, "/api/incidents", context="Incidents")
        if error:
            errors["incidents"] = error
        resources, error = safe_get(api, "/api/resources", context="Resources")
        if error:
            errors["resources"] = error
        assignments, error = safe_get(api, "/api/assignments", context="Assignments")
        if error:
            errors["assignments"] = error
        ingestion, error = safe_get(api, "/ingestion/status", context="Ingestion")
        if error:
            errors["ingestion"] = error
        evaluation, error = safe_get(api, "/api/evaluation/scenarios", context="Evaluation")
        if error:
            errors["evaluation"] = error
        audit = None
        if role == "ADMIN":
            audit, error = safe_get(api, "/api/audit-logs", {"offset": 0, "limit": 50}, "Audit logs")
            if error:
                errors["audit"] = error
        snapshot = {
            "dashboard": dashboard,
            "incidents": incidents,
            "resources": resources,
            "assignments": assignments,
            "ingestion": ingestion,
            "evaluation": evaluation,
            "audit": audit,
            "intelligence": None,
            "errors": errors,
        }
        st.session_state.snapshot = snapshot

for section, error in snapshot.get("errors", {}).items():
    st.warning(error)

dashboard = snapshot.get("dashboard") or {}
incidents = snapshot.get("incidents") or []
resources = snapshot.get("resources") or []
assignments = snapshot.get("assignments") or []

if page == "Overall Dashboard":
    st.title("Overall Dashboard")
    cols = st.columns(6)
    fields = [
        ("Total incidents", "total_incidents"),
        ("Pending incidents", "pending_incidents"),
        ("Critical incidents", "critical_incidents"),
        ("Total resources", "total_resources"),
        ("Available resources", "available_resources"),
        ("Unavailable resources", "unavailable_resources"),
    ]
    for col, (label, key) in zip(cols, fields):
        col.metric(label, dashboard.get(key, "Unavailable"))
    assignment_total = len(assignments)
    completed = sum(1 for item in assignments if item.get("status") == "COMPLETED")
    c1, c2 = st.columns(2)
    c1.metric("Total assignments", assignment_total)
    c2.metric("Completed assignments", completed)

    if incidents:
        df = pd.DataFrame(incidents)
        c1, c2 = st.columns(2)
        c1.bar_chart(df["severity"].fillna("Unknown").value_counts().sort_index())
        c1.caption("Incidents by severity")
        c2.bar_chart(df["disaster_type"].fillna("Unknown").value_counts())
        c2.caption("Incidents by disaster type")
    if resources:
        resource_df = pd.DataFrame(resources)
        st.bar_chart(resource_df["availability"].fillna(False).value_counts())
        st.caption("Resource availability")
    if assignments:
        assignment_df = pd.DataFrame(assignments)
        st.bar_chart(assignment_df["status"].fillna("UNKNOWN").value_counts())
        st.caption("Assignment status")
    st.subheader("Incident priority distribution")
    st.info("Priority is not stored on incident records. Run Intelligence Insights for a selected incident; no analysis is triggered automatically.")

elif page == "Incident Insights":
    st.title("Incident Insights")
    if incidents:
        df = pd.DataFrame(incidents)
        c1, c2, c3 = st.columns(3)
        severity_filter = c1.multiselect("Severity", sorted(df["severity"].dropna().unique().tolist()))
        type_filter = c2.multiselect("Disaster type", sorted(df["disaster_type"].dropna().unique().tolist()))
        status_filter = c3.multiselect("Status", sorted(df["status"].dropna().unique().tolist()))
        filtered = df.copy()
        if severity_filter:
            filtered = filtered[filtered["severity"].isin(severity_filter)]
        if type_filter:
            filtered = filtered[filtered["disaster_type"].isin(type_filter)]
        if status_filter:
            filtered = filtered[filtered["status"].isin(status_filter)]
        columns = ["id", "title", "disaster_type", "severity", "status", "latitude", "longitude",
                   "created_at", "data_classification", "possible_duplicate", "duplicate_reason"]
        st.dataframe(filtered[[c for c in columns if c in filtered.columns]], use_container_width=True)
    else:
        st.info("No incident records were returned by the accessible API.")

elif page == "Resource Insights":
    st.title("Resource Insights")
    if resources:
        df = pd.DataFrame(resources)
        columns = ["id", "name", "resource_type", "availability", "capacity", "latitude",
                   "longitude", "data_classification", "capability"]
        st.dataframe(df[[c for c in columns if c in df.columns]], use_container_width=True)
        st.bar_chart(df["availability"].fillna(False).value_counts())
    else:
        st.info("No resource records were returned by the accessible API.")

elif page == "Intelligence Insights":
    st.title("Intelligence Insights")
    st.caption("Advisory only; no result creates or reserves an assignment.")
    if role not in ("ADMIN", "DISPATCHER", "ANALYST"):
        st.warning("Intelligence analysis requires ADMIN, DISPATCHER, or ANALYST role.")
    elif not incidents:
        st.info("No incident records are available for on-demand analysis.")
    else:
        incident_ids = [item["id"] for item in incidents]
        selected = st.selectbox("Incident", incident_ids)
        if st.button("Analyze selected incident"):
            try:
                result = api.post("/intelligence/analyze", {"incident_id": selected})
                snapshot["intelligence"] = result
                st.session_state.snapshot = snapshot
                triage = result.get("triage")
                if triage:
                    st.metric("Priority", triage.get("priority", "Unavailable"))
                dispatch = result.get("dispatch_recommendation")
                if dispatch:
                    st.write("Advisory status:", "No dispatch performed" if not dispatch.get("dispatch_performed") else "Unexpected dispatch flag")
                st.dataframe(pd.DataFrame(result.get("recommended_resources") or []), use_container_width=True)
                st.dataframe(pd.DataFrame(result.get("routing_estimates") or []), use_container_width=True)
                st.write("Matching reason:", result.get("resource_matching_reason", "Unavailable"))
            except ApiError as error:
                st.error(str(error))

elif page == "Assignment Insights":
    st.title("Assignment Insights")
    if assignments:
        df = pd.DataFrame(assignments)
        columns = ["id", "incident_id", "resource_id", "status", "approval_status", "route_status",
                   "estimated_distance_km", "assignment_reason", "approved_by", "created_at"]
        st.dataframe(df[[c for c in columns if c in df.columns]], use_container_width=True)
        st.bar_chart(df["status"].fillna("UNKNOWN").value_counts())
        st.caption("Assignment status; this page cannot approve, reject, activate, complete, or cancel assignments.")
    else:
        st.info("No assignment records were returned by the accessible API.")

elif page == "Ingestion Insights":
    st.title("Ingestion Insights")
    ingestion = snapshot.get("ingestion")
    if ingestion:
        st.write({"enabled": ingestion.get("enabled"), "scheduler_running": ingestion.get("scheduler_running")})
        sources = ingestion.get("sources") or []
        if sources:
            st.dataframe(pd.DataFrame(sources), use_container_width=True)
        else:
            st.info("No source status records were returned.")
    else:
        st.info("Ingestion status was unavailable or inaccessible.")
    st.caption("The dashboard never triggers ingestion.")

elif page == "Evaluation Insights":
    st.title("Evaluation Insights")
    evaluation = snapshot.get("evaluation")
    if evaluation:
        st.caption(f"Distance method: {evaluation.get('distance_method', 'Unavailable')}")
        st.info(str(evaluation.get("interpretation", "No interpretation was returned.")))
        scenarios = evaluation.get("scenarios") or []
        if scenarios:
            rows = []
            for scenario in scenarios:
                for strategy in scenario.get("strategies") or []:
                    metrics = dict(strategy.get("metrics") or {})
                    rows.append({
                        "scenario": scenario.get("scenario"),
                        "data_label": scenario.get("data_label"),
                        "strategy": strategy.get("strategy"),
                        **metrics,
                    })
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
        else:
            st.info("No simulated evaluation scenarios were returned.")
    else:
        st.info("Evaluation results were unavailable or inaccessible.")

elif page == "Audit Insights":
    st.title("Audit Insights")
    if role != "ADMIN":
        st.warning("Audit logs are restricted to the ADMIN role.")
    elif snapshot.get("audit"):
        audit = snapshot["audit"]
        st.write(f"Showing {len(audit.get('items', []))} of {audit.get('total', 0)} audit records")
        st.dataframe(pd.DataFrame(audit.get("items", [])), use_container_width=True)
    else:
        st.info("No audit records were returned or the section was inaccessible.")

st.divider()
st.subheader("Download complete system report")
if st.button("DOWNLOAD COMPLETE SYSTEM REPORT (PDF)", type="primary"):
    try:
        pdf = generate_report(snapshot, user.get("username", "authenticated user"))
        st.download_button(
            "Download PDF",
            data=pdf,
            file_name=f"Disaster_Relief_Engine_Report_{pd.Timestamp.now():%Y-%m-%d}.pdf",
            mime="application/pdf",
        )
    except Exception as error:
        st.error(f"Could not generate the PDF report: {type(error).__name__}.")

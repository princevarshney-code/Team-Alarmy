from datetime import datetime
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _count_chart(labels, counts, title, color="#1f77b4"):
    import plotly.graph_objects as go

    fig = go.Figure(
        data=[
            go.Bar(
                x=list(labels),
                y=list(counts),
                marker_color=color,
                text=list(counts),
                textposition="outside",
            )
        ]
    )
    fig.update_layout(
        title=title,
        xaxis_title="Category",
        yaxis_title="Count",
        template="plotly_white",
        margin=dict(l=55, r=25, t=60, b=55),
    )
    return fig


def _export_chart(fig, title: str) -> tuple[bytes | None, str | None]:
    try:
        image = fig.to_image(format="png", width=900, height=500, scale=1.5)
        if not image:
            return None, f"{title}: Plotly returned no image."
        return image, None
    except ImportError as error:
        return None, f"{title}: chart export dependency is unavailable ({error})."
    except Exception as error:
        return None, f"{title}: chart export failed ({type(error).__name__}: {error})."


def _pdf_chart(title: str, image: bytes) -> list:
    picture = Image(BytesIO(image), width=500, height=278)
    picture.hAlign = "CENTER"
    return [Paragraph(title, getSampleStyleSheet()["Heading2"]), picture, Spacer(1, 10)]


def _table(headers: list[str], rows: list[list[Any]], widths=None) -> Table:
    data = [[str(value) for value in row] for row in rows]
    table = Table([headers] + data, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e78")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#edf3f8")]),
    ]))
    return table


def generate_report(snapshot: dict[str, Any], username: str) -> bytes:
    buffer = BytesIO()

    def page_number(canvas: Canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(A4[0] - 0.5 * inch, 0.35 * inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=42,
        bottomMargin=42,
        title="Disaster Relief Engine Report",
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="TitleCenter", parent=styles["Title"], alignment=TA_CENTER))
    story = [
        Paragraph("Disaster Relief Engine", styles["TitleCenter"]),
        Spacer(1, 10),
        Paragraph(f"System-wide accessible snapshot for {username}", styles["Heading2"]),
        Paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", styles["Normal"]),
        Spacer(1, 12),
    ]

    story.append(Paragraph("Executive Summary", styles["Heading1"]))
    dashboard = snapshot.get("dashboard") or {}
    story.append(Paragraph(
        "This report presents only data returned to the authenticated user by the existing FastAPI APIs. "
        "It does not include write operations, hidden records, secrets, or unavailable metrics.",
        styles["Normal"],
    ))
    story.append(Spacer(1, 8))
    story.append(_table(
        ["Metric", "Value"],
        [[key.replace("_", " ").title(), value] for key, value in dashboard.items()],
        [320, 120],
    ))

    sections = [
        ("Incident Insights", "incidents", ["id", "title", "disaster_type", "severity", "status", "data_classification"]),
        ("Resource Availability", "resources", ["id", "name", "resource_type", "availability", "capacity", "data_classification"]),
        ("Assignment Insights", "assignments", ["id", "incident_id", "resource_id", "status", "approval_status", "route_status"]),
    ]
    for heading, key, fields in sections:
        story += [PageBreak(), Paragraph(heading, styles["Heading1"])]
        rows = snapshot.get(key)
        if isinstance(rows, list) and rows:
            table_rows = [[row.get(field, "") for field in fields] for row in rows]
            story.append(_table([field.replace("_", " ").title() for field in fields], table_rows))
        else:
            story.append(Paragraph("No accessible records or section data were available.", styles["Normal"]))

    story += [PageBreak(), Paragraph("Analytics and Visualizations", styles["Heading1"])]
    analytics_errors = []
    chart_count = 0
    incidents = snapshot.get("incidents") or []

    if incidents:
        severity_counts = {}
        for incident in incidents:
            key = str(incident.get("severity") if incident.get("severity") is not None else "Unknown")
            severity_counts[key] = severity_counts.get(key, 0) + 1
        keys = sorted(severity_counts, key=lambda value: (value == "Unknown", str(value)))
        fig = _count_chart(keys, [severity_counts[key] for key in keys], "Incident Severity Distribution")
        image, error = _export_chart(fig, "Incident Severity Distribution")
        if image:
            story += _pdf_chart("Incident Severity Distribution", image)
            chart_count += 1
        else:
            analytics_errors.append(error)

        disaster_counts = {}
        for incident in incidents:
            key = str(incident.get("disaster_type") or "Unknown")
            disaster_counts[key] = disaster_counts.get(key, 0) + 1
        keys = list(disaster_counts)
        fig = _count_chart(keys, [disaster_counts[key] for key in keys], "Disaster Type Distribution", "#2ca02c")
        image, error = _export_chart(fig, "Disaster Type Distribution")
        if image:
            story += _pdf_chart("Disaster Type Distribution", image)
            chart_count += 1
        else:
            analytics_errors.append(error)

        trend = {}
        for incident in incidents:
            created = incident.get("created_at")
            date = str(created)[:10] if created else "Unknown"
            trend[date] = trend.get(date, 0) + 1
        trend_keys = sorted(key for key in trend if key != "Unknown")
        if "Unknown" in trend:
            trend_keys.append("Unknown")
        if trend_keys:
            fig = _count_chart(trend_keys, [trend[key] for key in trend_keys], "Incident Trends", "#9467bd")
            image, error = _export_chart(fig, "Incident Trends")
            if image:
                story += _pdf_chart("Incident Trends", image)
                chart_count += 1
            else:
                analytics_errors.append(error)
    else:
        story.append(Paragraph("Incident charts unavailable: no incident records were returned.", styles["Normal"]))

    resources = snapshot.get("resources") or []
    if resources:
        availability = {"Available": 0, "Unavailable": 0}
        for resource in resources:
            availability["Available" if resource.get("availability") is True else "Unavailable"] += 1
        fig = _count_chart(list(availability), list(availability.values()), "Resource Availability", "#ff7f0e")
        image, error = _export_chart(fig, "Resource Availability")
        if image:
            story += _pdf_chart("Resource Availability", image)
            chart_count += 1
        else:
            analytics_errors.append(error)
    else:
        story.append(Paragraph("Resource Availability chart unavailable: no resource records were returned.", styles["Normal"]))

    assignments = snapshot.get("assignments") or []
    if assignments:
        status_counts = {}
        for assignment in assignments:
            key = str(assignment.get("status") or "UNKNOWN")
            status_counts[key] = status_counts.get(key, 0) + 1
        fig = _count_chart(list(status_counts), list(status_counts.values()), "Assignment Analytics", "#d62728")
        image, error = _export_chart(fig, "Assignment Analytics")
        if image:
            story += _pdf_chart("Assignment Analytics", image)
            chart_count += 1
        else:
            analytics_errors.append(error)
    else:
        story.append(Paragraph("Assignment Analytics unavailable: no assignment records were returned.", styles["Normal"]))

    intelligence = snapshot.get("intelligence")
    if intelligence and isinstance(intelligence, dict):
        triage = intelligence.get("triage") or {}
        priority = triage.get("priority")
        if priority:
            fig = _count_chart([str(priority)], [1], "Priority Analytics", "#17becf")
            image, error = _export_chart(fig, "Priority Analytics")
            if image:
                story += _pdf_chart("Priority Analytics", image)
                chart_count += 1
            else:
                analytics_errors.append(error)
        else:
            story.append(Paragraph("Priority Analytics unavailable: no priority was returned by the on-demand analysis.", styles["Normal"]))
    else:
        story.append(Paragraph("Priority Analytics unavailable: no on-demand analysis was performed.", styles["Normal"]))

    evaluation = snapshot.get("evaluation")
    if evaluation:
        evaluation_rows = []
        for scenario in evaluation.get("scenarios") or []:
            for strategy in scenario.get("strategies") or []:
                metrics = strategy.get("metrics") or {}
                evaluation_rows.append({
                    "label": f"{scenario.get('scenario', 'Scenario')} - {strategy.get('strategy', 'Strategy')}",
                    "incident_coverage_percent": metrics.get("incident_coverage_percent"),
                    "resource_utilization_percent": metrics.get("resource_utilization_percent"),
                })
        labels = [row["label"] for row in evaluation_rows]
        coverage = [row["incident_coverage_percent"] for row in evaluation_rows if row["incident_coverage_percent"] is not None]
        utilization = [row["resource_utilization_percent"] for row in evaluation_rows if row["resource_utilization_percent"] is not None]
        if labels and (coverage or utilization):
            import plotly.graph_objects as go

            fig = go.Figure()
            if coverage:
                fig.add_trace(go.Bar(name="Incident Coverage (%)", x=labels, y=coverage))
            if utilization:
                fig.add_trace(go.Bar(name="Resource Utilization (%)", x=labels, y=utilization))
            fig.update_layout(
                title="Simulated Evaluation Visualizations",
                barmode="group",
                template="plotly_white",
                yaxis_title="Percent",
                margin=dict(l=55, r=25, t=60, b=130),
            )
            image, error = _export_chart(fig, "Simulated Evaluation Visualizations")
            if image:
                story += _pdf_chart("Simulated Evaluation Visualizations", image)
                chart_count += 1
            else:
                analytics_errors.append(error)
        else:
            story.append(Paragraph("Evaluation visualizations unavailable: no chartable percentage metrics were returned.", styles["Normal"]))

    if analytics_errors:
        story += [Spacer(1, 8), Paragraph("Chart export issues", styles["Heading2"])]
        for error in analytics_errors:
            story.append(Paragraph(f"- {error}", styles["Normal"]))
    else:
        story.append(Paragraph(f"Embedded chart count: {chart_count}.", styles["Normal"]))

    story += [PageBreak(), Paragraph("Severity and Disaster-Type Distribution", styles["Heading1"])]
    incidents = snapshot.get("incidents") or []
    severity = {}
    disaster_types = {}
    for incident in incidents:
        sev = str(incident.get("severity", "UNKNOWN"))
        kind = str(incident.get("disaster_type", "UNKNOWN"))
        severity[sev] = severity.get(sev, 0) + 1
        disaster_types[kind] = disaster_types.get(kind, 0) + 1
    if incidents:
        story.append(_table(["Severity", "Count"], severity.items(), [320, 120]))
        story.append(Spacer(1, 8))
        story.append(_table(["Disaster Type", "Count"], disaster_types.items(), [320, 120]))
    else:
        story.append(Paragraph("No accessible incident records were available.", styles["Normal"]))

    story += [PageBreak(), Paragraph("Intelligence and Advisory Analysis", styles["Heading1"])]
    intelligence = snapshot.get("intelligence")
    if intelligence:
        story.append(_table(
            ["Item", "Value"],
            [[k, v] for k, v in intelligence.items()],
            [180, 260],
        ))
    else:
        story.append(Paragraph(
            "No on-demand intelligence analysis was performed. The dashboard does not automatically trigger analysis.",
            styles["Normal"],
        ))

    story += [PageBreak(), Paragraph("Ingestion Source Status", styles["Heading1"])]
    ingestion = snapshot.get("ingestion")
    if ingestion:
        source_rows = ingestion.get("sources") if isinstance(ingestion, dict) else None
        if isinstance(source_rows, list) and source_rows:
            fields = ["source", "enabled", "configured", "last_attempt_at", "last_successful_fetch_at",
                      "events_fetched", "incidents_created", "incidents_updated",
                      "duplicates_skipped", "records_skipped", "last_error"]
            story.append(_table(
                [field.replace("_", " ").title() for field in fields],
                [[row.get(field, "") for field in fields] for row in source_rows],
                [55, 35, 42, 62, 62, 45, 48, 48, 48, 48, 65],
            ))
        else:
            story.append(Paragraph("No ingestion source status was returned.", styles["Normal"]))
    else:
        story.append(Paragraph("Ingestion status was unavailable or inaccessible.", styles["Normal"]))

    story += [PageBreak(), Paragraph("Evaluation Results", styles["Heading1"])]
    evaluation = snapshot.get("evaluation")
    if evaluation:
        story.append(Paragraph(
            f"Distance method: {evaluation.get('distance_method', 'Unavailable')}",
            styles["Normal"],
        ))
        story.append(Paragraph(
            str(evaluation.get("interpretation", "No interpretation was returned.")),
            styles["Normal"],
        ))
        scenarios = evaluation.get("scenarios") or []
        if scenarios:
            metric_fields = [
                "incident_coverage_percent", "allocation_conflicts",
                "estimated_travel_cost_km", "recommendation_latency_ms",
                "resource_utilization_percent", "replanning_attempts",
                "replanning_successes", "replanning_success_percent",
                "explainability_percent",
            ]
            rows = []
            for scenario in scenarios:
                for strategy in scenario.get("strategies") or []:
                    metrics = strategy.get("metrics") or {}
                    rows.append([
                        scenario.get("scenario"),
                        "SIMULATED",
                        strategy.get("strategy"),
                        *[metrics.get(field, "") for field in metric_fields],
                    ])
            headers = ["Scenario", "Label", "Strategy"] + [
                field.replace("_", " ").title() for field in metric_fields
            ]
            story.append(_table(headers, rows))
        else:
            story.append(Paragraph("No simulated scenarios were returned.", styles["Normal"]))
    else:
        story.append(Paragraph("Evaluation results were unavailable or inaccessible.", styles["Normal"]))

    story += [PageBreak(), Paragraph("Data Provenance and Classification", styles["Heading1"])]
    classifications = {"REAL_API": 0, "VERIFIED_MANUAL": 0, "SIMULATED": 0, "ESTIMATED": 0, "UNKNOWN": 0}
    for incident in incidents:
        label = str(incident.get("data_classification") or "UNKNOWN")
        if label in classifications:
            classifications[label] += 1
    for resource in snapshot.get("resources") or []:
        label = str(resource.get("data_classification") or "UNKNOWN")
        if label in classifications:
            classifications[label] += 1
    story.append(_table(
        ["Classification", "Incident/Resource Record Count"],
        [[label, count] for label, count in classifications.items()],
        [320, 120],
    ))
    story.append(Spacer(1, 12))
    story.append(Paragraph("System Limitations and Safety Disclaimer", styles["Heading1"]))
    limitations = [
        "This is an academic decision-support prototype.",
        "It does not autonomously dispatch real emergency vehicles or personnel.",
        "Human approval is required for stored assignment proposals.",
        "Simulated evaluation data is not proof of real-world effectiveness.",
        "Straight-line distance is not actual road travel time or route distance.",
        "External feeds may be delayed, incomplete, revised, or unavailable.",
        "The system is not certified for operational emergency response.",
    ]
    for item in limitations:
        story.append(Paragraph(f"- {item}", styles["Normal"]))

    doc.build(story, onFirstPage=page_number, onLaterPages=page_number)
    return buffer.getvalue()

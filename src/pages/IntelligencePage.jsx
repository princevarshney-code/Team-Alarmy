import { useState } from "react";
import { BrainCircuit } from "lucide-react";
import DataTable from "../components/DataTable";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ClassificationBadge, StatusBadge } from "../components/Badges";
import { EmptyState, ErrorMessage } from "../components/Feedback";
import OperationsMap from "../components/OperationsMap";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { formatDate } from "../utils/format";

export default function IntelligencePage() {
  const query = useApiQuery("/api/incidents");
  const incidents = query.data || [];
  const [incidentId, setIncidentId] = useState("");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [analyzing, setAnalyzing] = useState(false);

  async function analyze(event) {
    event.preventDefault();
    if (!incidentId) {
      setError("Select an incident to analyze.");
      return;
    }
    setAnalyzing(true);
    setError("");
    setResult(null);
    try {
      const { data } = await api.post("/intelligence/analyze", { incident_id: Number(incidentId) });
      setResult(data);
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setAnalyzing(false);
    }
  }

  const resourcesById = new Map((result?.recommended_resources || []).map((resource) => [resource.id, resource]));
  const routingColumns = [
    { key: "resource_id", label: "Resource", render: (row) => resourcesById.get(row.resource_id)?.name || `Resource #${row.resource_id}` },
    { key: "distance_km", label: "Estimated distance", render: (row) => `${Number(row.distance_km).toFixed(1)} km` },
    { key: "method", label: "Method" },
  ];

  return (
    <div className="intelligence-page">
      <PageHeader title="Intelligence analysis" description="Run advisory triage and resource matching for an existing incident." />
      <section className="panel">
        <div className="panel-heading"><div><h2>Select incident</h2><p>Analysis results are recommendations only; resources are not dispatched.</p></div></div>
        <div className="panel-body">
          <form className="form-grid" onSubmit={analyze}>
            <label className="form-span">Incident<select required value={incidentId} onChange={(event) => setIncidentId(event.target.value)} disabled={query.loading}>
              <option value="">Choose an incident…</option>
              {incidents.map((incident) => <option key={incident.id} value={incident.id}>#{incident.id} · {incident.title} ({incident.disaster_type})</option>)}
            </select></label>
            <div className="form-actions form-span"><button className="button button-primary" disabled={analyzing || query.loading || incidents.length === 0}><BrainCircuit size={15} />{analyzing ? "Analyzing…" : "Run analysis"}</button></div>
          </form>
          <ErrorMessage>{query.error || error}</ErrorMessage>
          {query.loading && <LoadingState />}
          {!query.loading && !query.error && incidents.length === 0 && <EmptyState>No incidents are available for analysis.</EmptyState>}
        </div>
      </section>

      {result && (
        <div className="analysis-results">
          <section className="panel">
            <div className="panel-heading"><div><h2>Analysis result</h2><p>Incident #{result.incident.id} · {result.incident.title}</p></div><ClassificationBadge value={result.incident.data_classification} /></div>
            <div className="panel-body">
              <div className="advisory-note">Advisory only. This analysis does not approve assignments or dispatch resources.</div>
              <div className="metric-grid" style={{ marginTop: 13 }}>
                <div className="metric-card"><span>Triage priority</span><strong>{result.triage?.priority || "Not assessed"}</strong></div>
                <div className="metric-card"><span>Recommended severity</span><strong>{result.triage?.recommended_severity ?? "—"}</strong></div>
                <div className="metric-card"><span>Validation</span><strong><StatusBadge value={result.validation.is_valid ? "valid" : "needs review"} /></strong></div>
              </div>
              {result.triage?.reasoning && <div className="detail-notes"><strong>Triage reasoning</strong><p>{result.triage.reasoning}</p></div>}
              <div className="detail-notes"><strong>Resource matching</strong><p>{result.resource_matching_reason}</p></div>
              {result.validation.errors?.length > 0 && <div className="detail-notes"><strong>Validation errors</strong><ul className="warning-list">{result.validation.errors.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>}
              {[...(result.validation.warnings || []), ...(result.incident.confidence_warnings || [])].length > 0 && (
                <div className="detail-notes"><strong>Warnings</strong><ul className="warning-list">{[...(result.validation.warnings || []), ...(result.incident.confidence_warnings || [])].map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></div>
              )}
              {result.dispatch_recommendation && <div className="detail-notes"><strong>Dispatch recommendation (not executed)</strong><p>{result.dispatch_recommendation.recommendation}</p><p>Dispatch performed: {result.dispatch_recommendation.dispatch_performed ? "Yes" : "No"}</p></div>}
            </div>
          </section>
          <div className="dashboard-grid">
            <section className="panel">
              <div className="panel-heading"><div><h2>Recommended resources</h2><p>These are advisory suggestions and require a separate assignment proposal and approval.</p></div></div>
              <DataTable
                columns={[
                  { key: "name", label: "Resource" },
                  { key: "resource_type", label: "Type" },
                  { key: "capability", label: "Capability" },
                  { key: "capacity", label: "Capacity" },
                  { key: "availability", label: "Availability", render: (row) => <StatusBadge value={row.availability ? "available" : "unavailable"} /> },
                  { key: "approval_status", label: "Status", render: (row) => <StatusBadge value={row.approval_status} /> },
                ]}
                rows={result.recommended_resources || []}
                empty="No resources were recommended."
              />
            </section>
            <section className="panel">
              <div className="panel-heading"><div><h2>Routing estimates</h2><p>Backend distance estimates; not road directions.</p></div></div>
              <DataTable columns={routingColumns} rows={result.routing_estimates || []} empty="No routing estimates returned." />
            </section>
          </div>
          <section className="panel">
            <div className="panel-heading"><div><h2>Incident coordinates</h2><p>{formatDate(result.incident.created_at)}</p></div></div>
            <OperationsMap incidents={[result.incident]} resources={result.recommended_resources || []} height={300} />
          </section>
        </div>
      )}
    </div>
  );
}

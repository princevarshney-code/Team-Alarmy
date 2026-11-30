import { useState } from "react";
import { ExternalLink, Play, RefreshCw } from "lucide-react";
import DataTable from "../components/DataTable";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ClassificationBadge, StatusBadge } from "../components/Badges";
import { ErrorMessage, SuccessMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { canTriggerIngestion } from "../utils/permissions";
import { formatDate } from "../utils/format";
import { useAuth } from "../context/AuthContext";

export default function IngestionPage() {
  const { user } = useAuth();
  const statusQuery = useApiQuery("/ingestion/status");
  const incidentsQuery = useApiQuery("/ingestion/incidents", { offset: 0, limit: 50 });
  const [runResult, setRunResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function runIngestion() {
    setBusy(true);
    setError("");
    setRunResult(null);
    try {
      const { data } = await api.post("/ingestion/run");
      setRunResult(data);
      statusQuery.reload();
      incidentsQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const ingestedRows = (incidentsQuery.data?.items || []).map((item) => ({
    ...item.incident,
    source_names: item.sources.map((source) => source.source).join(", "),
    last_fetched: item.sources.map((source) => source.last_fetched_at).sort().reverse()[0],
    classification: item.data_classification,
  }));
  const columns = [
    { key: "title", label: "Incident" },
    { key: "disaster_type", label: "Type" },
    { key: "source_names", label: "Source" },
    { key: "severity", label: "Severity", render: (row) => row.severity ?? "Unknown" },
    { key: "classification", label: "Classification", render: (row) => <ClassificationBadge value={row.classification} /> },
    { key: "last_fetched", label: "Last fetched", render: (row) => formatDate(row.last_fetched) },
  ];

  return (
    <>
      <PageHeader
        title="Data ingestion"
        description="Monitor source polling and imported event records."
        actions={<>
          <button className="button" onClick={() => { statusQuery.reload(); incidentsQuery.reload(); }}><RefreshCw size={14} /> Refresh</button>
          {canTriggerIngestion(user?.role) && <button className="button button-primary" disabled={busy} onClick={runIngestion}><Play size={14} />{busy ? "Running…" : "Run ingestion"}</button>}
        </>}
      />
      <ErrorMessage>{error || statusQuery.error || incidentsQuery.error}</ErrorMessage>
      {runResult && <section className="panel">
        <div className="panel-heading"><div><h2>Latest manual run</h2><p>{formatDate(runResult.started_at)} — {formatDate(runResult.completed_at)}</p></div><StatusBadge value={runResult.status} /></div>
        <DataTable
          columns={[
            { key: "source", label: "Source" },
            { key: "status", label: "Status", render: (row) => <StatusBadge value={row.status} /> },
            { key: "events_fetched", label: "Fetched" },
            { key: "incidents_created", label: "Created" },
            { key: "incidents_updated", label: "Updated" },
            { key: "duplicates_skipped", label: "Duplicates skipped" },
            { key: "error", label: "Error" },
          ]}
          rows={runResult.sources || []}
          empty="No source results were returned."
        />
      </section>}
      <section className="panel">
        <div className="panel-heading"><div><h2>Configured sources</h2><p>Current source state reported by the backend.</p></div></div>
        {statusQuery.loading && !statusQuery.data ? <LoadingState /> : statusQuery.data ? (
          <div className="panel-body">
            <p className="text-muted">Scheduler: <StatusBadge value={statusQuery.data.scheduler_running ? "active" : "inactive"} /> · Ingestion enabled: {statusQuery.data.enabled ? "Yes" : "No"}</p>
            <div className="source-list">
              {(statusQuery.data.sources || []).map((source) => (
                <article className="source-row" key={source.source}>
                  <div>
                    <h3>{source.source} <StatusBadge value={source.enabled ? (source.configured ? "enabled" : "unconfigured") : "disabled"} /></h3>
                    <p>{source.description}</p>
                    <div className="source-stats">
                      <span>Last attempt: {formatDate(source.last_attempt_at)}</span>
                      <span>Last success: {formatDate(source.last_successful_fetch_at)}</span>
                      <span>Interval: {source.interval_seconds}s</span>
                      <span>Events fetched: {source.events_fetched}</span>
                      <span>Created: {source.incidents_created}</span>
                      <span>Updated: {source.incidents_updated}</span>
                      <span>Duplicates skipped: {source.duplicates_skipped}</span>
                      <span>Records skipped: {source.records_skipped}</span>
                    </div>
                    {source.last_error && <div className="detail-notes"><strong>Latest error:</strong> {source.last_error}</div>}
                    {source.configuration_required && <p>Configuration required: {source.configuration_required}</p>}
                  </div>
                  {source.documentation_url && <a className="button button-small" href={source.documentation_url} target="_blank" rel="noreferrer">Source docs <ExternalLink size={12} /></a>}
                </article>
              ))}
            </div>
          </div>
        ) : <div className="panel-body"><div className="state-message">Ingestion status is unavailable.</div></div>}
      </section>
      <section className="panel">
        <div className="panel-heading"><div><h2>Recently ingested incidents</h2><p>Latest 50 records returned by the ingestion API.</p></div></div>
        {incidentsQuery.loading && !incidentsQuery.data ? <LoadingState /> : <DataTable columns={columns} rows={ingestedRows} empty="No ingested incidents are available." />}
        {incidentsQuery.data && <div className="panel-body text-muted">Showing {ingestedRows.length} of {incidentsQuery.data.total} ingested incident(s).</div>}
      </section>
    </>
  );
}

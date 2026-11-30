import { useMemo, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import DataTable from "../components/DataTable";
import OperationsMap from "../components/OperationsMap";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ErrorMessage, SuccessMessage } from "../components/Feedback";
import { ClassificationBadge, StatusBadge } from "../components/Badges";
import useApiQuery from "../hooks/useApiQuery";
import { formatDate } from "../utils/format";
import { withEffectiveAvailability } from "../utils/resources";

const emptySummary = {
  total_incidents: "—",
  pending_incidents: "—",
  critical_incidents: "—",
  total_resources: "—",
  available_resources: "—",
  unavailable_resources: "—",
};

function SeverityTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return <div className="chart-tooltip">{`Severity ${label}: ${payload[0].value} incident(s)`}</div>;
}

export default function DashboardPage() {
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState("");
  const [refreshSuccess, setRefreshSuccess] = useState("");
  const refreshLockRef = useRef(false);
  const summaryQuery = useApiQuery("/api/dashboard/summary");
  const incidentQuery = useApiQuery("/api/incidents");
  const resourceQuery = useApiQuery("/api/resources");
  const availableResourceQuery = useApiQuery("/api/resources/available");
  const summary = summaryQuery.data || emptySummary;
  const incidents = incidentQuery.data || [];
  const resources = resourceQuery.data || [];
  const resourceRows = useMemo(
    () => withEffectiveAvailability(resources, availableResourceQuery.data),
    [resources, availableResourceQuery.data],
  );
  const recentIncidents = [...incidents].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)).slice(0, 6);
  const severityData = useMemo(
    () => [1, 2, 3, 4, 5].map((severity) => ({
      severity,
      incidents: incidents.filter((incident) => incident.severity === severity).length,
    })),
    [incidents],
  );
  const dashboardQueries = [summaryQuery, incidentQuery, resourceQuery, availableResourceQuery];
  const dashboardLoading = dashboardQueries.some((query) => query.loading);

  async function refresh() {
    if (refreshLockRef.current || dashboardLoading) return;
    refreshLockRef.current = true;
    setRefreshing(true);
    setRefreshError("");
    setRefreshSuccess("");
    try {
      const results = await Promise.all(dashboardQueries.map((query) => query.reload()));
      if (results.some((result) => result.error)) {
        setRefreshError("Dashboard refresh was incomplete. Some displayed data may be stale; see the affected section for details.");
      } else {
        setRefreshSuccess("Dashboard data refreshed successfully.");
      }
    } catch (error) {
      setRefreshError(error instanceof Error ? `Dashboard refresh failed: ${error.message}` : "Dashboard refresh failed unexpectedly.");
    } finally {
      refreshLockRef.current = false;
      setRefreshing(false);
    }
  };

  const incidentColumns = [
    { key: "title", label: "Incident" },
    { key: "disaster_type", label: "Type" },
    { key: "severity", label: "Severity", render: (row) => row.severity ?? "Unknown" },
    { key: "status", label: "Status", render: (row) => <StatusBadge value={row.status} /> },
    { key: "created_at", label: "Reported", render: (row) => formatDate(row.created_at) },
    { key: "data_classification", label: "Classification", render: (row) => <ClassificationBadge value={row.data_classification} /> },
  ];

  return (
    <div className="dashboard-page">
      <PageHeader
        title="Operations overview"
        description="Live incident and resource information from the Disaster Relief Engine."
        actions={(
          <button className="button" onClick={refresh} disabled={refreshing || dashboardLoading} aria-busy={refreshing}>
            <RefreshCw className={`dashboard-refresh-icon${refreshing ? " is-spinning" : ""}`} size={14} />
            {refreshing ? "Refreshing..." : "Refresh Data"}
          </button>
        )}
      />
      <ErrorMessage>{refreshError}</ErrorMessage>
      <SuccessMessage>{refreshSuccess}</SuccessMessage>
      <ErrorMessage>{summaryQuery.error}</ErrorMessage>
      {(summaryQuery.loading && !summaryQuery.data) ? <LoadingState /> : (
        <section className="stats-grid" aria-label="Operational summary">
          {[
            ["Total incidents", summary.total_incidents],
            ["Pending incidents", summary.pending_incidents],
            ["Critical incidents", summary.critical_incidents],
            ["Total resources", summary.total_resources],
            ["Available resources", summary.available_resources],
            ["Unavailable resources", summary.unavailable_resources],
          ].map(([label, value]) => (
            <div className={`stat-card${label === "Critical incidents" ? " stat-card-critical" : ""}`} key={label}>
              <div className="stat-label">{label}</div>
              <div className="stat-value">{value}</div>
            </div>
          ))}
        </section>
      )}
      <div className="dashboard-grid">
        <section className="panel">
          <div className="panel-heading"><div><h2>Incident and resource locations</h2><p>Coordinates supplied by the backend records.</p></div></div>
          {(incidentQuery.loading || resourceQuery.loading || availableResourceQuery.loading)
            && !incidentQuery.data && !resourceQuery.data
            ? <LoadingState />
            : <OperationsMap incidents={incidents} resources={resourceRows} height={310} />}
          <div className="panel-body">
            <ErrorMessage>{incidentQuery.error || resourceQuery.error || availableResourceQuery.error}</ErrorMessage>
          </div>
        </section>
        <section className="panel">
          <div className="panel-heading"><div><h2>Incidents by severity</h2><p>Counts derived from the current incident list.</p></div></div>
          {incidentQuery.loading && !incidentQuery.data ? <LoadingState /> : incidentQuery.error ? <div className="panel-body"><ErrorMessage>{incidentQuery.error}</ErrorMessage></div> : incidents.length === 0 ? <div className="panel-body"><div className="state-message">No incident data available.</div></div> : (
            <div className="panel-body chart-container">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={severityData} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}>
                  <CartesianGrid stroke="var(--chart-grid)" vertical={false} />
                  <XAxis dataKey="severity" tickLine={false} axisLine={{ stroke: "var(--chart-axis)" }} tick={{ fontSize: 10, fill: "var(--muted)" }} />
                  <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: "var(--muted)" }} />
                  <Tooltip content={<SeverityTooltip />} />
                  <Bar dataKey="incidents" fill="var(--accent)" barSize={24} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>
      <section className="panel">
        <div className="panel-heading"><div><h2>Recent incidents</h2><p>Latest records reported to the system.</p></div></div>
        {incidentQuery.loading && !incidentQuery.data ? <LoadingState /> : incidentQuery.error ? <div className="panel-body"><ErrorMessage>{incidentQuery.error}</ErrorMessage></div> : (
          <DataTable columns={incidentColumns} rows={recentIncidents} empty="No incidents have been reported." />
        )}
      </section>
      <section className="panel">
        <div className="panel-heading"><div><h2>Resource availability</h2><p>Current records; committed assignments are reflected in the dashboard aggregate.</p></div></div>
        {(resourceQuery.loading && !resourceQuery.data)
          || (availableResourceQuery.loading && !availableResourceQuery.data)
          ? <LoadingState />
          : <DataTable
            columns={[
              { key: "name", label: "Resource" },
              { key: "resource_type", label: "Type" },
              { key: "capacity", label: "Capacity" },
              { key: "availability", label: "Availability", render: (row) => <StatusBadge value={row.effectiveAvailability === null ? "unknown" : row.effectiveAvailability ? "available" : "unavailable"} /> },
              { key: "data_classification", label: "Classification", render: (row) => <ClassificationBadge value={row.data_classification} /> },
            ]}
            rows={resourceRows.slice(0, 6)}
            empty={resourceQuery.error || "No resources have been registered."}
          />}
        {(resourceQuery.error || availableResourceQuery.error) && <div className="panel-body"><ErrorMessage>{resourceQuery.error || availableResourceQuery.error}</ErrorMessage></div>}
      </section>
    </div>
  );
}

import { useMemo, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import DataTable from "../components/DataTable";
import Modal from "../components/Modal";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { StatusBadge } from "../components/Badges";
import { EmptyState, ErrorMessage, SuccessMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { canManageOperations } from "../utils/permissions";
import { formatDate } from "../utils/format";
import { useAuth } from "../context/AuthContext";

export default function AssignmentsPage() {
  const { user } = useAuth();
  const assignmentsQuery = useApiQuery("/api/assignments");
  const incidentsQuery = useApiQuery("/api/incidents");
  const resourcesQuery = useApiQuery("/api/resources");
  const assignments = assignmentsQuery.data || [];
  const incidents = incidentsQuery.data || [];
  const resources = resourcesQuery.data || [];
  const [filter, setFilter] = useState("");
  const [proposalOpen, setProposalOpen] = useState(false);
  const [incidentId, setIncidentId] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const canOperate = canManageOperations(user?.role);
  const incidentById = useMemo(() => new Map(incidents.map((item) => [item.id, item])), [incidents]);
  const resourceById = useMemo(() => new Map(resources.map((item) => [item.id, item])), [resources]);
  const filtered = assignments.filter((item) => !filter || item.status === filter);

  function refresh() {
    assignmentsQuery.reload();
    incidentsQuery.reload();
    resourcesQuery.reload();
  }

  async function propose(event) {
    event.preventDefault();
    if (!incidentId) return;
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/api/assignments/recommendations", { incident_id: Number(incidentId) });
      setProposalOpen(false);
      setIncidentId("");
      setFeedback(`${data.length} assignment proposal${data.length === 1 ? "" : "s"} created.`);
      assignmentsQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function decide(assignment, decision) {
    setBusy(true);
    setError("");
    try {
      await api.post(`/api/assignments/${assignment.id}/decision`, { decision });
      setFeedback(`Assignment #${assignment.id} ${decision === "APPROVE" ? "approved" : "rejected"}.`);
      assignmentsQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function complete(assignment) {
    setBusy(true);
    setError("");
    try {
      await api.patch(`/api/assignments/${assignment.id}/status`, { status: "COMPLETED" });
      setFeedback(`Assignment #${assignment.id} completed.`);
      assignmentsQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function replan(assignment) {
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post(`/api/assignments/replan/${assignment.incident_id}`);
      setFeedback(`Replan recorded for incident #${assignment.incident_id}; ${data.revised_recommendation?.length || 0} replacement proposal(s) suggested.`);
      assignmentsQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  const columns = [
    { key: "id", label: "Assignment" , render: (row) => `#${row.id}` },
    { key: "incident_id", label: "Incident", render: (row) => incidentById.get(row.incident_id)?.title || `#${row.incident_id}` },
    { key: "resource_id", label: "Resource", render: (row) => resourceById.get(row.resource_id)?.name || `#${row.resource_id}` },
    { key: "status", label: "Status", render: (row) => <StatusBadge value={row.status} /> },
    { key: "approval_status", label: "Approval", render: (row) => <StatusBadge value={row.approval_status} /> },
    { key: "route_status", label: "Route", render: (row) => <StatusBadge value={row.route_status} /> },
    { key: "estimated_distance_km", label: "Distance", render: (row) => `${Number(row.estimated_distance_km).toFixed(1)} km` },
    { key: "created_at", label: "Created", render: (row) => formatDate(row.created_at) },
    ...(canOperate ? [{
      key: "actions",
      label: "Actions",
      render: (row) => <div className="inline-actions">
        {row.status === "PROPOSED" && row.approval_status === "PENDING" && <>
          <button className="button button-small" disabled={busy} onClick={() => decide(row, "APPROVE")}>Approve</button>
          <button className="button button-small" disabled={busy} onClick={() => decide(row, "REJECT")}>Reject</button>
        </>}
        {["APPROVED", "ACTIVE"].includes(row.status) && <button className="button button-small" disabled={busy} onClick={() => complete(row)}>Complete</button>}
        {["PROPOSED", "APPROVED", "ACTIVE"].includes(row.status) && <button className="button button-small" disabled={busy} onClick={() => replan(row)}>Replan</button>}
      </div>,
    }] : []),
  ];

  const activeStatuses = ["PROPOSED", "APPROVED", "REJECTED", "ACTIVE", "COMPLETED", "CANCELLED"];

  return (
    <>
      <PageHeader
        title="Assignments"
        description="Review suggestions and record explicit human decisions. Proposed assignments do not reserve resources."
        actions={<>
          <button className="button" onClick={refresh}><RefreshCw size={14} /> Refresh</button>
          {canOperate && <button className="button button-primary" onClick={() => { setError(""); setProposalOpen(true); }}><Plus size={15} /> Propose assignments</button>}
        </>}
      />
      <SuccessMessage>{feedback}</SuccessMessage>
      <ErrorMessage>{error || assignmentsQuery.error || incidentsQuery.error || resourcesQuery.error}</ErrorMessage>
      <section className="panel">
        <div className="filter-bar">
          <select className="field-control" value={filter} onChange={(event) => setFilter(event.target.value)} aria-label="Filter assignments by status">
            <option value="">All statuses</option>{activeStatuses.map((status) => <option key={status} value={status}>{status.toLowerCase()}</option>)}
          </select>
          <span className="text-muted">{assignments.length} assignment record(s)</span>
        </div>
        {assignmentsQuery.loading && !assignmentsQuery.data ? <LoadingState /> : <DataTable columns={columns} rows={filtered} empty="No assignments match this status." />}
      </section>
      {assignments.length > 0 && <p className="text-muted">Backend approval checks resource availability, compatibility and concurrent commitments. A conflict response means the proposal needs review; no resource is double-booked by this interface.</p>}

      {proposalOpen && <Modal title="Create assignment proposals" onClose={() => setProposalOpen(false)}>
        <form className="form-stack" onSubmit={propose}>
          <p className="text-muted">The backend will generate proposed assignments for the selected incident. They remain pending until an authorized operator approves them.</p>
          <ErrorMessage>{error}</ErrorMessage>
          {incidentsQuery.loading ? <LoadingState /> : incidents.length === 0 ? <EmptyState>No incidents are available.</EmptyState> : (
            <label>Select incident<select required value={incidentId} onChange={(event) => setIncidentId(event.target.value)}><option value="">Choose an incident…</option>{incidents.map((incident) => <option key={incident.id} value={incident.id}>#{incident.id} · {incident.title}</option>)}</select></label>
          )}
          <div className="form-actions"><button type="button" className="button" onClick={() => setProposalOpen(false)}>Cancel</button><button className="button button-primary" disabled={busy || incidentsQuery.loading || incidents.length === 0}>{busy ? "Creating…" : "Create proposals"}</button></div>
        </form>
      </Modal>}
    </>
  );
}

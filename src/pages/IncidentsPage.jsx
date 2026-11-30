import { useMemo, useState } from "react";
import { Plus, Search } from "lucide-react";
import DataTable from "../components/DataTable";
import Modal from "../components/Modal";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ClassificationBadge, StatusBadge } from "../components/Badges";
import { EmptyState, ErrorMessage, SuccessMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { canDeleteRecords, canManageOperations } from "../utils/permissions";
import { formatDate, toNumber } from "../utils/format";
import { useAuth } from "../context/AuthContext";

const blankIncident = {
  title: "", description: "", disaster_type: "", severity: 3, urgency: 3,
  vulnerability: 3, latitude: "", longitude: "", people_affected: 1,
};

function getIncidentPriority(incident) {
  const severity = Number(incident.severity);
  if (severity === 5) return { className: "incident-priority-critical", label: "CRITICAL (5)" };
  if (severity === 4) return { className: "incident-priority-high", label: "HIGH (4)" };
  return { className: "", label: incident.severity ?? "Unknown" };
}

function IncidentDetails({ incident }) {
  return (
    <>
      <dl className="detail-grid">
        <div className="detail-item"><dt>Incident ID</dt><dd>{incident.id}</dd></div>
        <div className="detail-item"><dt>Disaster type</dt><dd>{incident.disaster_type}</dd></div>
        <div className="detail-item"><dt>Severity</dt><dd>{incident.severity ?? "Unknown"}</dd></div>
        <div className="detail-item"><dt>Urgency</dt><dd>{incident.urgency ?? "Unknown"}</dd></div>
        <div className="detail-item"><dt>Status</dt><dd><StatusBadge value={incident.status} /></dd></div>
        <div className="detail-item"><dt>Data classification</dt><dd><ClassificationBadge value={incident.data_classification} /></dd></div>
        <div className="detail-item"><dt>People affected</dt><dd>{incident.people_affected ?? "Unknown"}</dd></div>
        <div className="detail-item"><dt>Location</dt><dd>{incident.latitude}, {incident.longitude}</dd></div>
        <div className="detail-item"><dt>Reported</dt><dd>{formatDate(incident.created_at)}</dd></div>
        <div className="detail-item"><dt>Duplicate flag</dt><dd>{incident.possible_duplicate ? `Possible duplicate of #${incident.possible_duplicate_of_id ?? "unknown"}` : "No match flagged"}</dd></div>
        <div className="detail-item detail-full"><dt>Description</dt><dd>{incident.description}</dd></div>
      </dl>
      {incident.confidence_warnings?.length > 0 && <div className="detail-notes"><strong>Data confidence notes</strong><ul className="warning-list">{incident.confidence_warnings.map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}</ul></div>}
      {incident.duplicate_reason && <div className="detail-notes"><strong>Duplicate match reason</strong><p>{incident.duplicate_reason}</p></div>}
    </>
  );
}

export default function IncidentsPage() {
  const { user } = useAuth();
  const query = useApiQuery("/api/incidents");
  const incidents = query.data || [];
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [selected, setSelected] = useState(null);
  const [formMode, setFormMode] = useState("");
  const [form, setForm] = useState(blankIncident);
  const [formError, setFormError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [saving, setSaving] = useState(false);

  const types = useMemo(() => [...new Set(incidents.map((item) => item.disaster_type).filter(Boolean))].sort(), [incidents]);
  const filtered = incidents.filter((incident) => {
    const text = `${incident.title} ${incident.description} ${incident.disaster_type}`.toLowerCase();
    return (!search || text.includes(search.toLowerCase()))
      && (!typeFilter || incident.disaster_type === typeFilter)
      && (!severityFilter || String(incident.severity) === severityFilter)
      && (!statusFilter || incident.status === statusFilter);
  });
  const canEdit = canManageOperations(user?.role);

  function openCreate() {
    setForm({ ...blankIncident });
    setFormMode("create");
    setFormError("");
  }

  function openUpdate(incident) {
    setSelected(null);
    setForm({ status: incident.status, severity: incident.severity ?? 3, urgency: incident.urgency ?? 3 });
    setSelected(incident);
    setFormMode("update");
    setFormError("");
  }

  async function submitIncident(event) {
    event.preventDefault();
    setSaving(true);
    setFormError("");
    const payload = formMode === "create"
      ? {
          ...form,
          severity: toNumber(form.severity),
          urgency: toNumber(form.urgency),
          vulnerability: toNumber(form.vulnerability),
          latitude: toNumber(form.latitude),
          longitude: toNumber(form.longitude),
          people_affected: toNumber(form.people_affected),
        }
      : { status: form.status, severity: toNumber(form.severity), urgency: toNumber(form.urgency) };
    try {
      if (formMode === "create") await api.post("/api/incidents", payload);
      else await api.patch(`/api/incidents/${selected.id}`, payload);
      setFormMode("");
      setSelected(null);
      setFeedback(formMode === "create" ? "Incident created." : "Incident updated.");
      query.reload();
    } catch (error) {
      setFormError(getErrorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  async function deleteIncident(incident) {
    if (!window.confirm(`Delete incident "${incident.title}"? This cannot be undone.`)) return;
    try {
      await api.delete(`/api/incidents/${incident.id}`);
      setSelected(null);
      setFeedback("Incident deleted.");
      query.reload();
    } catch (error) {
      setFormError(getErrorMessage(error));
    }
  }

  const columns = [
    { key: "title", label: "Incident", render: (row) => <button className="table-link" onClick={() => setSelected(row)}>{row.title}</button> },
    { key: "disaster_type", label: "Type" },
    { key: "severity", label: "Severity", render: (row) => getIncidentPriority(row).label },
    { key: "status", label: "Status", render: (row) => <StatusBadge value={row.status} /> },
    { key: "data_classification", label: "Classification", render: (row) => <ClassificationBadge value={row.data_classification} /> },
    { key: "created_at", label: "Reported", render: (row) => formatDate(row.created_at) },
  ];

  return (
    <>
      <PageHeader
        title="Incidents"
        description="Review reports, track provenance and update operational status."
        actions={canEdit && <button className="button button-primary" onClick={openCreate}><Plus size={15} /> New incident</button>}
      />
      <SuccessMessage>{feedback}</SuccessMessage>
      <ErrorMessage>{query.error}</ErrorMessage>
      <section className="panel">
        <div className="filter-bar">
          <div className="filter-search"><Search size={15} /><input className="field-control" placeholder="Search incidents" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
          <select className="field-control" aria-label="Filter by disaster type" value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option value="">All disaster types</option>{types.map((type) => <option key={type}>{type}</option>)}</select>
          <select className="field-control" aria-label="Filter by severity" value={severityFilter} onChange={(event) => setSeverityFilter(event.target.value)}><option value="">All severities</option>{[1, 2, 3, 4, 5].map((value) => <option key={value} value={value}>{value}</option>)}</select>
          <select className="field-control" aria-label="Filter by status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="">All statuses</option>{["pending", "in_progress", "resolved", "cancelled"].map((status) => <option key={status} value={status}>{status.replace("_", " ")}</option>)}</select>
        </div>
        {query.loading && !query.data ? <LoadingState /> : (
          <DataTable
            columns={columns}
            rows={filtered}
            empty="No incidents match the selected filters."
            tableClassName="incidents-priority-table"
            getRowClassName={(row) => getIncidentPriority(row).className}
          />
        )}
        <ErrorMessage>{formError}</ErrorMessage>
      </section>

      {selected && !formMode && <Modal title={selected.title} wide onClose={() => setSelected(null)}>
        <IncidentDetails incident={selected} />
        {canEdit && <div className="form-actions"><button className="button" onClick={() => openUpdate(selected)}>Update incident</button></div>}
        {canDeleteRecords(user?.role) && <div className="form-actions"><button className="button button-danger" onClick={() => deleteIncident(selected)}>Delete incident</button></div>}
      </Modal>}

      {formMode && <Modal title={formMode === "create" ? "Create incident" : `Update incident #${selected?.id}`} onClose={() => setFormMode("")}>
        <form className="form-stack" onSubmit={submitIncident}>
          <ErrorMessage>{formError}</ErrorMessage>
          {formMode === "create" ? (
            <>
              <div className="form-grid">
                <label>Title<input maxLength="200" required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></label>
                <label>Disaster type<input maxLength="100" required value={form.disaster_type} onChange={(event) => setForm({ ...form, disaster_type: event.target.value })} /></label>
                <label className="form-span">Description<textarea required value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
                <label>Severity (1–5)<input type="number" min="1" max="5" required value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })} /></label>
                <label>Urgency (1–5)<input type="number" min="1" max="5" required value={form.urgency} onChange={(event) => setForm({ ...form, urgency: event.target.value })} /></label>
                <label>Vulnerability (1–5)<input type="number" min="1" max="5" required value={form.vulnerability} onChange={(event) => setForm({ ...form, vulnerability: event.target.value })} /></label>
                <label>People affected<input type="number" min="1" required value={form.people_affected} onChange={(event) => setForm({ ...form, people_affected: event.target.value })} /></label>
                <label>Latitude<input type="number" min="-90" max="90" step="any" required value={form.latitude} onChange={(event) => setForm({ ...form, latitude: event.target.value })} /></label>
                <label>Longitude<input type="number" min="-180" max="180" step="any" required value={form.longitude} onChange={(event) => setForm({ ...form, longitude: event.target.value })} /></label>
              </div>
            </>
          ) : (
            <div className="form-grid">
              <label>Status<select value={form.status} onChange={(event) => setForm({ ...form, status: event.target.value })}>{["pending", "in_progress", "resolved", "cancelled"].map((status) => <option key={status} value={status}>{status.replace("_", " ")}</option>)}</select></label>
              <label>Severity (1–5)<input type="number" min="1" max="5" required value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })} /></label>
              <label>Urgency (1–5)<input type="number" min="1" max="5" required value={form.urgency} onChange={(event) => setForm({ ...form, urgency: event.target.value })} /></label>
              <div className="form-span text-muted">Only status, severity and urgency are editable through the backend.</div>
            </div>
          )}
          <div className="form-actions"><button type="button" className="button" onClick={() => setFormMode("")}>Cancel</button><button className="button button-primary" disabled={saving}>{saving ? "Saving…" : "Save"}</button></div>
        </form>
      </Modal>}
    </>
  );
}

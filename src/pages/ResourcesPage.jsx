import { useMemo, useState } from "react";
import { Plus, Search } from "lucide-react";
import DataTable from "../components/DataTable";
import Modal from "../components/Modal";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import OperationsMap from "../components/OperationsMap";
import { ClassificationBadge, StatusBadge } from "../components/Badges";
import { ErrorMessage, SuccessMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { canManageOperations } from "../utils/permissions";
import { useAuth } from "../context/AuthContext";
import { toNumber } from "../utils/format";
import { withEffectiveAvailability } from "../utils/resources";

const blankResource = { name: "", resource_type: "", latitude: "", longitude: "", capacity: 1, availability: true, capability: "" };

export default function ResourcesPage() {
  const { user } = useAuth();
  const query = useApiQuery("/api/resources");
  const availableQuery = useApiQuery("/api/resources/available");
  const resources = query.data || [];
  const [search, setSearch] = useState("");
  const [availabilityFilter, setAvailabilityFilter] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState(blankResource);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [saving, setSaving] = useState(false);
  const canEdit = canManageOperations(user?.role);

  const resourceRows = useMemo(
    () => withEffectiveAvailability(resources, availableQuery.data),
    [resources, availableQuery.data],
  );

  const filtered = useMemo(() => resourceRows.filter((resource) => {
    const text = `${resource.name} ${resource.resource_type} ${resource.capability}`.toLowerCase();
    return (!search || text.includes(search.toLowerCase()))
      && (availabilityFilter === "" || String(resource.effectiveAvailability) === availabilityFilter);
  }), [resourceRows, search, availabilityFilter]);

  function openCreate() {
    setForm({ ...blankResource });
    setError("");
    setFormOpen(true);
  }

  async function createResource(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    const payload = {
      ...form,
      latitude: toNumber(form.latitude),
      longitude: toNumber(form.longitude),
      capacity: toNumber(form.capacity),
    };
    try {
      await api.post("/api/resources", payload);
      setFormOpen(false);
      setFeedback("Resource created.");
      query.reload();
      availableQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function updateAvailability(resource) {
    try {
      await api.patch(`/api/resources/${resource.id}/availability`, { availability: !resource.availability });
      setFeedback(`Resource marked ${resource.availability ? "unavailable" : "available"}.`);
      query.reload();
      availableQuery.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    }
  }

  const columns = [
    { key: "name", label: "Resource" },
    { key: "resource_type", label: "Type" },
    { key: "capability", label: "Capability" },
    { key: "coordinates", label: "Location", render: (row) => `${row.latitude}, ${row.longitude}` },
    { key: "capacity", label: "Capacity" },
    { key: "availability", label: "Availability", render: (row) => <StatusBadge value={row.effectiveAvailability === null ? "unknown" : row.effectiveAvailability ? "available" : "unavailable"} /> },
    { key: "data_classification", label: "Classification", render: (row) => <ClassificationBadge value={row.data_classification} /> },
    ...(canEdit ? [{ key: "actions", label: "Actions", render: (row) => <button className="button button-small" onClick={() => updateAvailability(row)}>Mark {row.availability ? "unavailable" : "available"}</button> }] : []),
  ];

  return (
    <>
      <PageHeader
        title="Resources"
        description="Inventory, capabilities, location and availability of registered response resources."
        actions={canEdit && <button className="button button-primary" onClick={openCreate}><Plus size={15} /> Add resource</button>}
      />
      <SuccessMessage>{feedback}</SuccessMessage>
      <ErrorMessage>{error || query.error}</ErrorMessage>
      <ErrorMessage>{availableQuery.error}</ErrorMessage>
      <section className="panel">
        <div className="filter-bar">
          <div className="filter-search"><Search size={15} /><input className="field-control" placeholder="Search resources" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
          <select className="field-control" value={availabilityFilter} onChange={(event) => setAvailabilityFilter(event.target.value)} aria-label="Filter availability">
            <option value="">All availability</option><option value="true">Available</option><option value="false">Unavailable</option>
          </select>
        </div>
        {(query.loading && !query.data) || (availableQuery.loading && !availableQuery.data)
          ? <LoadingState />
          : <DataTable columns={columns} rows={filtered} empty="No resources match the selected filters." />}
      </section>
      <section className="panel">
        <div className="panel-heading"><div><h2>Resource locations</h2><p>Map markers use stored coordinates; map tiles are provided by OpenStreetMap.</p></div></div>
        {query.loading && !query.data ? <LoadingState /> : resources.length ? <OperationsMap resources={resourceRows} height={360} /> : <div className="panel-body"><div className="state-message">No resource locations to display.</div></div>}
      </section>
      {formOpen && <Modal title="Create resource" onClose={() => setFormOpen(false)}>
        <form className="form-stack" onSubmit={createResource}>
          <ErrorMessage>{error}</ErrorMessage>
          <div className="form-grid">
            <label>Name<input maxLength="200" required value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} /></label>
            <label>Resource type<input maxLength="100" required value={form.resource_type} onChange={(event) => setForm({ ...form, resource_type: event.target.value })} /></label>
            <label className="form-span">Capability<input maxLength="255" required value={form.capability} onChange={(event) => setForm({ ...form, capability: event.target.value })} /></label>
            <label>Latitude<input type="number" min="-90" max="90" step="any" required value={form.latitude} onChange={(event) => setForm({ ...form, latitude: event.target.value })} /></label>
            <label>Longitude<input type="number" min="-180" max="180" step="any" required value={form.longitude} onChange={(event) => setForm({ ...form, longitude: event.target.value })} /></label>
            <label>Capacity<input type="number" min="1" required value={form.capacity} onChange={(event) => setForm({ ...form, capacity: event.target.value })} /></label>
            <label>Availability<select value={String(form.availability)} onChange={(event) => setForm({ ...form, availability: event.target.value === "true" })}><option value="true">Available</option><option value="false">Unavailable</option></select></label>
          </div>
          <div className="form-actions"><button type="button" className="button" onClick={() => setFormOpen(false)}>Cancel</button><button className="button button-primary" disabled={saving}>{saving ? "Saving…" : "Create resource"}</button></div>
        </form>
      </Modal>}
    </>
  );
}

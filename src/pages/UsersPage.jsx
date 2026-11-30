import { useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import DataTable from "../components/DataTable";
import Modal from "../components/Modal";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { StatusBadge } from "../components/Badges";
import { ErrorMessage, SuccessMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { api, getErrorMessage } from "../services/api";
import { formatDate } from "../utils/format";

const roles = ["ADMIN", "DISPATCHER", "ANALYST", "VIEWER"];
const blankUser = { username: "", email: "", password: "", role: "VIEWER" };

export default function UsersPage() {
  const query = useApiQuery("/api/auth/users");
  const users = query.data || [];
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(blankUser);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busyId, setBusyId] = useState(null);
  const [creating, setCreating] = useState(false);

  function openCreate() {
    setForm({ ...blankUser });
    setError("");
    setOpen(true);
  }

  async function createUser(event) {
    event.preventDefault();
    setCreating(true);
    setError("");
    try {
      const payload = { ...form, email: form.email.trim() || null };
      await api.post("/api/auth/users", payload);
      setOpen(false);
      setFeedback("User created.");
      query.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setCreating(false);
    }
  }

  async function changeRole(user, role) {
    if (user.role === role) return;
    setBusyId(user.id);
    setError("");
    try {
      await api.patch(`/api/auth/users/${user.id}/role`, { role });
      setFeedback(`Role updated for ${user.username}.`);
      query.reload();
    } catch (requestError) {
      setError(getErrorMessage(requestError));
    } finally {
      setBusyId(null);
    }
  }

  const columns = [
    { key: "username", label: "Username" },
    { key: "role", label: "Role", render: (user) => <StatusBadge value={user.role} /> },
    { key: "is_active", label: "Account", render: (user) => <StatusBadge value={user.is_active ? "active" : "inactive"} /> },
    { key: "created_at", label: "Created", render: (user) => formatDate(user.created_at) },
    { key: "updated_at", label: "Updated", render: (user) => formatDate(user.updated_at) },
    { key: "change_role", label: "Change role", render: (user) => <select className="field-control" aria-label={`Change role for ${user.username}`} value={user.role} disabled={busyId === user.id} onChange={(event) => changeRole(user, event.target.value)}>{roles.map((role) => <option key={role} value={role}>{role}</option>)}</select> },
  ];

  return (
    <>
      <PageHeader title="User management" description="Create accounts and assign backend roles. Public registration is not available." actions={<><button className="button" onClick={query.reload}><RefreshCw size={14} /> Refresh</button><button className="button button-primary" onClick={openCreate}><Plus size={15} /> Create user</button></>} />
      <SuccessMessage>{feedback}</SuccessMessage>
      <ErrorMessage>{error || query.error}</ErrorMessage>
      <section className="panel">
        {query.loading && !query.data ? <LoadingState /> : <DataTable columns={columns} rows={users} empty="No users are registered." />}
      </section>
      <p className="text-muted">The backend allows role changes but does not expose account activation/deactivation in its current API.</p>
      {open && <Modal title="Create user" onClose={() => setOpen(false)}>
        <form className="form-stack" onSubmit={createUser}>
          <ErrorMessage>{error}</ErrorMessage>
          <label>Username<input minLength="3" maxLength="64" pattern="[A-Za-z0-9_.-]+" required autoComplete="off" value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} /></label>
          <label>Email (optional)<input type="email" maxLength="254" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} /></label>
          <label>Password<input type="password" minLength="12" maxLength="1024" required autoComplete="new-password" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} /><span className="text-muted">At least 12 characters.</span></label>
          <label>Role<select value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value })}>{roles.map((role) => <option key={role}>{role}</option>)}</select></label>
          <div className="form-actions"><button type="button" className="button" onClick={() => setOpen(false)}>Cancel</button><button className="button button-primary" disabled={creating}>{creating ? "Creating…" : "Create user"}</button></div>
        </form>
      </Modal>}
    </>
  );
}

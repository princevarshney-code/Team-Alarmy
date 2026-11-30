import { useState } from "react";
import { RefreshCw } from "lucide-react";
import DataTable from "../components/DataTable";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ErrorMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { formatDate } from "../utils/format";

export default function AuditLogsPage() {
  const [offset, setOffset] = useState(0);
  const limit = 50;
  const query = useApiQuery("/api/audit-logs", { offset, limit });
  const rows = query.data?.items || [];
  const total = query.data?.total ?? 0;
  const columns = [
    { key: "id", label: "ID" },
    { key: "username", label: "User", render: (row) => row.username || `User ${row.user_id ?? "removed"}` },
    { key: "action", label: "Action" },
    { key: "record", label: "Related record", render: (row) => `${row.entity_type}${row.entity_id ? ` #${row.entity_id}` : ""}` },
    { key: "created_at", label: "Timestamp", render: (row) => formatDate(row.created_at) },
  ];

  return (
    <>
      <PageHeader
        title="Audit logs"
        description="Persisted audit records for supported operations."
        actions={<button className="button" onClick={query.reload}><RefreshCw size={14} /> Refresh</button>}
      />
      <ErrorMessage>{query.error}</ErrorMessage>
      <section className="panel">
        <div className="panel-heading">
          <div><h2>Recent activity</h2><p>Showing {rows.length} of {total} audit record(s).</p></div>
        </div>
        {query.loading && !query.data
          ? <LoadingState />
          : <DataTable columns={columns} rows={rows} empty="No audit records are available." />}
        {query.data && <div className="panel-body form-actions">
          <span className="text-muted">
            {total === 0 ? "No records" : `${offset + 1}–${Math.min(offset + rows.length, total)} of ${total}`}
          </span>
          <div className="form-actions">
            <button className="button button-small" disabled={offset === 0 || query.loading} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous</button>
            <button className="button button-small" disabled={offset + limit >= total || query.loading} onClick={() => setOffset(offset + limit)}>Next</button>
          </div>
        </div>}
      </section>
    </>
  );
}

import { EmptyState } from "./Feedback";

export default function DataTable({
  columns,
  rows,
  rowKey = "id",
  empty = "No records found.",
  tableClassName = "",
  getRowClassName,
}) {
  if (!rows?.length) return <EmptyState>{empty}</EmptyState>;
  return (
    <div className="table-scroll">
      <table className={`data-table ${tableClassName}`.trim()}>
        <thead><tr>{columns.map((column) => <th key={column.key}>{column.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={row[rowKey] ?? index}
              className={getRowClassName?.(row) ?? ""}
            >
              {columns.map((column) => (
                <td key={column.key}>{column.render ? column.render(row) : (row[column.key] ?? "—")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

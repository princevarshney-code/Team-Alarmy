export function StatusBadge({ value }) {
  const normalized = String(value || "unknown").toLowerCase().replaceAll("_", " ");
  const severity = Number(value);
  const isSeverity = Number.isInteger(severity) && severity >= 1 && severity <= 5;
  const isCritical = normalized === "critical" || (isSeverity && severity === 5);
  const isHigh = normalized === "high" || (isSeverity && severity === 4);
  const tone = isCritical
    ? "badge-danger"
    : isHigh
      ? "badge-warning"
      : ["approved", "completed", "active", "available", "success", "clear"].includes(normalized)
    ? "badge-success"
    : ["rejected", "cancelled", "blocked", "error", "critical"].includes(normalized)
      ? "badge-danger"
      : ["pending", "proposed", "in progress", "unknown"].includes(normalized)
        ? "badge-warning"
        : "badge-neutral";
  const severityLabel = isSeverity
    ? `Severity ${severity}${isCritical ? ", critical" : isHigh ? ", high" : ""}`
    : undefined;
  return (
    <span
      className={`status-badge ${tone}${isCritical ? " status-critical" : ""}${isHigh ? " status-high" : ""}`}
      aria-label={severityLabel}
    >
      {normalized}
    </span>
  );
}

export function ClassificationBadge({ value }) {
  return <span className="classification-badge">{value || "UNKNOWN"}</span>;
}

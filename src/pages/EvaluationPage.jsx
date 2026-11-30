import { RefreshCw } from "lucide-react";
import DataTable from "../components/DataTable";
import PageHeader from "../components/PageHeader";
import LoadingState from "../components/LoadingState";
import { ErrorMessage } from "../components/Feedback";
import useApiQuery from "../hooks/useApiQuery";
import { formatMetric } from "../utils/format";

const metricLabels = {
  incident_coverage_percent: "Incident coverage",
  allocation_conflicts: "Allocation conflicts",
  estimated_travel_cost_km: "Estimated travel cost",
  recommendation_latency_ms: "Recommendation latency",
  resource_utilization_percent: "Resource utilization",
  replanning_attempts: "Replanning attempts",
  replanning_successes: "Replanning successes",
  replanning_success_percent: "Replanning success",
  explainability_percent: "Explainability",
};

function metricValue(key, value) {
  if (key.endsWith("_percent")) return formatMetric(value, "%");
  if (key.endsWith("_km")) return `${formatMetric(value)} km`;
  if (key.endsWith("_ms")) return `${formatMetric(value)} ms`;
  return formatMetric(value);
}

function StrategyTable({ strategies }) {
  return <DataTable
    columns={[
      { key: "strategy", label: "Strategy" },
      ...Object.entries(metricLabels).map(([key, label]) => ({
        key,
        label,
        render: (row) => metricValue(key, row.metrics?.[key]),
      })),
    ]}
    rows={strategies || []}
    empty="No strategy metrics were returned."
  />;
}

export default function EvaluationPage() {
  const query = useApiQuery("/api/evaluation/scenarios");
  const result = query.data;
  return (
    <>
      <PageHeader title="Evaluation" description="Metrics returned by the backend's deterministic simulated scenarios." actions={<button className="button" onClick={query.reload}><RefreshCw size={14} /> Refresh</button>} />
      <ErrorMessage>{query.error}</ErrorMessage>
      {query.loading && !result ? <LoadingState /> : result && (
        <>
          <div className="advisory-note" style={{ marginBottom: 16 }}>{result.interpretation} Distance method: {result.distance_method}. Results are scenario measurements, not live operational outcomes.</div>
          <section className="panel">
            <div className="panel-heading"><div><h2>Summary</h2><p>Overall backend results grouped by strategy.</p></div></div>
            <StrategyTable strategies={result.summary} />
          </section>
          {(result.scenarios || []).map((scenario) => (
            <section className="panel" key={scenario.scenario}>
              <div className="panel-heading">
                <div><h2>{scenario.scenario}</h2><p>{scenario.incident_count} incidents · {scenario.available_resource_count} available resources</p></div>
                <span className="classification-badge">{scenario.data_label}</span>
              </div>
              <StrategyTable strategies={scenario.strategies} />
            </section>
          ))}
        </>
      )}
      {!query.loading && !query.error && !result && <div className="panel"><div className="state-message">No evaluation results were returned.</div></div>}
    </>
  );
}

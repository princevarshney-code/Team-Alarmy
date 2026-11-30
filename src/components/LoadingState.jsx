export default function LoadingState({ label = "Loading data…" }) {
  return <div className="state-message" role="status">{label}</div>;
}

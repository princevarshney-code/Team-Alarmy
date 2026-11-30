export function ErrorMessage({ children }) {
  if (!children) return null;
  return <div className="feedback feedback-error" role="alert">{children}</div>;
}

export function SuccessMessage({ children }) {
  if (!children) return null;
  return <div className="feedback feedback-success" role="status">{children}</div>;
}

export function EmptyState({ children }) {
  return <div className="state-message">{children}</div>;
}

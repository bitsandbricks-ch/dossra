/** A section that is not built yet. Replaced by the section's own pages. */
export function Placeholder({ title }: { title: string }) {
  return (
    <div className="notice">
      <span className="label">{title}</span>
      <div>Dieser Bereich ist noch im Aufbau.</div>
    </div>
  );
}

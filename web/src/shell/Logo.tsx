/** The D-Mappe mark: a folder whose back forms a D. Planblau outline, Waldgrün plan lines. */
export function LogoMark({ size = 30 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <path d="M8 10.5h5l2 2h3a7 7 0 0 1 0 14H8z" fill="none" stroke="#1f3a5f" strokeWidth="2.4" strokeLinejoin="round" />
      <path d="M11.5 17.5h6M11.5 21h4" stroke="#2d5a3d" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/** "Doss" in ink, "ra" in Waldgrün. */
export function Wordmark() {
  return (
    <>
      Doss<span>ra</span>
    </>
  );
}

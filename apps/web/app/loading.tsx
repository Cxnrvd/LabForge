/**
 * Default route loading fallback. Next.js renders this instantly while the route's chunk
 * downloads and its first useQuery kicks off, so navigation never shows a blank screen.
 * Individual routes can override with their own loading.tsx when they want a richer skeleton.
 */
export default function Loading(): React.ReactElement {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-live="polite"
      className="flex min-h-[60vh] flex-col items-center justify-center gap-3 text-ink-dim"
    >
      <div
        aria-hidden="true"
        className="h-5 w-5 animate-spin rounded-full border-2 border-line border-t-brand"
      />
      <span className="text-sm">Loading…</span>
    </div>
  );
}

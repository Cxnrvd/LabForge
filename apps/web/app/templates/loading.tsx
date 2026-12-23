/** Templates grid skeleton: a search row and nine card placeholders. */
export default function Loading(): React.ReactElement {
  return (
    <div className="flex flex-col gap-4 p-4" role="status" aria-busy="true" aria-live="polite">
      <div className="flex items-center gap-3">
        <div className="h-9 w-64 animate-pulse rounded-md bg-mute-t" />
        <div className="ml-auto h-8 w-24 animate-pulse rounded-md bg-mute-t" />
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 9 }).map((_, i) => (
          <div key={i} className="flex flex-col gap-2 rounded-xl border border-border bg-card p-4">
            <div className="h-5 w-2/3 animate-pulse rounded bg-mute-t" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-mute-t" />
            <div className="h-20 w-full animate-pulse rounded bg-mute-t/70" />
            <div className="h-8 w-28 animate-pulse rounded-md bg-mute-t" />
          </div>
        ))}
      </div>
      <span className="sr-only">Loading templates…</span>
    </div>
  );
}

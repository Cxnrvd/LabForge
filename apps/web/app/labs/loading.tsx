/** Labs list skeleton: a header row and six card rows of the right shape. */
export default function Loading(): React.ReactElement {
  return (
    <div className="flex flex-col gap-4 p-4" role="status" aria-busy="true" aria-live="polite">
      <div className="flex items-center gap-3">
        <div className="h-7 w-32 animate-pulse rounded-md bg-mute-t" />
        <div className="ml-auto h-8 w-28 animate-pulse rounded-md bg-mute-t" />
      </div>
      <ul className="flex flex-col gap-2">
        {Array.from({ length: 6 }).map((_, i) => (
          <li key={i} className="flex items-center gap-3 rounded-xl border border-border bg-card p-3">
            <div className="h-10 w-10 animate-pulse rounded-md bg-mute-t" />
            <div className="flex flex-1 flex-col gap-1.5">
              <div className="h-4 w-1/3 animate-pulse rounded bg-mute-t" />
              <div className="h-3 w-1/2 animate-pulse rounded bg-mute-t" />
            </div>
            <div className="h-6 w-16 animate-pulse rounded-full bg-mute-t" />
          </li>
        ))}
      </ul>
      <span className="sr-only">Loading labs…</span>
    </div>
  );
}

/** Lab detail skeleton: header, status chips row and a two-column body. */
export default function Loading(): React.ReactElement {
  return (
    <div className="flex flex-col gap-4 p-4" role="status" aria-busy="true" aria-live="polite">
      <div className="flex items-center gap-3">
        <div className="h-7 w-48 animate-pulse rounded-md bg-mute-t" />
        <div className="ml-auto h-8 w-24 animate-pulse rounded-md bg-mute-t" />
      </div>
      <div className="flex flex-wrap gap-2">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-6 w-20 animate-pulse rounded-full bg-mute-t" />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="col-span-2 flex min-h-[50vh] flex-col gap-2 rounded-xl border border-border bg-card p-4">
          <div className="h-5 w-32 animate-pulse rounded bg-mute-t" />
          <div className="h-full flex-1 animate-pulse rounded bg-mute-t/50" />
        </div>
        <div className="flex flex-col gap-2 rounded-xl border border-border bg-card p-4">
          <div className="h-5 w-24 animate-pulse rounded bg-mute-t" />
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-10 w-full animate-pulse rounded-md bg-mute-t/60" />
          ))}
        </div>
      </div>
      <span className="sr-only">Loading the lab…</span>
    </div>
  );
}

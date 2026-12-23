/** Build/canvas skeleton: a toolbar and a big canvas placeholder; the real canvas is heavy. */
export default function Loading(): React.ReactElement {
  return (
    <div className="flex h-full flex-col gap-3 p-4" role="status" aria-busy="true" aria-live="polite">
      <div className="flex items-center gap-2">
        <div className="h-8 w-32 animate-pulse rounded-md bg-mute-t" />
        <div className="h-8 w-24 animate-pulse rounded-md bg-mute-t" />
        <div className="ml-auto h-8 w-28 animate-pulse rounded-md bg-mute-t" />
      </div>
      <div className="relative min-h-[60vh] flex-1 animate-pulse rounded-xl border border-border bg-mute-t/40">
        <div className="absolute inset-0 flex items-center justify-center text-sm text-ink-dim">
          Opening the canvas…
        </div>
      </div>
      <span className="sr-only">Loading the builder…</span>
    </div>
  );
}

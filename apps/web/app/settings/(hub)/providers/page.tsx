"use client";

/** Settings, Providers: which tools run labs on this computer. Remote providers are not built. */

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Sheet, SheetBody, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { notify } from "@/components/ui/toaster";
import { hub, type ProviderRow } from "@/lib/api/hub";

const STATUS: Record<ProviderRow["status"], { label: string; tone: "ok" | "mute" }> = {
  installed: { label: "Installed", tone: "ok" },
  not_found: { label: "Not found", tone: "mute" },
  not_built: { label: "Not built", tone: "mute" },
};

export default function ProvidersPage(): React.ReactElement {
  const q = useQuery({ queryKey: ["providers"], queryFn: hub.providers });
  const [configure, setConfigure] = React.useState<ProviderRow | null>(null);
  const [results, setResults] = React.useState<Record<string, string>>({});
  const test = useMutation({
    mutationFn: (id: string) => hub.testProvider(id),
    onSuccess: (r) => {
      setResults((m) => ({ ...m, [r.id]: r.message }));
      (r.ok ? notify.success : notify.warning)(r.message);
    },
    onError: (e: { detail?: string }) => notify.error("Could not test", { description: e.detail }),
  });

  return (
    <>
      <PageHead title="Providers" description="Where labs run. The launch page lists only the ones that work." />
      {q.isLoading && <Skeleton className="h-32 w-full" />}
      {q.isError && <Callout tone="bad" title="Could not load providers">Check that the API is running, then reload.</Callout>}
      <ul className="grid list-none grid-cols-1 gap-3 p-0 sm:grid-cols-2 xl:grid-cols-3">
        {q.data?.providers.map((p) => {
          const s = STATUS[p.status];
          const remote = p.kind === "remote";
          return (
            <li key={p.id}>
              <article className="rounded-lg border border-line bg-elev p-3.5" aria-labelledby={`prov-${p.id}`}>
                <div className="flex items-center gap-2">
                  <div className="min-w-0 flex-1">
                    <b id={`prov-${p.id}`} className="text-[13px] font-semibold">{p.name}</b>
                    <div className="min-h-4 text-[11px] text-ink-mute">{p.version || (p.status === "not_found" ? "No plugin" : "")}</div>
                  </div>
                  <Chip tone={s.tone}>{s.label}</Chip>
                </div>
                <div className="mt-2.5 flex items-center gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={remote || test.isPending}
                    aria-describedby={results[p.id] ? `res-${p.id}` : undefined}
                    onClick={() => test.mutate(p.id)}
                  >
                    Test connection
                  </Button>
                  {remote && (
                    <Button size="sm" variant="ghost" onClick={() => setConfigure(p)}>
                      Configure
                    </Button>
                  )}
                </div>
                {results[p.id] && (
                  <p id={`res-${p.id}`} className="mt-2 text-[11px] text-ink-mute">
                    {results[p.id]}
                  </p>
                )}
              </article>
            </li>
          );
        })}
      </ul>
      <Sheet open={configure !== null} onOpenChange={(o) => !o && setConfigure(null)}>
        <SheetContent side="right">
          <SheetHeader>
            <SheetTitle>Configure {configure?.name}</SheetTitle>
            <SheetDescription>Not built</SheetDescription>
          </SheetHeader>
          <SheetBody className="py-4">
            <Callout tone="info" title="Remote providers are not built">
              Launching on {configure?.name} would mean LabForge reaching another computer or a cloud account, and LabForge sends nothing off this computer.
              There is nothing to save here yet.
            </Callout>
          </SheetBody>
          <SheetFooter>
            <Button variant="ghost" onClick={() => setConfigure(null)}>
              Close
            </Button>
          </SheetFooter>
        </SheetContent>
      </Sheet>
    </>
  );
}

"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { StatusBadge } from "@/components/ui/status-badge";
import { fetchCommunityTemplate, signatureLabel, useCommunityTemplates } from "@/lib/api/community";
import { useTopologyStore } from "@/lib/store/topology-store";
import type { LabConfig } from "@labforge/schema";

/** Templates found in the local Git source folders, with where each came from and whether it is signed. */
export function CommunityTemplates({ query }: { query: string }): React.ReactElement {
  const q = useCommunityTemplates();
  const router = useRouter();
  const [busy, setBusy] = React.useState<string | null>(null);

  const items = React.useMemo(() => {
    const s = query.trim().toLowerCase();
    return (q.data ?? []).filter(
      (t) => !s || `${t.name} ${t.description} ${t.id} ${t.category} ${t.source_name}`.toLowerCase().includes(s),
    );
  }, [q.data, query]);

  const open = async (t: (typeof items)[number]): Promise<void> => {
    setBusy(t.ref);
    try {
      const cfg = (await fetchCommunityTemplate(t)) as LabConfig;
      useTopologyStore.getState().loadTopology(cfg);
      router.push("/build");
    } catch (e) {
      toast.error("Could not open the template", { description: e instanceof Error ? e.message : String(e) });
    } finally {
      setBusy(null);
    }
  };

  if (q.isLoading) return <p className="text-sm text-muted-foreground">Reading your sources...</p>;
  if (q.isError)
    return (
      <EmptyState
        title="Could not read your sources"
        description="The API did not answer. Check that it is running, then reload."
      />
    );
  if ((q.data ?? []).length === 0)
    return (
      <EmptyState
        title="No community templates yet"
        description="Add a local folder of templates as a Git source in Settings. Templates in enabled sources show up here."
        action={{ label: "Open Settings", onClick: () => router.push("/settings") }}
      />
    );
  if (items.length === 0) return <EmptyState title="No templates match" description="Try another word." />;

  return (
    <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {items.map((t) => {
        const sig = signatureLabel(t.signature);
        return (
          <li key={t.ref} className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4">
            <div>
              <h2 className="text-sm font-semibold">{t.name}</h2>
              {t.description && <p className="mt-1 line-clamp-3 text-xs text-muted-foreground">{t.description}</p>}
            </div>
            <div className="mt-auto flex flex-wrap items-center gap-1.5">
              <StatusBadge
                state={sig.tone === "ok" ? "ok" : sig.tone === "warn" ? "warn" : "unknown"}
                label={sig.text}
                size="sm"
              />
              <Chip>{t.source_name}</Chip>
              {t.machines != null && (
                <Chip>
                  {t.machines} {t.machines === 1 ? "machine" : "machines"}
                </Chip>
              )}
              {t.difficulty && <Chip>{t.difficulty}</Chip>}
              {t.category && <Chip>{t.category}</Chip>}
            </div>
            <div className="flex gap-2">
              <Button size="sm" disabled={busy === t.ref} onClick={() => void open(t)}>
                {busy === t.ref ? "Opening" : "Open in canvas"}
              </Button>
              <Button asChild variant="outline" size="sm">
                <Link href="/settings">Source</Link>
              </Button>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

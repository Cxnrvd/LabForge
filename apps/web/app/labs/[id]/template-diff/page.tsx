"use client";

/**
 * /labs/[id]/template-diff: what a newer template version changes in this lab.
 *   GET /api/v1/lab-insights/{id}/template-diff, GET /api/v1/templates/{id}, POST /api/v1/labs/build
 */

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpCircle, Monitor, Server } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { DataTable, Td, Th } from "@/components/ui/table";
import { api, type ApiError, type TemplateDiffMachine } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const TYPE_CHIP = {
  added: { tone: "ok", label: "Added" },
  changed: { tone: "warn", label: "Changed" },
  removed: { tone: "err", label: "Removed" },
} as const;

function MachineTile({ m, side }: { m: TemplateDiffMachine; side: "old" | "new" }): React.ReactElement {
  const Icon = m.os.startsWith("windows") ? Monitor : Server;
  const added = side === "new" && m.state === "added";
  const changed = side === "new" && m.state === "changed";
  const removed = side === "old" && m.state === "removed";
  return (
    <li
      className={cn(
        "relative flex w-24 flex-col items-center gap-1 rounded-lg border bg-bg-1 px-2 pb-2 pt-3 text-center",
        added ? "border-dashed border-ok" : "border-line-2",
        removed && "opacity-55",
      )}
    >
      <Icon className="size-5 text-ink-dim" aria-hidden="true" />
      <b className="max-w-full truncate text-xs">{m.hostname}</b>
      <span className="font-mono text-[11px] text-ink-mute">{m.ip}</span>
      {changed && (
        <span
          className="absolute -right-1 -top-1 size-2.5 rounded-full border-2 border-bg-1 bg-warn"
          aria-hidden="true"
        />
      )}
      {(added || changed || removed) && (
        <span className="sr-only">{added ? "Added" : changed ? "Changed" : "Removed"}</span>
      )}
    </li>
  );
}

export default function TemplateDiffPage(): React.ReactElement {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  const id = Number(params?.id);
  const q = useQuery({
    queryKey: ["template-diff", id],
    queryFn: () => api.templateDiff(id),
    enabled: Number.isFinite(id),
    retry: 0,
  });
  const [confirm, setConfirm] = React.useState(false);

  const upgrade = useMutation<unknown, ApiError>({
    mutationFn: async () => {
      const [fresh, frozen] = await Promise.all([api.getTemplate(q.data?.template.id ?? ""), api.getLabTopology(id)]);
      return api.buildLab({ ...fresh, name: frozen.name }, { replace: true });
    },
    onSuccess: () => {
      toast.success("Upgrading the lab", { description: "Follow it on the Monitor page." });
      setConfirm(false);
      void qc.invalidateQueries({ queryKey: ["labs"] });
      void qc.invalidateQueries({ queryKey: ["lab-insights"] });
      router.push(`/monitor/${id}`);
    },
    onError: (e) => toast.error("Could not upgrade the lab", { description: e.detail }),
  });

  if (q.isLoading) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6 text-sm text-ink-mute">Loading what changed</div>
      </>
    );
  }
  if (q.isError || !q.data) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6">
          <EmptyState
            title="No template to compare"
            description="This lab was not built from a bundled template, or it has no saved topology."
            action={{ label: "Back to lab", href: `/labs/${id}` }}
          />
        </div>
      </>
    );
  }
  const d = q.data;
  const t = d.template;

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto flex max-w-[1180px] flex-col gap-4">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 grow">
              <h1 className="text-lg font-semibold">What changed in v{t.latest_version}</h1>
              <p className="text-xs text-ink-mute">
                {t.name}, from v{t.version} to v{t.latest_version}. {d.lab_name} is on v{t.version}.
              </p>
            </div>
            <Button asChild variant="ghost">
              <Link href={`/labs/${id}`}>Back to lab</Link>
            </Button>
            <Button onClick={() => setConfirm(true)} disabled={!t.update_available}>
              <ArrowUpCircle aria-hidden="true" />
              Upgrade lab
            </Button>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <section className="rounded-lg border border-line bg-elev p-4" aria-labelledby="old-h">
              <h2 id="old-h" className="text-sm font-semibold">
                v{t.version} (your lab)
              </h2>
              <ul className="mt-3 flex flex-wrap gap-3.5">
                {d.old_machines.map((m) => (
                  <MachineTile key={m.hostname} m={m} side="old" />
                ))}
              </ul>
            </section>
            <section className="rounded-lg border border-line bg-elev p-4" aria-labelledby="new-h">
              <h2 id="new-h" className="text-sm font-semibold">
                v{t.latest_version}
              </h2>
              <ul className="mt-3 flex flex-wrap gap-3.5">
                {d.new_machines.map((m) => (
                  <MachineTile key={m.hostname} m={m} side="new" />
                ))}
              </ul>
            </section>
          </div>
          <p className="text-xs text-ink-mute">
            Dashed green: added. Amber dot: changed. Removed machines appear faded in v{t.version}.
          </p>

          {d.changes.length === 0 ? (
            <p className="text-sm text-ink-mute">
              Nothing differs between v{t.version} and v{t.latest_version} for this lab&apos;s machines.
            </p>
          ) : (
            <DataTable aria-label="Changes">
              <thead>
                <tr>
                  <Th>Change</Th>
                  <Th>Type</Th>
                </tr>
              </thead>
              <tbody>
                {d.changes.map((c, i) => (
                  <tr key={`${c.text}-${i}`}>
                    <Td>{c.text}</Td>
                    <Td>
                      <Chip tone={TYPE_CHIP[c.type].tone}>{TYPE_CHIP[c.type].label}</Chip>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          )}
        </div>
      </div>

      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Upgrade {d.lab_name} to v{t.latest_version}</DialogTitle>
            <DialogDescription>
              The lab is rebuilt from the new template. Its current machines and their data are destroyed first, and
              settings you changed in this lab are replaced by the template&apos;s. Export a bundle first if you want
              to keep them.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirm(false)}>
              Cancel
            </Button>
            <Button loading={upgrade.isPending} onClick={() => upgrade.mutate()}>
              Upgrade lab
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}

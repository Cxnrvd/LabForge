"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Segmented } from "@/components/ui/segmented";
import { SwitchRow } from "@/components/ui/switch";
import { api, type ApiError } from "@/lib/api/client";
import { downloadBlob } from "@/lib/utils/download";
import { formatBytes } from "@/lib/utils/bytes";

interface Props {
  lab: { id: number; name: string } | null;
  onOpenChange: (open: boolean) => void;
}

/** Everything collected from a lab, in one ZIP with a sha256 manifest. */
export function EvidencePackDialog({ lab, onOpenChange }: Props): React.ReactElement {
  const q = useQuery({
    queryKey: ["evidence-options", lab?.id],
    queryFn: () => api.evidenceOptions(lab?.id ?? 0),
    enabled: lab !== null,
  });
  const [picked, setPicked] = React.useState<Record<string, boolean>>({});
  const [hash, setHash] = React.useState(true);
  const [format, setFormat] = React.useState<"zip" | "e01">("zip");

  React.useEffect(() => {
    if (q.data) setPicked(Object.fromEntries(q.data.map((o) => [o.id, o.count > 0])));
  }, [q.data]);

  const chosen = (q.data ?? []).filter((o) => picked[o.id] && o.count > 0);
  const total = chosen.reduce((n, o) => n + o.size, 0);

  const mut = useMutation<Blob, ApiError, void>({
    mutationFn: () =>
      api.evidencePack(lab?.id ?? 0, {
        include: chosen.map((o) => o.id),
        hash_files: hash,
      }),
    onSuccess: (blob) => {
      downloadBlob(blob, `${lab?.name ?? "lab"}-evidence.zip`);
      toast.success("Evidence pack created", { description: lab?.name });
      onOpenChange(false);
    },
    onError: (e) => toast.error("Could not create the evidence pack", { description: e.detail }),
  });

  return (
    <Dialog open={lab !== null} onOpenChange={onOpenChange}>
      <DialogContent className="w-[640px]">
        <DialogHeader>
          <DialogTitle>Export evidence pack</DialogTitle>
        </DialogHeader>
        {q.isLoading ? (
          <p className="text-[13px] text-ink-mute">Loading what this lab holds</p>
        ) : q.isError ? (
          <p role="alert" className="text-[13px] text-err">
            Could not read this lab&apos;s evidence. Check that the API is running.
          </p>
        ) : (
          <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">What to include</legend>
            {(q.data ?? []).map((o) => (
              <label
                key={o.id}
                className={`flex items-center gap-2 text-[13px] ${o.count === 0 ? "text-ink-mute" : ""}`}
              >
                <input
                  type="checkbox"
                  className="size-4 accent-[var(--primary)]"
                  checked={!!picked[o.id] && o.count > 0}
                  disabled={o.count === 0}
                  onChange={(e) => setPicked((p) => ({ ...p, [o.id]: e.target.checked }))}
                />
                <span>
                  {o.label}{" "}
                  <span className="text-ink-mute">
                    {o.count === 0 ? "none collected" : o.size > 0 ? formatBytes(o.size) : ""}
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
        )}
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1.5">
            <span id="evx-format" className="text-xs font-medium">
              Format
            </span>
            <Segmented
              aria-label="Format"
              value={format}
              onChange={setFormat}
              options={[
                { value: "zip", label: "ZIP" },
                { value: "e01", label: "E01 and manifest", disabled: true },
              ]}
            />
          </div>
          <span className="flex-1" />
          <b className="font-mono text-xs">Total {formatBytes(total)}</b>
        </div>
        <SwitchRow label="Hash every file (sha256 manifest)" checked={hash} onCheckedChange={setHash} />
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={() => mut.mutate()} disabled={mut.isPending || chosen.length === 0}>
            {mut.isPending ? (
              <Loader2 className="mr-1.5 size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="mr-1.5 size-4" aria-hidden="true" />
            )}
            Create evidence pack
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

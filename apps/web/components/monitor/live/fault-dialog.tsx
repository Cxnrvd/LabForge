"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const UNDO_CHOICES = [
  { label: "30 seconds", value: 30 },
  { label: "1 minute", value: 60 },
  { label: "5 minutes", value: 300 },
  { label: "15 minutes", value: 900 },
];

/** Pick a fault, set it up and inject it on one machine. */
export function FaultDialog({
  labId,
  hostname,
  busy,
  onClose,
  onInject,
}: {
  labId: number;
  hostname: string | null;
  busy: boolean;
  onClose: () => void;
  onInject: (kind: string, value: string | null, seconds: number) => void;
}): React.ReactElement {
  const kinds = useQuery({ queryKey: ["lab-faults", labId], queryFn: () => api.labFaults(labId), enabled: !!hostname, retry: 0 });
  const [kindId, setKindId] = React.useState<string | null>(null);
  const [value, setValue] = React.useState("");
  const [seconds, setSeconds] = React.useState(60);
  const list = kinds.data?.kinds ?? [];
  const kind = list.find((k) => k.id === kindId) ?? null;
  React.useEffect(() => {
    setKindId(null);
    setSeconds(60);
  }, [hostname]);
  React.useEffect(() => setValue(kind?.default ?? ""), [kind]);
  const running = new Set((kinds.data?.active[hostname ?? ""] ?? []).map((f) => f.kind));
  const needsValue = !!kind?.param;
  const badValue = needsValue && value.trim() === "";

  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Inject a fault on {hostname}</DialogTitle>
          <DialogDescription>It undoes itself after the time you pick. You can also undo it from the machine card.</DialogDescription>
        </DialogHeader>
        {kinds.isLoading ? (
          <p className="text-sm text-ink-dim">Loading…</p>
        ) : kinds.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not load the fault types.</p>
        ) : (
          <div className="grid gap-3">
            <div role="radiogroup" aria-label="Fault type" className="grid gap-1.5 sm:grid-cols-2">
              {list.map((k) => (
                <button
                  key={k.id}
                  type="button"
                  role="radio"
                  aria-checked={kindId === k.id}
                  disabled={running.has(k.id)}
                  onClick={() => setKindId(k.id)}
                  className={cn(
                    "rounded-md border px-3 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-info disabled:opacity-50",
                    kindId === k.id ? "border-info bg-info-t" : "border-line bg-bg-1 hover:bg-bg-2",
                  )}
                >
                  <span className="block text-sm font-medium text-ink">{k.label}</span>
                  <span className="block text-xs text-ink-dim">{running.has(k.id) ? "Already running" : k.summary}</span>
                </button>
              ))}
            </div>
            {kind?.param && (
              <div className="grid gap-1.5">
                <Label htmlFor="fault-value">{kind.param_label}</Label>
                <Input id="fault-value" value={value} onChange={(e) => setValue(e.target.value)} aria-invalid={badValue} />
              </div>
            )}
            <div className="grid gap-1.5">
              <Label htmlFor="fault-undo">Undo after</Label>
              <select
                id="fault-undo"
                value={seconds}
                onChange={(e) => setSeconds(Number(e.target.value))}
                className="h-9 rounded-md border border-line bg-bg-1 px-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info"
              >
                {UNDO_CHOICES.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="destructive" disabled={!kind || badValue} loading={busy} loadingLabel="Injecting" onClick={() => kind && onInject(kind.id, kind.param ? value.trim() : null, seconds)}>
            Inject
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

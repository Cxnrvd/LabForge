"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { FileStack } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { useTopologyStore } from "@/lib/store/topology-store";

/**
 * "Start from a template" picker, opened from the canvas More menu. Lists every bundled
 * template in a searchable grid, loads the chosen one into the topology store directly
 * instead of routing through /build?template=, so the user keeps their place on the canvas
 * (and any unsaved changes land in undo history as before).
 */
export function StartFromTemplateDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}): React.ReactElement {
  const q = useQuery({ queryKey: ["templates"], queryFn: api.listTemplates, enabled: open, retry: 0 });
  const [filter, setFilter] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const topologyIsDirty = useTopologyStore((s) => s.toTopology().nodes.length > 0);

  const list = (q.data ?? []).filter((t) => {
    const needle = filter.trim().toLowerCase();
    if (!needle) return true;
    return (t.name + " " + (t.description ?? "") + " " + (t.category ?? "")).toLowerCase().includes(needle);
  });

  const pick = async (id: string): Promise<void> => {
    if (topologyIsDirty && !confirm("Loading a template replaces what is on the canvas. Keep going?")) return;
    setBusy(true);
    try {
      const topology = await api.getTemplate(id);
      loadTopology(topology);
      onClose();
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Start from a template</DialogTitle>
          <DialogDescription>
            Pick one of the bundled templates. It loads onto this canvas as a copy; the original
            template file stays where it was.
          </DialogDescription>
        </DialogHeader>
        <Input
          aria-label="Filter templates"
          placeholder="Filter by name, category or keyword"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="h-9"
        />
        <div className="max-h-80 overflow-auto">
          {q.isLoading && <p className="text-sm text-ink-dim">Loading...</p>}
          {q.isError && <p role="alert" className="text-sm text-err-fg">Could not list templates. Is the API running?</p>}
          {q.isSuccess && list.length === 0 && <p className="text-sm text-ink-dim">Nothing matches.</p>}
          <ul className="grid list-none gap-2 p-0 sm:grid-cols-2">
            {list.map((t) => (
              <li key={t.id}>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void pick(t.id)}
                  className="flex w-full flex-col items-start gap-1 rounded-md border border-line bg-elev p-3 text-left hover:border-accent-fg disabled:opacity-60"
                >
                  <span className="flex w-full items-center gap-2 text-sm font-medium">
                    <FileStack aria-hidden="true" className="h-4 w-4 flex-none" />
                    <span className="flex-1 truncate">{t.name}</span>
                    <span className="text-xs text-ink-mute">{t.node_count} VMs</span>
                  </span>
                  {t.description && <span className="line-clamp-2 text-xs text-ink-dim">{t.description}</span>}
                </button>
              </li>
            ))}
          </ul>
        </div>
        <DialogFooter>
          <Button variant="ghost" disabled={busy} onClick={onClose}>Cancel</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

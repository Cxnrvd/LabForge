"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { api, type ApiError } from "@/lib/api/client";

/** The processes running on one machine, with a filter. */
export function ProcessDialog({ labId, hostname, onClose }: { labId: number; hostname: string | null; onClose: () => void }): React.ReactElement {
  const [filter, setFilter] = React.useState("");
  React.useEffect(() => setFilter(""), [hostname]);
  const q = useQuery<{ processes: Awaited<ReturnType<typeof api.nodeProcesses>>["processes"] }, ApiError>({
    queryKey: ["processes", labId, hostname],
    queryFn: () => api.nodeProcesses(labId, hostname ?? ""),
    enabled: !!hostname,
    retry: 0,
    refetchOnWindowFocus: false,
  });
  const needle = filter.trim().toLowerCase();
  const rows = (q.data?.processes ?? []).filter((p) => !needle || p.command.toLowerCase().includes(needle) || p.user.toLowerCase().includes(needle) || String(p.pid) === needle);
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Processes on {hostname}</DialogTitle>
          <DialogDescription>Busiest first. This is a snapshot from when you opened it.</DialogDescription>
        </DialogHeader>
        <div className="flex gap-2">
          <Input aria-label="Filter processes" placeholder="Filter by command, user or pid" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <Button variant="secondary" loading={q.isFetching} loadingLabel="Reading" onClick={() => void q.refetch()}>
            Refresh
          </Button>
        </div>
        {q.isError ? (
          <p role="alert" className="text-sm text-err-fg">{q.error.detail}</p>
        ) : q.isLoading ? (
          <p className="text-sm text-ink-dim">Reading the process list…</p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-ink-dim">{needle ? "No process matches that filter." : "No processes came back."}</p>
        ) : (
          <div className="max-h-[50vh] overflow-auto rounded-md border border-line">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-bg-2 text-ink-mute">
                <tr>
                  <th className="px-2 py-1.5 font-medium">PID</th>
                  <th className="px-2 py-1.5 font-medium">User</th>
                  <th className="px-2 py-1.5 text-right font-medium">CPU %</th>
                  <th className="px-2 py-1.5 text-right font-medium">RAM %</th>
                  <th className="px-2 py-1.5 font-medium">Running for</th>
                  <th className="px-2 py-1.5 font-medium">Command</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((p) => (
                  <tr key={p.pid} className="border-t border-line">
                    <td className="px-2 py-1 font-mono">{p.pid}</td>
                    <td className="px-2 py-1">{p.user}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{p.cpu.toFixed(1)}</td>
                    <td className="px-2 py-1 text-right tabular-nums">{p.mem.toFixed(1)}</td>
                    <td className="px-2 py-1 tabular-nums">{p.elapsed}</td>
                    <td className="max-w-[280px] truncate px-2 py-1 font-mono" title={p.command}>{p.command}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

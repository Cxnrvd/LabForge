"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { LabConfig } from "@labforge/schema";
import { api, type ApiError } from "@/lib/api/client";
import { notify } from "@/components/ui/toaster";

type Edge = LabConfig["edges"][number];

/** Side panel for one edge: its endpoints and a packet capture on the source machine. */
export function EdgeInspector({ labId, topology, edge, onClose }: { labId: number; topology: LabConfig; edge: Edge; onClose: () => void }) {
  const qc = useQueryClient();
  const [filter, setFilter] = React.useState("");
  const [seconds, setSeconds] = React.useState(10);
  const node = (id: string) => topology.nodes.find((n) => n.id === id);
  const src = node(edge.source);
  const dst = node(edge.target);
  const evidenceQ = useQuery({ queryKey: ["lab-evidence", labId], queryFn: () => api.labEvidence(labId) });
  const captures = (evidenceQ.data?.items ?? []).filter((i) => i.kind === "capture" && i.host === src?.config.hostname);
  const start = useMutation<unknown, ApiError>({
    mutationFn: () => api.captureEdge(labId, src!.config.hostname, { filter, seconds, peer: dst?.config.hostname }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["lab-evidence", labId] }); notify.success("Capture saved"); },
    onError: (e) => notify.error("Capture failed", { description: e.detail }),
  });
  const base = `${edge.protocol ?? "tcp"}${edge.port ? ` port ${edge.port}` : ""}`;
  return (
    <aside aria-label="Edge inspector" className="absolute right-0 top-0 z-10 h-full w-[400px] max-w-full overflow-y-auto border-l bg-background p-4 text-sm">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{src?.config.hostname} → {dst?.config.hostname}</h3>
        <button type="button" className="btn sm" onClick={onClose}>Close</button>
      </div>
      <dl className="mt-3 grid grid-cols-[90px_1fr] gap-y-1 text-xs">
        <dt className="text-muted-foreground">From</dt><dd className="font-mono">{src?.config.hostname} {src?.config.ip}</dd>
        <dt className="text-muted-foreground">To</dt><dd className="font-mono">{dst?.config.hostname} {dst?.config.ip}</dd>
        <dt className="text-muted-foreground">Protocol</dt><dd className="font-mono">{base}</dd>
      </dl>
      <h4 className="mt-5 font-medium">Capture packets</h4>
      <p className="mt-1 text-xs text-muted-foreground">Records traffic on {src?.config.hostname} for a few seconds and keeps it as a pcap file in Evidence.</p>
      <label className="mt-3 block text-xs">Filter
        <input className="input mt-1 w-full font-mono" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={`tcp port 80`} maxLength={200} />
      </label>
      <button type="button" className="btn sm mt-1" onClick={() => setFilter(`host ${dst?.config.ip}${edge.port ? ` and port ${edge.port}` : ""}`)}>Use this edge</button>
      <label className="mt-3 block text-xs">Stop after
        <select className="input mt-1 w-full" value={seconds} onChange={(e) => setSeconds(Number(e.target.value))}>
          {[5, 10, 30, 60].map((s) => <option key={s} value={s}>{s} seconds</option>)}
        </select>
      </label>
      <button type="button" className="btn primary mt-3" disabled={start.isPending} onClick={() => start.mutate()}>
        {start.isPending ? `Capturing for ${seconds} seconds…` : "Start capture"}
      </button>
      <h4 className="mt-5 font-medium">Captures</h4>
      {captures.length === 0 ? <p className="mt-1 text-xs text-muted-foreground">No captures from {src?.config.hostname} yet.</p> : (
        <ul className="mt-2 space-y-2">
          {captures.map((c) => (
            <li key={c.id} className="flex items-center justify-between gap-2 text-xs">
              <span><span className="font-mono">{new Date(c.collected * 1000).toLocaleTimeString()}</span> · {(c.size / 1024).toFixed(1)} KB{(c as { note?: string }).note ? ` · ${(c as { note?: string }).note}` : ""}</span>
              <a className="btn sm" href={api.evidenceFileUrl(labId, c.id)} download>Download pcap</a>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

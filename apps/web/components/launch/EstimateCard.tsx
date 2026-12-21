"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import type { LabConfig } from "@labforge/schema";
import { Callout } from "@/components/ui/callout";
import { Switch } from "@/components/ui/switch";
import { api } from "@/lib/api/client";
import { useTopologyStore, type FlowNode } from "@/lib/store/topology-store";

const GOLDEN = "golden-image";

/** Put every listed machine on its golden image, or take them all off. */
function setGolden(options: { name: string; machines: string[] }[] | null): void {
  const st = useTopologyStore.getState();
  const byHost = new Map<string, string>();
  for (const o of options ?? []) for (const h of o.machines) if (!byHost.has(h)) byHost.set(h, o.name);
  for (const n of st.nodes) {
    if (n.type === "zone") continue;
    const node = (n as FlowNode).data.topologyNode;
    const had = node.config.roles.some((r) => r.split("@")[0] === GOLDEN);
    const want = options ? byHost.get(node.config.hostname) : undefined;
    if (!had && !want) continue;
    st.updateNodeConfig(n.id, (cur) => ({
      ...cur,
      config: { ...cur.config, roles: [...cur.config.roles.filter((r) => r.split("@")[0] !== GOLDEN), ...(want ? [`${GOLDEN}@${want}`] : [])] },
    }));
  }
}

const gb = (n: number) => `${n.toFixed(1)} GB`;

/** Size and time before launch: downloads, memory, disk, minutes, and a per-machine breakdown. */
export function EstimateCard({ topology }: { topology: LabConfig }): React.ReactElement | null {
  const q = useQuery({ queryKey: ["launch-estimate", JSON.stringify(topology.nodes.map((n) => [n.id, n.config.os, n.config.memory_mb, n.config.roles.filter((r) => r.startsWith(GOLDEN))])), topology.provider], queryFn: () => api.launchEstimate(topology), retry: 0, staleTime: 30_000 });
  const e = q.data;
  if (q.isError) return null;
  if (!e) return <p role="status" className="text-sm text-ink-mute">Working out size and time…</p>;
  const ramPct = e.host.ram_total_mb ? Math.min(100, Math.round((e.ram_mb / e.host.ram_total_mb) * 100)) : null;
  return (
    <section aria-labelledby="est-h" className="space-y-3 rounded-xl border border-line bg-elev p-4">
      <h2 id="est-h" className="text-sm font-semibold">Size and time</h2>
      <dl className="grid gap-3 text-sm [grid-template-columns:repeat(auto-fit,minmax(150px,1fr))]">
        <div><dt className="text-xs text-ink-mute">Downloads</dt><dd>about {gb(e.download_gb)}</dd></div>
        <div><dt className="text-xs text-ink-mute">Memory</dt><dd>{gb(e.ram_mb / 1024)}{e.host.ram_total_mb ? ` of ${gb(e.host.ram_total_mb / 1024)}` : ""}</dd></div>
        <div><dt className="text-xs text-ink-mute">Disk</dt><dd>about {gb(e.disk_gb)}{e.host.disk_free_gb != null ? `, ${gb(e.host.disk_free_gb)} free` : ""}</dd></div>
        <div><dt className="text-xs text-ink-mute">Time</dt><dd>about {e.minutes} min</dd></div>
      </dl>
      {(e.golden_options.length > 0 || e.golden_in_use) && (
        <div className="flex items-start gap-3 rounded-lg border border-line p-3">
          <Switch
            id="est-golden"
            checked={e.golden_in_use}
            onCheckedChange={(on) => setGolden(on ? e.golden_options : null)}
            aria-describedby="est-golden-d"
          />
          <div>
            <label htmlFor="est-golden" className="text-sm font-medium">Start Windows machines from golden images</label>
            <p id="est-golden-d" className="text-xs text-ink-mute">
              {e.golden_options.length > 0
                ? `Uses ${e.golden_options.map((o) => `${o.name} for ${o.machines.join(", ")}`).join("; ")}. Nothing is downloaded and the install is skipped.`
                : "These machines start from a saved disk, so nothing is downloaded and the install is skipped."}
            </p>
          </div>
        </div>
      )}
      {ramPct != null && <div role="img" aria-label={`Memory use ${ramPct} percent of this computer`} className="h-2 overflow-hidden rounded-full bg-bg-2"><div className={e.over_ram ? "h-full bg-warning" : "h-full bg-info"} style={{ width: `${ramPct}%` }} /></div>}
      {e.over_capacity && (
        <Callout tone="warn" title="This lab may not fit on this computer">
          {e.over_ram && "Memory use is above three quarters of what this computer has. "}{e.over_disk && "There is less free disk than the lab needs. "}{e.suggestions.join(". ")}{e.suggestions.length ? "." : ""}
        </Callout>
      )}
      <table className="w-full text-xs"><thead><tr className="text-left text-ink-mute"><th>Machine</th><th>Memory</th><th>Download</th><th>Disk</th><th>Time</th></tr></thead>
        <tbody>{e.machines.map((m) => <tr key={m.hostname} className="border-t border-line"><td className="py-1 font-mono">{m.hostname}</td><td>{gb(m.ram_mb / 1024)}</td><td>{gb(m.download_gb)}</td><td>{gb(m.disk_gb)}</td><td>{m.minutes} min</td></tr>)}</tbody></table>
      <p className="text-xs text-ink-mute">Planning figures from each machine&apos;s operating system. What is already downloaded is not checked.</p>
    </section>
  );
}

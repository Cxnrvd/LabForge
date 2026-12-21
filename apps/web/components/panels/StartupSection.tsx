"use client";

import * as React from "react";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { loopMessage, waves } from "@/lib/startup-order";
import { useTopologyStore, type FlowNode } from "@/lib/store/topology-store";

type Config = { start_after: string[]; start_wait: "up" | "healthy" | "delay"; start_delay_seconds: number; hostname: string };

/** Startup: which machines this one waits for, what it waits for, and the wave it lands in. */
export function StartupSection({ nodeId, config, onChange }: { nodeId: string; config: Config; onChange: (p: Partial<Config>) => void }): React.ReactElement {
  const nodes = useTopologyStore((s) => s.nodes);
  const all = nodes.filter((n) => n.type !== "zone").map((n) => (n as FlowNode).data.topologyNode);
  const others = all.filter((n) => n.id !== nodeId && n.type !== "internet");
  const plan = waves(all.map((n) => ({ hostname: n.config.hostname, start_after: n.id === nodeId ? config.start_after : (n.config.start_after ?? []) })));
  const wave = plan.waves.findIndex((w) => w.includes(config.hostname)) + 1;
  const toggle = (host: string, on: boolean) => onChange({ start_after: on ? [...config.start_after, host] : config.start_after.filter((h) => h !== host) });
  return (
    <fieldset className="space-y-3 border-t border-line pt-3">
      <legend className="text-sm font-medium">Startup</legend>
      <div role="group" aria-label="Start after" className="space-y-1">
        <span className="text-xs text-muted-foreground">Start after</span>
        {others.length === 0 && <p className="text-xs text-muted-foreground">No other machines.</p>}
        {others.map((o) => (
          <label key={o.id} className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={config.start_after.includes(o.config.hostname)} onChange={(e) => toggle(o.config.hostname, e.target.checked)} />
            {o.config.hostname}
          </label>
        ))}
      </div>
      {config.start_after.length > 0 && (
        <fieldset className="space-y-1">
          <legend className="text-xs text-muted-foreground">and wait until</legend>
          {([["up", "Machine is up"], ["healthy", "Service is healthy"], ["delay", "Fixed delay"]] as const).map(([k, l]) => (
            <label key={k} className="flex items-center gap-2 text-sm">
              <input type="radio" name={`wait-${nodeId}`} checked={config.start_wait === k} onChange={() => onChange({ start_wait: k })} />
              {l}
            </label>
          ))}
          {config.start_wait === "delay" && (
            <div className="flex items-center gap-2"><Label htmlFor={`delay-${nodeId}`} className="text-xs">Seconds</Label>
              <Input id={`delay-${nodeId}`} className="w-24" inputMode="numeric" value={config.start_delay_seconds} onChange={(e) => { const v = Number(e.target.value); if (Number.isInteger(v) && v >= 0 && v <= 600) onChange({ start_delay_seconds: v }); }} />
            </div>
          )}
        </fieldset>
      )}
      {plan.loop ? (
        <p role="alert" className="text-xs text-destructive">{loopMessage(plan.loop)}</p>
      ) : (
        <p className="text-xs text-muted-foreground">Wave {wave} of {plan.waves.length}</p>
      )}
    </fieldset>
  );
}

"use client";

import * as React from "react";
import { useReactFlow, useViewport } from "@xyflow/react";
import { Shield } from "lucide-react";

import { ruleSentence } from "@/lib/canvas/rules";
import { useFirewallRules } from "@/lib/api/hooks";
import { rulesKey, useCurrentTopology } from "@/lib/canvas/current-topology";
import { useUiStore } from "@/lib/store/ui-store";

/** Dims the canvas and puts each machine's inbound rules next to it. Shown by the Rules toggle. */
export function RulesOverlay(): React.ReactElement | null {
  const visible = useUiStore((s) => s.rules);
  const topology = useCurrentTopology();
  const rules = useFirewallRules(topology, rulesKey(topology), visible);
  const { getNodes } = useReactFlow();
  const vp = useViewport();
  if (!visible) return null;

  const placed = (rules.data?.machines ?? []).flatMap((m) => {
    const n = getNodes().find((x) => x.id === m.id);
    return n ? [{ m, x: (n.position.x + (n.measured?.width ?? 80)) * vp.zoom + vp.x + 8, y: n.position.y * vp.zoom + vp.y }] : [];
  });

  return (
    <>
      <div className="pointer-events-none absolute inset-0 z-[15] bg-bg/55" aria-hidden="true" />
      <div role="status" className="absolute inset-x-0 top-0 z-20 flex items-center gap-2 bg-info px-4 py-2.5 text-[13px] font-semibold text-white">
        <Shield className="size-4 shrink-0" aria-hidden="true" />
        {rules.isError
          ? "Couldn't read the firewall rules. Is the API running?"
          : "Firewall rules: what each machine accepts from the rest of the lab."}
      </div>
      {(!topology.enforce_edges || topology.provider === "docker") && (
        <div className="absolute bottom-14 left-4 z-20 max-w-sm rounded-lg border border-line bg-bg-1 p-3 text-xs shadow-lg">
          {topology.provider === "docker"
            ? "Docker labs can't enforce edges yet, so these rules are notes only."
            : 'Edges aren\'t enforced yet, so every machine accepts everything. Turn on "Enforce edges as firewall rules" in the lab settings to apply these.'}
        </div>
      )}
      <ul className="pointer-events-none absolute inset-0 z-20 m-0 list-none overflow-hidden p-0" aria-label="Rules by machine">
        {placed.map(({ m, x, y }) => (
          <li
            key={m.id}
            style={{ left: x, top: y }}
            className="pointer-events-auto absolute w-48 rounded-lg border border-line bg-bg-1 px-2.5 py-2 text-[11px] leading-snug shadow-lg"
          >
            <div className="flex items-center gap-1 font-mono font-semibold">
              {m.hostname}
              {m.nothing_allowed && <span className="rounded bg-warn px-1 text-[10px] text-black">nothing allowed</span>}
            </div>
            <div className="text-ink-mute">{ruleSentence(m)}</div>
          </li>
        ))}
      </ul>
    </>
  );
}

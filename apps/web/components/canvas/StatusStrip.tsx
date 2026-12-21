"use client";

import * as React from "react";
import { useReactFlow } from "@xyflow/react";
import { useShallow } from "zustand/react/shallow";
import { AlertTriangle, CheckCircle2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import {
  PopoverList,
  type PopoverListItem,
} from "@/components/ui/popover-list";
import { Progress } from "@/components/ui/progress";
import { useRequiredImages } from "@/lib/api/images";
import { cidrsOverlap } from "@/lib/canvas/subnets";
import { useWorkspaceDefaultsSource } from "./use-default-network";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";

const RAM_BUDGET_MB = 16 * 1024;

function fmtGb(mb: number): string {
  return `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB`;
}

/** Bottom strip: counts, default network, RAM budget, validation pill. */
export function StatusStrip(): React.ReactElement | null {
  const nodes = useTopologyStore((s) => s.nodes);
  const edgeCount = useTopologyStore((s) => s.edges.length);
  const cidr = useTopologyStore((s) => s.meta.network_cidr);
  const issues = useTopologyStore(useShallow((s) => s.validationIssues));
  const setSelectedNode = useTopologyStore((s) => s.setSelectedNode);
  const { fitView, getNode } = useReactFlow();
  const net = useWorkspaceDefaultsSource(cidr);
  const provider = useTopologyStore((s) => s.meta.provider);
  const toTopology = useTopologyStore((s) => s.toTopology);
  const imageSig = nodes
    .map((n) =>
      isZone(n)
        ? ""
        : `${n.id}|${n.data.topologyNode.config.os}|${n.data.topologyNode.config.roles.join(",")}|${n.data.topologyNode.config.compose_image ?? ""}`,
    )
    .join(";");
  // Rebuilt only when something that changes the images changes, not on every drag tick.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const topology = React.useMemo(
    () => (imageSig.replace(/;/g, "") ? toTopology() : null),
    [imageSig, toTopology],
  );
  const required = useRequiredImages(topology, provider);
  const missing = (required.data?.requirements ?? []).filter(
    (r) => r.status === "missing",
  );

  const stats = React.useMemo(() => {
    let mem = 0;
    let hosts = 0;
    let zones = 0;
    const zoneCidrs: { id: string; label: string; cidr: string }[] = [];
    for (const n of nodes) {
      if (isZone(n)) {
        zones += 1;
        const z = n.data.zone;
        if (z.cidr)
          zoneCidrs.push({ id: n.id, label: z.label || "Zone", cidr: z.cidr });
      } else {
        hosts += 1;
        mem += n.data.topologyNode.config.memory_mb;
      }
    }
    return { mem, hosts, zones, zoneCidrs };
  }, [nodes]);

  const items = React.useMemo<PopoverListItem[]>(() => {
    const out: PopoverListItem[] = [];
    issues.forEach((i, idx) =>
      out.push({
        id: `srv-${idx}`,
        label: i.message,
        tone: i.severity === "error" ? "bad" : "warn",
        action: i.node_id ? (
          <Button
            variant="outline"
            size="sm"
            className="h-6 px-2 text-xs"
            onClick={() => jump(i.node_id!)}
          >
            Fix
          </Button>
        ) : undefined,
      }),
    );
    const z = stats.zoneCidrs;
    for (let a = 0; a < z.length; a++) {
      for (let b = a + 1; b < z.length; b++) {
        if (cidrsOverlap(z[a]!.cidr, z[b]!.cidr)) {
          const target = z[b]!.id;
          out.push({
            id: `ovl-${z[a]!.id}-${target}`,
            label: `Subnets overlap: ${z[a]!.label} ${z[a]!.cidr} and ${z[b]!.label} ${z[b]!.cidr}`,
            tone: "bad",
            action: (
              <Button
                variant="outline"
                size="sm"
                className="h-6 px-2 text-xs"
                onClick={() => jump(target)}
              >
                Fix
              </Button>
            ),
          });
        }
      }
    }
    for (const r of missing) {
      out.push({
        id: `img-${r.key}`,
        label: `${r.label} is not on this computer (${r.nodes.join(", ")})`,
        tone: "warn",
        action: (
          <Button
            asChild
            variant="outline"
            size="sm"
            className="h-6 px-2 text-xs"
          >
            <a href="/images">Fix</a>
          </Button>
        ),
      });
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [issues, stats.zoneCidrs, missing]);

  function jump(id: string): void {
    const n = getNode(id);
    if (!n) return;
    if (!isZone(n as never)) setSelectedNode(id);
    void fitView({
      nodes: [{ id }],
      duration: 400,
      maxZoom: 1.2,
      padding: 0.6,
    });
  }

  if (nodes.length === 0) return null;
  const pct = Math.min(100, (stats.mem / RAM_BUDGET_MB) * 100);
  const tone =
    stats.mem >= RAM_BUDGET_MB
      ? "bad"
      : stats.mem >= RAM_BUDGET_MB * 0.75
        ? "warn"
        : "default";
  const bad = items.some((i) => i.tone === "bad");

  return (
    <div
      role="status"
      className="absolute inset-x-0 bottom-0 z-20 flex h-[38px] items-center gap-4 overflow-hidden whitespace-nowrap border-t border-line bg-bg px-4 text-[11px] text-ink-mute"
    >
      <span className="tabular-nums">
        <strong className="font-mono text-ink-dim">{stats.hosts}</strong>{" "}
        {stats.hosts === 1 ? "machine" : "machines"} · <strong className="font-mono text-ink-dim">{edgeCount}</strong>{" "}
        {edgeCount === 1 ? "link" : "links"} · <strong className="font-mono text-ink-dim">{stats.zones}</strong>{" "}
        {stats.zones === 1 ? "zone" : "zones"}
      </span>
      <span className="hidden items-center gap-1.5 text-ink-mute min-[1200px]:flex">
        <span className="font-mono text-ink-dim">{cidr}</span>
        {net.isDefault && (
          <Chip className="h-5 px-2 text-[10px]">workspace default</Chip>
        )}
      </span>
      <span className="hidden items-center gap-2 min-[1100px]:flex">
        <span className="font-mono text-ink-dim">
          {fmtGb(stats.mem)} of {fmtGb(RAM_BUDGET_MB)}
        </span>
        <Progress
          value={pct}
          tone={tone}
          className="w-20"
          aria-label="RAM budget"
        />
      </span>
      <div className="ml-auto">
        <PopoverList
          title="Validation"
          items={items}
          empty="No issues found."
          trigger={
            <button
              type="button"
              className="inline-flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 font-medium text-ink hover:bg-bg-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {items.length === 0 ? (
                <CheckCircle2
                  className="h-3.5 w-3.5 text-[var(--ok)]"
                  aria-hidden="true"
                />
              ) : (
                <AlertTriangle
                  className={
                    bad
                      ? "h-3.5 w-3.5 text-destructive"
                      : "h-3.5 w-3.5 text-[var(--warn)]"
                  }
                  aria-hidden="true"
                />
              )}
              {items.length === 0
                ? "No issues"
                : `${items.length} ${items.length === 1 ? "issue" : "issues"}`}
            </button>
          }
        />
      </div>
    </div>
  );
}

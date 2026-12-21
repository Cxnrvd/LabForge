"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";

import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { notify } from "@/components/ui/toaster";
import { rememberPin } from "@/lib/cve-pins";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";

/** Machine picker: pins the CVE to the machine you choose on the canvas. */
export function AddToCanvas({
  cve,
  label = "Add to canvas",
  variant = "ghost",
  onPinned,
}: {
  cve: string;
  label?: string;
  variant?: "ghost" | "default";
  onPinned?: () => void;
}): React.ReactElement {
  const nodes = useTopologyStore((s) => s.nodes);
  const update = useTopologyStore((s) => s.updateNodeConfig);
  const machines = nodes.filter((n) => !isZone(n)).map((n) => ({ id: n.id, ...(n as { data: { topologyNode: { config: { hostname: string; cves: string[] } } } }).data.topologyNode.config }));

  const pin = (id: string, hostname: string): void => {
    update(id, (n) => ({ ...n, config: { ...n.config, cves: Array.from(new Set([...(n.config.cves ?? []), cve])) } }));
    rememberPin(cve, hostname);
    onPinned?.();
    notify.success(`${cve} added to ${hostname}`, { description: "It is part of the lab now. Open the canvas to see it on the machine." });
  };

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant={variant} size="sm" aria-label={`${label}: ${cve}`}>
          {label} <ChevronDown aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuLabel>Pick a machine</DropdownMenuLabel>
        {machines.length === 0 ? (
          <div className="px-2 py-1.5 text-xs text-ink-mute">
            The canvas has no machines yet.{" "}
            <Link href="/build" className="text-info-fg underline">
              Open the canvas
            </Link>
          </div>
        ) : (
          machines.map((m) => (
            <DropdownMenuItem key={m.id} onSelect={() => pin(m.id, m.hostname)}>
              {m.hostname}
            </DropdownMenuItem>
          ))
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

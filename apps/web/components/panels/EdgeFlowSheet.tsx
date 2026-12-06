"use client";

import * as React from "react";
import { Activity, ArrowRight, Play } from "lucide-react";

import { Chip } from "@/components/ui/chip";
import { Tile } from "@/components/ui/tile";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import type { FlowSample } from "@/lib/monitor/events";

interface EdgeFlowSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  edgeLabel: string;
  flows: FlowSample[];
  /** Called when the user clicks "Start capture" — wire to the agent's
   *  tcpdump-capture endpoint. */
  onStartCapture?: () => void;
}

/**
 * Inline packet preview shown when the user clicks a live edge on the
 * monitor canvas. Displays the per-flow tcpdump samples that came in
 * with the latest heartbeat and offers a "Start capture" hook which the
 * agent surfaces as a real pcap.
 */
export function EdgeFlowSheet({
  open,
  onOpenChange,
  edgeLabel,
  flows,
  onStartCapture,
}: EdgeFlowSheetProps) {
  const total = flows.reduce(
    (acc, f) => {
      acc.packets += f.packets ?? 0;
      acc.bytes += f.bytes_estimate ?? 0;
      return acc;
    },
    { packets: 0, bytes: 0 },
  );

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-[420px] sm:max-w-[420px]">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2 text-base">
            <Activity className="h-4 w-4" aria-hidden="true" /> {edgeLabel}
          </SheetTitle>
          <SheetDescription>
            Traffic seen on this link in the latest heartbeat.
          </SheetDescription>
        </SheetHeader>

        <div className="mt-4 grid grid-cols-3 gap-2">
          <Tile label="Flows" value={flows.length} />
          <Tile label="Packets" value={total.packets} />
          <Tile label="Data" value={`${(total.bytes / 1024).toFixed(1)} KB`} />
        </div>

        <div className="mt-5 flex items-center justify-between">
          <h3 className="text-xs font-medium">Recent flow samples</h3>
          {onStartCapture && (
            <Button size="sm" onClick={onStartCapture}>
              <Play className="mr-1 h-3.5 w-3.5" aria-hidden="true" /> Start
              capture
            </Button>
          )}
        </div>

        <ScrollArea className="mt-3 h-[calc(100%-250px)] pr-2">
          {flows.length === 0 ? (
            <p className="py-6 text-center text-xs text-muted-foreground">
              No traffic observed on this link yet.
            </p>
          ) : (
            <ul className="space-y-1.5">
              {flows.map((f, idx) => (
                <li
                  key={idx}
                  className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-xs"
                >
                  <code className="truncate font-mono">{f.src_ip}</code>
                  <ArrowRight
                    className="h-3 w-3 shrink-0 text-muted-foreground"
                    aria-label="to"
                  />
                  <code className="truncate font-mono">{f.dst_ip}</code>
                  <span className="ml-auto flex shrink-0 items-center gap-2">
                    <Chip mono className="h-5 px-2 text-[10px] uppercase">
                      {f.protocol ?? "tcp"}
                    </Chip>
                    <span className="font-mono text-[10px] tabular-nums text-muted-foreground">
                      {f.packets ?? 0} pkts,{" "}
                      {((f.bytes_estimate ?? 0) / 1024).toFixed(1)} KB
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </ScrollArea>
      </SheetContent>
    </Sheet>
  );
}

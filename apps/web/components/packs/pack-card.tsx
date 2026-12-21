"use client";

import * as React from "react";
import { AppWindow, Box, Container, Terminal, type LucideIcon } from "lucide-react";

import { CatalogCard } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { FidelityBadge } from "@/components/ui/status-badge";
import { TacticChip } from "@/components/ui/tactic-chip";
import type { PackSummary, PackUsage } from "@/lib/api/client";
import { platformsOf, tacticsOf, toFidelity, type PlatformKey } from "@/lib/packs";
import { cn } from "@/lib/utils/cn";

const PLATFORM: Record<PlatformKey, { label: string; Icon: LucideIcon }> = {
  docker: { label: "Docker", Icon: Container },
  linux: { label: "Linux VM", Icon: Terminal },
  windows: { label: "Windows VM", Icon: AppWindow },
};

/** Whale, penguin and window: filled when the pack supports the platform, faint when not. */
export function PlatformIcons({ pack }: { pack: PackSummary }): React.ReactElement {
  const have = platformsOf(pack);
  return (
    <ul className="m-0 flex list-none items-center gap-1.5 p-0" aria-label="Platforms">
      {(Object.keys(PLATFORM) as PlatformKey[]).map((k) => {
        const on = have.includes(k);
        const { label, Icon } = PLATFORM[k];
        return (
          <li key={k} title={on ? label : `${label}: not supported`} className={cn("grid size-4 place-items-center", on ? "text-ink-dim" : "text-ink-faint opacity-50")}>
            <Icon aria-hidden="true" className="size-4" />
            <span className="sr-only">{on ? label : `${label}: not supported`}</span>
          </li>
        );
      })}
    </ul>
  );
}

export function usedInLabel(usage: PackUsage | undefined): string {
  const n = usage?.labs.length ?? 0;
  return `Used in ${n} lab${n === 1 ? "" : "s"}`;
}

export function PackCard({
  pack,
  usage,
  onOpen,
}: {
  pack: PackSummary;
  usage: PackUsage | undefined;
  onOpen: () => void;
}): React.ReactElement {
  const tactics = tacticsOf(pack);
  const shown = tactics.slice(0, 2);
  const more = tactics.length - shown.length;
  return (
    <CatalogCard
      title={pack.title}
      id={pack.id}
      version={`v${pack.version.replace(/\.0$/, "")}`}
      icon={<Box aria-hidden="true" />}
      meta={
        <>
          <PlatformIcons pack={pack} />
          <span className="ml-auto">
            <FidelityBadge fidelity={toFidelity(pack.fidelity)} />
          </span>
        </>
      }
      description={pack.description}
      tacticColor={tactics[0]?.color}
      chips={
        <>
          {pack.cves.map((c) => (
            <Chip key={c} tone="err" mono>
              {c}
            </Chip>
          ))}
          {pack.extends && <Chip mono>extends {pack.extends}</Chip>}
          {pack.cves.length === 0 && !pack.extends && <Chip>{pack.kind}</Chip>}
          {shown.map((t) => (
            <TacticChip key={t.id} tactic={t} showTechnique={false} />
          ))}
          {more > 0 && <Chip>+{more}</Chip>}
        </>
      }
      footer={
        <>
          <span className="flex flex-col leading-tight">
            <span>{pack.checks === 0 ? "No checks" : `${pack.checks} check${pack.checks === 1 ? "" : "s"}`}</span>
            <span>{usedInLabel(usage)}</span>
          </span>
          <Button variant="secondary" size="sm" className="relative z-[1] ml-auto" onClick={onOpen} aria-label={`Details for ${pack.title}`}>
            Details
          </Button>
        </>
      }
      onOpen={onOpen}
    />
  );
}

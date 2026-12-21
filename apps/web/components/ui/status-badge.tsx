"use client";

import * as React from "react";

import { Dot, type DotStyle } from "@/components/ui/dot";
import { cn } from "@/lib/utils/cn";

/**
 * Single source of truth for the lab/build/event/severity vocabulary.
 * Each state pairs a dot shape with a label, so colour is never the only
 * signal (accessibility.html).
 */
export type Status =
  // Lab lifecycle
  | "running"
  | "building"
  | "succeeded"
  | "failed"
  | "partial"
  | "stopped"
  | "paused"
  | "notbuilt"
  | "queued"
  | "pending"
  | "unknown"
  // Event severity
  | "ok"
  | "warn"
  | "alert"
  | "info";

interface StatusMeta {
  label: string;
  /** Sets --c, the colour the badge is drawn from. */
  tone: string;
  dot: DotStyle;
  outlined?: boolean;
}

const META: Record<Status, StatusMeta> = {
  running: { label: "Running", tone: "[--c:var(--ok)]", dot: "pulse" },
  building: { label: "Building", tone: "[--c:var(--warn)]", dot: "spin" },
  succeeded: { label: "Succeeded", tone: "[--c:var(--ok)]", dot: "solid" },
  failed: { label: "Failed", tone: "[--c:var(--err)]", dot: "solid" },
  partial: { label: "Partial", tone: "[--c:var(--warn)]", dot: "half" },
  stopped: { label: "Stopped", tone: "[--c:var(--ink-mute)]", dot: "solid" },
  paused: { label: "Paused", tone: "[--c:var(--info)]", dot: "solid" },
  notbuilt: { label: "Not built", tone: "[--c:var(--ink-mute)]", dot: "hollow", outlined: true },
  queued: { label: "Queued", tone: "[--c:var(--ink-mute)]", dot: "dash" },
  pending: { label: "Pending", tone: "[--c:var(--ink-mute)]", dot: "dash" },
  unknown: { label: "Unknown", tone: "[--c:var(--ink-mute)]", dot: "hollow", outlined: true },
  ok: { label: "OK", tone: "[--c:var(--ok)]", dot: "solid" },
  warn: { label: "Warn", tone: "[--c:var(--warn)]", dot: "half" },
  alert: { label: "Alert", tone: "[--c:var(--err)]", dot: "solid" },
  info: { label: "Info", tone: "[--c:var(--info)]", dot: "solid" },
};

/**
 * Per-machine states reported by Docker, Vagrant and the agent that are not
 * lab states: the badge they should use and the word to show.
 */
const ALIASES: Record<string, { key: Status; label: string }> = {
  exited: { key: "stopped", label: "Stopped" },
  created: { key: "stopped", label: "Stopped" },
  dead: { key: "stopped", label: "Stopped" },
  poweroff: { key: "stopped", label: "Stopped" },
  not_created: { key: "notbuilt", label: "Not built" },
  not_built: { key: "notbuilt", label: "Not built" },
  aborted: { key: "stopped", label: "Stopped" },
  halted: { key: "stopped", label: "Stopped" },
  suspended: { key: "paused", label: "Suspended" },
  saved: { key: "paused", label: "Saved" },
  starting: { key: "building", label: "Starting" },
  restarting: { key: "building", label: "Restarting" },
  installing: { key: "building", label: "Installing" },
  importing: { key: "building", label: "Importing" },
  unhealthy: { key: "warn", label: "Unhealthy" },
};

function normalize(state: string): Status {
  const lower = state.toLowerCase();
  if (lower in META) return lower as Status;
  return ALIASES[lower]?.key ?? "unknown";
}

interface StatusBadgeProps {
  state: Status | string;
  /** Override the displayed label (defaults to the canonical label). */
  label?: string;
  /** Hide the leading dot. */
  iconOff?: boolean;
  /** Render a smaller badge suitable for dense rows. */
  size?: "default" | "sm";
  className?: string;
}

export function StatusBadge({ state, label, iconOff, size = "default", className }: StatusBadgeProps) {
  const key = normalize(state);
  const meta = META[key];
  return (
    <span
      data-state={key}
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full font-medium",
        "text-[color:color-mix(in_srgb,var(--c),var(--ink)_var(--tx))]",
        meta.outlined
          ? "border border-line-2 bg-transparent text-ink-dim"
          : "bg-[color-mix(in_srgb,var(--c)_12%,transparent)]",
        size === "sm" ? "h-[18px] px-1.5 text-[11px]" : "h-[22px] px-2 text-xs",
        meta.tone,
        className,
      )}
    >
      {!iconOff && <Dot kind={meta.dot} className="text-[color:var(--c)]" />}
      {label ?? ALIASES[state.toLowerCase()]?.label ?? meta.label}
    </span>
  );
}

/** Fidelity from the pack library: solid is real, half is equivalent, hollow is evidence only. */
export type Fidelity = "real" | "equivalent" | "evidence";

const FID: Record<Fidelity, { label: string; tone: string; dot: DotStyle }> = {
  real: { label: "Real", tone: "text-ok-fg", dot: "solid" },
  equivalent: { label: "Equivalent", tone: "text-info-fg", dot: "half" },
  evidence: { label: "Evidence only", tone: "text-ink-mute", dot: "hollow" },
};

export function FidelityBadge({ fidelity, className }: { fidelity: Fidelity; className?: string }) {
  const f = FID[fidelity];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[11px] font-medium", f.tone, className)}>
      <Dot kind={f.dot} className="size-[9px]" />
      <span className="text-ink-dim">{f.label}</span>
    </span>
  );
}

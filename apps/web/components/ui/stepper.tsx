"use client";

import * as React from "react";
import { Minus, Plus } from "lucide-react";

import { cn } from "@/lib/utils/cn";

interface StepperProps {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  "aria-label": string;
  className?: string;
}

/** Number stepper: fewer, the number, more. Values stay inside min and max. */
export function Stepper({ value, onChange, min = 0, max = 999, className, ...rest }: StepperProps): React.ReactElement {
  const clamp = (n: number): number => Math.min(max, Math.max(min, Number.isFinite(n) ? n : min));
  const btn =
    "grid h-full w-[30px] cursor-pointer place-items-center text-ink-dim hover:bg-bg-3 disabled:cursor-not-allowed disabled:opacity-45";
  return (
    <div
      role="group"
      aria-label={rest["aria-label"]}
      className={cn("inline-flex h-8 items-center overflow-hidden rounded-md border border-line bg-bg-2", className)}
    >
      <button type="button" className={btn} aria-label="Fewer" disabled={value <= min} onClick={() => onChange(clamp(value - 1))}>
        <Minus aria-hidden="true" className="size-4" />
      </button>
      <input
        inputMode="numeric"
        aria-label={rest["aria-label"]}
        value={value}
        onChange={(e) => onChange(clamp(Number.parseInt(e.target.value, 10)))}
        className="h-full w-12 border-x border-line bg-transparent text-center font-mono text-[13px] font-medium text-ink"
      />
      <button type="button" className={btn} aria-label="More" disabled={value >= max} onClick={() => onChange(clamp(value + 1))}>
        <Plus aria-hidden="true" className="size-4" />
      </button>
    </div>
  );
}

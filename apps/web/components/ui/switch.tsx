"use client";

import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface SwitchProps extends Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "onChange"> {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}

/** On/off switch with role="switch". Green when on. */
export const Switch = React.forwardRef<HTMLButtonElement, SwitchProps>(
  ({ checked, onCheckedChange, className, disabled, ...props }, ref) => (
    <button
      ref={ref}
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={cn(
        "relative inline-flex h-[18px] w-8 shrink-0 cursor-pointer items-center rounded-full border transition-colors duration-100 disabled:cursor-not-allowed disabled:opacity-45",
        checked ? "border-ok bg-ok" : "border-line-2 bg-bg-3",
        className,
      )}
      {...props}
    >
      <span
        aria-hidden="true"
        className={cn(
          "pointer-events-none block size-3 rounded-full transition-transform duration-100",
          checked ? "translate-x-[16px] bg-bg" : "translate-x-[2px] bg-ink-mute",
        )}
      />
    </button>
  ),
);
Switch.displayName = "Switch";

/** A switch with its label, and an optional hint underneath. */
export function SwitchRow({
  label,
  hint,
  ...props
}: SwitchProps & { label: React.ReactNode; hint?: React.ReactNode }): React.ReactElement {
  const id = React.useId();
  return (
    <div className="flex flex-col gap-0.5">
      <div className="flex items-center gap-2 text-[13px]">
        <Switch id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
        <label htmlFor={id} className="cursor-pointer">
          {label}
        </label>
      </div>
      {hint && (
        <div id={`${id}-hint`} className="ml-10 text-[11px] text-ink-mute">
          {hint}
        </div>
      )}
    </div>
  );
}

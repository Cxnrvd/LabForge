"use client";

import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface ChoiceProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: React.ReactNode;
}

const BOX =
  "relative m-0 inline-block size-4 shrink-0 cursor-pointer appearance-none border border-line-2 bg-bg-2 align-middle disabled:cursor-not-allowed disabled:opacity-45";

/** Checkbox with an optional label. `indeterminate` shows the dash. */
export const Checkbox = React.forwardRef<
  HTMLInputElement,
  ChoiceProps & { indeterminate?: boolean }
>(({ className, label, indeterminate, ...props }, ref) => {
  const inner = React.useRef<HTMLInputElement | null>(null);
  React.useEffect(() => {
    if (inner.current) inner.current.indeterminate = Boolean(indeterminate);
  }, [indeterminate]);
  const input = (
    <input
      ref={(el) => {
        inner.current = el;
        if (typeof ref === "function") ref(el);
        else if (ref) ref.current = el;
      }}
      type="checkbox"
      className={cn(
        BOX,
        "rounded",
        "checked:border-primary checked:bg-primary indeterminate:border-primary indeterminate:bg-primary",
        "checked:after:absolute checked:after:left-[4.5px] checked:after:top-[1.5px] checked:after:h-2 checked:after:w-1 checked:after:rotate-45 checked:after:border-solid checked:after:border-primary-ink checked:after:border-b-2 checked:after:border-r-2 checked:after:content-['']",
        "indeterminate:after:absolute indeterminate:after:left-[3px] indeterminate:after:top-[6.5px] indeterminate:after:h-0.5 indeterminate:after:w-2 indeterminate:after:bg-primary-ink indeterminate:after:content-['']",
        className,
      )}
      {...props}
    />
  );
  if (!label) return input;
  return (
    <label className="flex cursor-pointer items-center gap-2 text-[13px]">
      {input}
      <span>{label}</span>
    </label>
  );
});
Checkbox.displayName = "Checkbox";

export const Radio = React.forwardRef<HTMLInputElement, ChoiceProps>(({ className, label, ...props }, ref) => {
  const input = (
    <input
      ref={ref}
      type="radio"
      className={cn(
        BOX,
        "rounded-full",
        "checked:border-[5px] checked:border-primary checked:bg-primary-ink",
        className,
      )}
      {...props}
    />
  );
  if (!label) return input;
  return (
    <label className="flex cursor-pointer items-center gap-2 text-[13px]">
      {input}
      <span>{label}</span>
    </label>
  );
});
Radio.displayName = "Radio";

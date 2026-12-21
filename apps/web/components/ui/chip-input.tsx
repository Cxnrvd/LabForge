"use client";

import * as React from "react";

import { Chip } from "@/components/ui/chip";
import { Field } from "@/components/ui/input";
import { cn } from "@/lib/utils/cn";

interface ChipInputProps {
  label: string;
  values: readonly string[];
  onChange: (values: string[]) => void;
  placeholder?: string;
  hint?: React.ReactNode;
  className?: string;
}

/** Multi-value input. Enter or a comma adds a chip; Backspace on an empty box removes the last. */
export function ChipInput({ label, values, onChange, placeholder, hint, className }: ChipInputProps): React.ReactElement {
  const [draft, setDraft] = React.useState("");
  const id = React.useId();
  const add = (): void => {
    const v = draft.trim();
    if (v && !values.includes(v)) onChange([...values, v]);
    setDraft("");
  };
  return (
    <Field label={label} htmlFor={id} hint={hint} className={className}>
      <div className="flex min-h-8 flex-wrap items-center gap-1 rounded-md border border-line bg-bg-2 px-1.5 py-[5px] focus-within:outline focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-info">
        {values.map((v) => (
          <Chip key={v} onRemove={() => onChange(values.filter((x) => x !== v))} removeLabel={`Remove ${v}`}>
            {v}
          </Chip>
        ))}
        <input
          id={id}
          value={draft}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={add}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") {
              e.preventDefault();
              add();
            } else if (e.key === "Backspace" && draft === "" && values.length > 0) {
              onChange(values.slice(0, -1));
            }
          }}
          className={cn("h-5 min-w-20 flex-1 border-0 bg-transparent text-[13px] text-ink outline-none placeholder:text-ink-faint")}
        />
      </div>
    </Field>
  );
}

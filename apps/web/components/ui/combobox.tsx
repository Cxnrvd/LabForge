"use client";

import * as React from "react";

import { Field } from "@/components/ui/input";
import { cn } from "@/lib/utils/cn";

export interface ComboItem {
  value: string;
  label: React.ReactNode;
  /** Plain-text form used to filter. */
  text: string;
  /** Right-aligned detail such as platform icons. */
  trailing?: React.ReactNode;
  /** A reason shown under the "not available" separator. Unavailable items stay visible. */
  unavailable?: string;
  /** Leading mark, for example a fidelity dot. */
  leading?: React.ReactNode;
}

/** The list part of a combobox. Also used on its own in the patterns page. */
export function ComboList({ children, className, ...props }: React.HTMLAttributes<HTMLDivElement>): React.ReactElement {
  return (
    <div
      role="listbox"
      className={cn("mt-1 rounded-lg border border-line-2 bg-bg-1 p-1 shadow-pop", className)}
      {...props}
    >
      {children}
    </div>
  );
}

export function ComboOption({
  selected,
  disabled,
  className,
  children,
  ...props
}: React.HTMLAttributes<HTMLDivElement> & { selected?: boolean; disabled?: boolean }): React.ReactElement {
  return (
    <div
      role="option"
      aria-selected={selected}
      aria-disabled={disabled || undefined}
      className={cn(
        "flex min-h-8 cursor-pointer items-center gap-2 rounded-md px-2 py-1",
        selected && "bg-bg-2",
        !disabled && "hover:bg-bg-2",
        disabled && "cursor-not-allowed text-ink-faint",
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}

export function ComboSeparator({ children }: { children: React.ReactNode }): React.ReactElement {
  return <div className="mt-1 border-t border-line px-2 pb-1 pt-2 text-[11px] text-ink-mute">{children}</div>;
}

interface ComboboxProps {
  label: string;
  items: readonly ComboItem[];
  onSelect: (item: ComboItem) => void;
  placeholder?: string;
  /** Shown under the separator for items that cannot be picked, e.g. "Not available for Windows 10 on VirtualBox". */
  unavailableHeading?: string;
  emptyText?: string;
  className?: string;
}

/** Search box with a keyboard-driven list. Arrow keys move, Enter picks, Escape closes. */
export function Combobox({ label, items, onSelect, placeholder, unavailableHeading, emptyText = "Nothing matches", className }: ComboboxProps): React.ReactElement {
  const [query, setQuery] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const [active, setActive] = React.useState(0);
  const id = React.useId();
  const q = query.trim().toLowerCase();
  const matches = items.filter((i) => i.text.toLowerCase().includes(q));
  const available = matches.filter((i) => !i.unavailable);
  const blocked = matches.filter((i) => i.unavailable);

  const pick = (item: ComboItem | undefined): void => {
    if (!item || item.unavailable) return;
    onSelect(item);
    setQuery("");
    setOpen(false);
  };

  return (
    <Field label={label} htmlFor={id} className={className}>
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={open && available[active] ? `${id}-${available[active].value}` : undefined}
        value={query}
        placeholder={placeholder}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
          setActive(0);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setOpen(true);
            setActive((a) => Math.min(a + 1, Math.max(available.length - 1, 0)));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter" && open) {
            e.preventDefault();
            pick(available[active]);
          } else if (e.key === "Escape") {
            setOpen(false);
          }
        }}
        className="h-8 w-full rounded-md border border-line bg-bg-2 px-2.5 text-[13px] text-ink placeholder:text-ink-faint hover:border-line-2"
      />
      {open && (
        <ComboList id={`${id}-list`} aria-label={label}>
          {matches.length === 0 && <div className="px-2 py-2 text-xs text-ink-mute">{emptyText}</div>}
          {available.map((item, idx) => (
            <ComboOption
              key={item.value}
              id={`${id}-${item.value}`}
              selected={idx === active}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(item)}
            >
              {item.leading}
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              {item.trailing}
            </ComboOption>
          ))}
          {blocked.length > 0 && <ComboSeparator>{unavailableHeading ?? "Not available here"}</ComboSeparator>}
          {blocked.map((item) => (
            <ComboOption key={item.value} disabled>
              {item.leading}
              <span className="min-w-0 flex-1 truncate">{item.label}</span>
              <span className="text-[11px]">{item.unavailable}</span>
            </ComboOption>
          ))}
        </ComboList>
      )}
    </Field>
  );
}

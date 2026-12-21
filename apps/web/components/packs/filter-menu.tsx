"use client";

import * as React from "react";

import { FilterChip } from "@/components/patterns/catalog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

export interface FilterOption {
  value: string;
  label: string;
}

/** A filter chip that opens a menu of choices: "Platform: Any". The first option is the "off" value. */
export function FilterMenu({
  name,
  value,
  options,
  onChange,
}: {
  name: string;
  value: string;
  options: readonly FilterOption[];
  onChange: (value: string) => void;
}): React.ReactElement {
  const current = options.find((o) => o.value === value) ?? options[0]!;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <FilterChip name={name} value={current.label} pressed={value !== options[0]!.value} />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <DropdownMenuRadioGroup value={value} onValueChange={onChange}>
          {options.map((o) => (
            <DropdownMenuRadioItem key={o.value} value={o.value}>
              {o.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

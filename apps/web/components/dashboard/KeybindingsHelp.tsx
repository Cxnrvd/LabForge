"use client";

import * as React from "react";
import {
  SHORTCUTS,
  effectiveCombo,
  formatCombo,
  isMac,
  useShortcutStore,
} from "@/lib/shortcuts";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface Binding {
  combo: string[];
  description: string;
}

/** Fixed bindings that cannot be rebound. */
const FIXED: { name: string; bindings: Binding[] }[] = [
  {
    name: "Canvas (/build)",
    bindings: [
      { combo: ["Backspace"], description: "Delete selected node or edge" },
      { combo: ["Esc"], description: "Clear the selection" },
      { combo: ["Drag handle"], description: "Connect two nodes" },
    ],
  },
  {
    name: "Lab monitor (/labs/[id])",
    bindings: [
      { combo: ["Esc"], description: "Clear focused host" },
      { combo: ["Click node"], description: "Focus host (dim other edges)" },
    ],
  },
];

function useGroups(): { name: string; bindings: Binding[] }[] {
  const overrides = useShortcutStore((s) => s.overrides);
  const [mac, setMac] = React.useState(false);
  React.useEffect(() => setMac(isMac()), []);
  const rebindable = (scope: "Anywhere" | "Canvas"): Binding[] =>
    SHORTCUTS.filter((d) => d.scope === scope).map((d) => ({
      combo: formatCombo(effectiveCombo(d.id, overrides), mac),
      description: d.label,
    }));
  return [
    {
      name: "Anywhere",
      bindings: [
        ...rebindable("Anywhere"),
        { combo: ["["], description: "Collapse or expand the sidebar" },
        { combo: ["↑", "↓"], description: "Move through the sidebar links" },
      ],
    },
    {
      name: "Canvas (/build)",
      bindings: [...rebindable("Canvas"), ...FIXED[0]!.bindings],
    },
    FIXED[1]!,
  ];
}

interface KeybindingsHelpProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function KeybindingsHelp({ open, onOpenChange }: KeybindingsHelpProps) {
  const groups = useGroups();
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>Keyboard shortcuts</DialogTitle>
          <DialogDescription>
            Quick reference. Change the rebindable ones in Settings.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {groups.map((group) => (
            <div key={group.name}>
              <p className="mb-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                {group.name}
              </p>
              <ul className="space-y-1.5">
                {group.bindings.map((b) => (
                  <li
                    key={b.description}
                    className="flex items-center justify-between gap-3 text-sm"
                  >
                    <span className="text-foreground/80">{b.description}</span>
                    <span className="flex items-center gap-1">
                      {b.combo.map((k, i) => (
                        <kbd
                          key={i}
                          className="rounded border bg-muted px-1.5 py-0.5 font-mono text-[10px] font-medium"
                        >
                          {k}
                        </kbd>
                      ))}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}

"use client";

/**
 * Keyboard shortcuts. Each action has a built-in combo and the user can rebind it in Settings.
 * Overrides live in the browser only (`labforge.shortcuts.v1`).
 *
 * A combo is a string such as "Mod+K", "Mod+Shift+Z", "?" or "Alt+1". `Mod` is Ctrl on Windows and
 * Linux and Cmd on macOS. Esc is fixed (it closes things everywhere) and cannot be rebound.
 */

import * as React from "react";
import { create } from "zustand";
import { persist } from "zustand/middleware";

export type ShortcutId =
  "palette" | "help" | "save" | "undo" | "redo" | "build";

export interface ShortcutDef {
  id: ShortcutId;
  label: string;
  scope: "Anywhere" | "Canvas";
  combo: string;
}

export const SHORTCUTS: readonly ShortcutDef[] = [
  {
    id: "palette",
    label: "Command palette",
    scope: "Anywhere",
    combo: "Mod+K",
  },
  { id: "help", label: "Help and shortcuts", scope: "Anywhere", combo: "?" },
  { id: "save", label: "Save canvas", scope: "Canvas", combo: "Mod+S" },
  { id: "undo", label: "Undo", scope: "Canvas", combo: "Mod+Z" },
  { id: "redo", label: "Redo", scope: "Canvas", combo: "Mod+Shift+Z" },
  {
    id: "build",
    label: "Build and launch",
    scope: "Canvas",
    combo: "Mod+Enter",
  },
];

/** Combos the browser or the app keeps for itself. */
const RESERVED = new Set([
  "Mod+W",
  "Mod+T",
  "Mod+N",
  "Mod+R",
  "Mod+Q",
  "Mod+L",
  "Escape",
  "Tab",
  "Mod+C",
  "Mod+V",
  "Mod+X",
  "Mod+A",
]);

const MODIFIER_KEYS = new Set(["Control", "Meta", "Shift", "Alt", "AltGraph"]);

/** The combo a key event stands for, or null while only modifiers are held. */
export function comboFromEvent(
  e: Pick<
    KeyboardEvent,
    "key" | "ctrlKey" | "metaKey" | "shiftKey" | "altKey"
  > & { code?: string },
): string | null {
  if (MODIFIER_KEYS.has(e.key)) return null;
  let key =
    e.key === " " ? "Space" : e.key.length === 1 ? e.key.toUpperCase() : e.key;
  // On macOS, Option+S types "ß", so with Alt held read the physical key instead.
  if (e.altKey && e.code) {
    const m = /^(?:Key([A-Z])|Digit([0-9]))$/.exec(e.code);
    if (m) key = (m[1] ?? m[2])!;
  }
  const parts: string[] = [];
  if (e.ctrlKey || e.metaKey) parts.push("Mod");
  if (e.altKey) parts.push("Alt");
  // Shift is part of a printable symbol already ("?" is Shift+/), so only keep it for letters,
  // digits and named keys.
  const symbol = key.length === 1 && !/[A-Z0-9]/.test(key);
  if (e.shiftKey && !symbol) parts.push("Shift");
  parts.push(key);
  return parts.join("+");
}

/** Show a combo the way the user's platform writes it, for example "Ctrl Shift Z" or "⌘ ⇧ Z". */
export function formatCombo(combo: string, mac = isMac()): string[] {
  return combo.split("+").map((p) => {
    if (p === "Mod") return mac ? "⌘" : "Ctrl";
    if (p === "Shift") return mac ? "⇧" : "Shift";
    if (p === "Alt") return mac ? "⌥" : "Alt";
    return p;
  });
}

export function isMac(): boolean {
  return (
    typeof navigator !== "undefined" &&
    /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent)
  );
}

/** Why a combo cannot be used for `id`, or null when it can. */
export function comboProblem(
  id: ShortcutId,
  combo: string,
  overrides: Partial<Record<ShortcutId, string>>,
): string | null {
  if (RESERVED.has(combo))
    return `${formatCombo(combo).join(" ")} is kept by the browser or LabForge.`;
  // A bare letter or digit would fire while typing a name, so it needs a modifier.
  if (/^[A-Z0-9]$/.test(combo))
    return "Add Ctrl, Cmd or Alt so it does not fire while you type.";
  const clash = SHORTCUTS.find(
    (s) => s.id !== id && effectiveCombo(s.id, overrides) === combo,
  );
  if (clash) return `Already used by "${clash.label}".`;
  return null;
}

export function effectiveCombo(
  id: ShortcutId,
  overrides: Partial<Record<ShortcutId, string>>,
): string {
  return overrides[id] ?? SHORTCUTS.find((s) => s.id === id)!.combo;
}

interface ShortcutState {
  overrides: Partial<Record<ShortcutId, string>>;
  rebind: (id: ShortcutId, combo: string) => void;
  reset: (id: ShortcutId) => void;
  resetAll: () => void;
}

export const useShortcutStore = create<ShortcutState>()(
  persist(
    (set) => ({
      overrides: {},
      rebind: (id, combo) =>
        set((s) => ({ overrides: { ...s.overrides, [id]: combo } })),
      reset: (id) =>
        set((s) => {
          const next = { ...s.overrides };
          delete next[id];
          return { overrides: next };
        }),
      resetAll: () => set({ overrides: {} }),
    }),
    { name: "labforge.shortcuts.v1", version: 1 },
  ),
);

/** Whether the key event came from a field where typing is expected. */
function inField(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  const tag = t?.tagName?.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    Boolean(t?.isContentEditable)
  );
}

/**
 * Run `handler` when the combo bound to `id` is pressed. Combos without Ctrl or Cmd, and undo and
 * redo, stay out of text fields so typing and the field's own undo keep working.
 */
export function useShortcut(
  id: ShortcutId,
  handler: () => void,
  enabled = true,
): void {
  const combo = useShortcutStore((s) => effectiveCombo(id, s.overrides));
  const ref = React.useRef(handler);
  ref.current = handler;
  React.useEffect(() => {
    if (!enabled) return;
    const onKey = (e: KeyboardEvent): void => {
      if (comboFromEvent(e) !== combo) return;
      const needsFieldGuard =
        !combo.startsWith("Mod+") || id === "undo" || id === "redo";
      if (needsFieldGuard && inField(e)) return;
      e.preventDefault();
      ref.current();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [combo, enabled, id]);
}

/** The current combo for `id` written for this platform, for hints next to buttons. Safe to render on the server. */
export function useComboLabel(id: ShortcutId): string {
  const combo = useShortcutStore((s) => effectiveCombo(id, s.overrides));
  const [mac, setMac] = React.useState(false);
  React.useEffect(() => setMac(isMac()), []);
  return formatCombo(combo, mac).join(" ");
}

const OPEN_PALETTE = "labforge:open-palette";

/** Ask the shell to open the command palette, whatever key it is bound to. */
export function openCommandPalette(): void {
  window.dispatchEvent(new CustomEvent(OPEN_PALETTE));
}

/** Shell side of {@link openCommandPalette}. */
export function useOpenPaletteRequest(open: () => void): void {
  const ref = React.useRef(open);
  ref.current = open;
  React.useEffect(() => {
    const on = (): void => ref.current();
    window.addEventListener(OPEN_PALETTE, on);
    return () => window.removeEventListener(OPEN_PALETTE, on);
  }, []);
}

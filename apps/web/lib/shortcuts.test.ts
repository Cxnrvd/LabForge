import { describe, expect, it } from "vitest";

import {
  comboFromEvent,
  comboProblem,
  effectiveCombo,
  formatCombo,
} from "./shortcuts";

const ev = (
  key: string,
  mods: Partial<{
    ctrlKey: boolean;
    metaKey: boolean;
    shiftKey: boolean;
    altKey: boolean;
    code: string;
  }> = {},
) => ({
  key,
  ctrlKey: false,
  metaKey: false,
  shiftKey: false,
  altKey: false,
  ...mods,
});

describe("shortcuts", () => {
  it("reads Ctrl and Cmd as Mod and upper cases letters", () => {
    expect(comboFromEvent(ev("k", { ctrlKey: true }))).toBe("Mod+K");
    expect(comboFromEvent(ev("k", { metaKey: true }))).toBe("Mod+K");
    expect(comboFromEvent(ev("z", { ctrlKey: true, shiftKey: true }))).toBe(
      "Mod+Shift+Z",
    );
  });

  it("ignores a bare modifier and drops Shift from symbols", () => {
    expect(comboFromEvent(ev("Control", { ctrlKey: true }))).toBeNull();
    expect(comboFromEvent(ev("?", { shiftKey: true }))).toBe("?");
    expect(comboFromEvent(ev("Enter", { ctrlKey: true }))).toBe("Mod+Enter");
  });

  it("reads the physical key when Alt is held, because macOS Option types other characters", () => {
    expect(
      comboFromEvent(ev("ß", { metaKey: true, altKey: true, code: "KeyS" })),
    ).toBe("Mod+Alt+S");
    expect(comboFromEvent(ev("¡", { altKey: true, code: "Digit1" }))).toBe(
      "Alt+1",
    );
  });

  it("formats for the platform", () => {
    expect(formatCombo("Mod+Shift+Z", false)).toEqual(["Ctrl", "Shift", "Z"]);
    expect(formatCombo("Mod+K", true)).toEqual(["⌘", "K"]);
  });

  it("uses the built-in combo until overridden", () => {
    expect(effectiveCombo("save", {})).toBe("Mod+S");
    expect(effectiveCombo("save", { save: "Mod+Alt+S" })).toBe("Mod+Alt+S");
  });

  it("refuses reserved, bare and duplicate combos", () => {
    expect(comboProblem("save", "Mod+W", {})).toMatch(/kept by the browser/);
    expect(comboProblem("save", "S", {})).toMatch(/Ctrl, Cmd or Alt/);
    expect(comboProblem("save", "Mod+K", {})).toMatch(/Command palette/);
    expect(comboProblem("save", "Mod+Alt+S", {})).toBeNull();
    // A combo the action already owns is not a clash with itself.
    expect(comboProblem("save", "Mod+S", {})).toBeNull();
  });
});

"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

/** Browser only canvas preferences. Stored under `labforge.ui.v1`. */
interface UiState {
  snapToGrid: boolean;
  protocolChips: boolean;
  arrowheads: boolean;
  attackPath: boolean;
  rules: boolean;
  tool: "select" | "pan";
  set: (patch: Partial<Omit<UiState, "set">>) => void;
}

export const useUiStore = create<UiState>()(
  persist(
    (set) => ({
      snapToGrid: true,
      protocolChips: true,
      arrowheads: false,
      attackPath: false,
      rules: false,
      tool: "select",
      set: (patch) => set(patch),
    }),
    {
      name: "labforge.ui.v1",
      version: 1,
      partialize: (s) => ({
        snapToGrid: s.snapToGrid,
        protocolChips: s.protocolChips,
        arrowheads: s.arrowheads,
        attackPath: s.attackPath,
        rules: s.rules,
      }),
    },
  ),
);

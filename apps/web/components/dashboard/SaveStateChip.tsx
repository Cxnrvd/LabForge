"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { Dot } from "@/components/ui/dot";

import { api, type ApiError } from "@/lib/api/client";
import {
  currentContentSignature,
  selectSaveState,
  useTopologyStore,
  type SaveState,
} from "@/lib/store/topology-store";
import { relativeTime } from "@/lib/utils/profile";

const LABEL: Record<Exclude<SaveState, "empty">, string> = {
  unsaved: "Unsaved changes",
  browser: "Saved in browser",
  server: "Saved to server",
};

const HINT: Record<Exclude<SaveState, "empty">, string> = {
  unsaved: "not saved yet",
  browser: "server copy is older",
  server: "",
};

/** Saves the current canvas to the API and records the revision that was saved. */
export function useSaveToServer(silent = false) {
  const qc = useQueryClient();
  const m = useMutation<unknown, ApiError, void>({
    mutationFn: async () => {
      const store = useTopologyStore.getState();
      const topology = store.toTopology();
      if (topology.nodes.length === 0)
        throw {
          detail: "Add a node before saving.",
          code: "empty",
        } as ApiError;
      const revision = store.revision;
      const signature = currentContentSignature();
      await api.saveTopology(topology);
      useTopologyStore.getState().markServerSaved(revision, signature);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["stored-topologies"] });
      if (!silent) toast.success("Saved to server");
    },
    // Autosave stays quiet: the chip simply stays on "Saved in browser" and a click shows why.
    onError: (err) => {
      if (!silent) toast.error("Save failed", { description: err.detail });
    },
  });
  return m;
}

/** Top bar chip: unsaved, saved in browser or saved to server. Click to save when it is not on the server. */
export function SaveStateChip(): React.ReactElement | null {
  const state = useTopologyStore((s) => selectSaveState(s));
  const savedAt = useTopologyStore((s) => s.serverSavedAt);
  const save = useSaveToServer();
  const revision = useTopologyStore((s) => s.revision);
  const auto = useSaveToServer(true);
  const autoRef = React.useRef(auto);
  autoRef.current = auto;
  const [, tick] = React.useReducer((n: number) => n + 1, 0);

  React.useEffect(() => {
    const id = window.setInterval(tick, 30_000);
    return () => window.clearInterval(id);
  }, []);

  // Autosave: a couple of seconds after the last edit, send it to the server. One attempt per
  // edit, so a topology the server rejects (validation errors) does not retry in a loop.
  React.useEffect(() => {
    if (state !== "browser") return;
    const id = window.setTimeout(() => {
      if (!autoRef.current.isPending) autoRef.current.mutate();
    }, 2500);
    return () => window.clearTimeout(id);
  }, [state, revision]);

  // Only an edit that localStorage has not accepted yet is at risk when the tab closes.
  React.useEffect(() => {
    if (state !== "unsaved") return;
    const warn = (e: BeforeUnloadEvent): void => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [state]);

  if (state === "empty") return null;
  const time =
    state === "server" && savedAt ? relativeTime(savedAt) : HINT[state];
  const tone = state === "server" ? "ok" : state === "browser" ? "warn" : "err";
  return (
    <button
      type="button"
      className="inline-flex h-6 shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-full border border-line bg-transparent px-2.5 text-xs text-ink-mute hover:border-line-2"
      onClick={() => {
        if (state !== "server" && !save.isPending) save.mutate();
      }}
      title={
        state === "server"
          ? "The server copy is up to date"
          : "Saves to the server automatically after a moment. Click to save now."
      }
      aria-live="polite"
    >
      <Dot kind="solid" className={tone === "ok" ? "text-ok" : tone === "warn" ? "text-warn" : "text-err"} />
      <span className="max-sm:sr-only">{save.isPending ? "Saving" : LABEL[state]}</span>
      {time && <span className="max-sm:sr-only">· {time}</span>}
    </button>
  );
}

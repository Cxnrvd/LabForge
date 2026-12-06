"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, type ApiError } from "@/lib/api/client";
import { useGenerateZip, useValidateTopology } from "@/lib/api/hooks";
import { fitZonesToNodes, layoutTopology, LAYOUT_NODE_H, LAYOUT_NODE_W } from "@/lib/canvas/auto-layout";
import { useLaunchStore } from "@/lib/store/launch-store";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";
import { downloadBlob, downloadJson } from "@/lib/utils/download";
import { LabConfig } from "@labforge/schema";

/** Everything the canvas can do to the whole topology. Used by the page actions and the floating toolbar. */
export function useCanvasActions() {
  const qc = useQueryClient();
  const validate = useValidateTopology();
  const generate = useGenerateZip();
  const showLaunch = useLaunchStore((s) => s.show);

  const save = useMutation<Awaited<ReturnType<typeof api.saveTopology>>, ApiError, Parameters<typeof api.saveTopology>[0]>({
    mutationFn: (topology) => api.saveTopology(topology),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["stored-topologies"] });
    },
  });

  const handleSave = React.useCallback(async (): Promise<void> => {
    const store = useTopologyStore.getState();
    const topology = store.toTopology();
    if (topology.nodes.length === 0) {
      toast.error("Canvas is empty", { description: "Add a node before saving." });
      return;
    }
    const revisionAtSave = store.revision;
    try {
      const saved = await save.mutateAsync(topology);
      useTopologyStore.getState().markServerSaved(revisionAtSave);
      toast.success("Topology saved", { description: `${saved.name} is in your Saved topologies list.` });
    } catch (err) {
      const e = err as ApiError;
      toast.error("Save failed", {
        description: e.code === "invalid_topology" ? "Topology has validation errors. Fix them and try again." : (e.detail ?? "Check API logs."),
      });
    }
  }, [save]);

  const handleValidate = React.useCallback(async (): Promise<void> => {
    const store = useTopologyStore.getState();
    try {
      const result = await validate.mutateAsync(store.toTopology());
      store.setValidationIssues(result.issues);
      if (result.valid) {
        toast.success("Topology is valid", {
          description: result.issues.length > 0 ? `${result.issues.length} warning(s)` : "No issues found.",
        });
      } else {
        toast.error(`${result.issues.length} validation issue(s)`, { description: result.issues[0]?.message ?? "See nodes for details." });
      }
    } catch (err) {
      toast.error("Validation failed", { description: (err as { detail?: string }).detail });
    }
  }, [validate]);

  const handleExportJson = React.useCallback((): void => {
    const topology = useTopologyStore.getState().toTopology();
    if (topology.nodes.length === 0) {
      toast.error("Canvas is empty", { description: "Add a node before exporting." });
      return;
    }
    downloadJson(topology, `${topology.name.toLowerCase().replace(/\s+/g, "-")}.json`);
    toast.success("Exported topology.json");
  }, []);

  const handleImportJson = React.useCallback(async (file: File): Promise<void> => {
    try {
      const parsed = LabConfig.parse(JSON.parse(await file.text()));
      useTopologyStore.getState().loadTopology(parsed);
      toast.success(`Imported "${parsed.name}"`);
    } catch (err) {
      toast.error("Could not import that file", { description: err instanceof Error ? err.message.slice(0, 160) : "Not a LabForge topology." });
    }
  }, []);

  const handleGenerate = React.useCallback(async (): Promise<void> => {
    const topology = useTopologyStore.getState().toTopology();
    if (topology.nodes.length === 0) {
      toast.error("Canvas is empty", { description: "Add at least one node first." });
      return;
    }
    try {
      const blob = await generate.mutateAsync(topology);
      const filename = `labforge-${topology.name.toLowerCase().replace(/\s+/g, "-")}.zip`;
      downloadBlob(blob, filename);
      toast.success("Lab generated", { description: filename });
    } catch (err) {
      toast.error("Generation failed", { description: (err as { detail?: string }).detail ?? "Check API logs." });
    }
  }, [generate]);

  const handleAutoLayout = React.useCallback((): void => {
    const { nodes, edges, applyLayout } = useTopologyStore.getState();
    const real = nodes.filter((n) => !isZone(n));
    if (real.length === 0) {
      toast.error("Canvas is empty");
      return;
    }
    const positions = layoutTopology(real.map((n) => ({ id: n.id, type: n.type })), edges.map((e) => ({ source: e.source, target: e.target })));
    const before = new Map(real.map((n) => [n.id, { x: n.position.x + LAYOUT_NODE_W / 2, y: n.position.y + LAYOUT_NODE_H / 2 }]));
    const after = new Map(positions.map((p) => [p.id, p.position]));
    const zones = nodes.filter(isZone).map((z) => ({ id: z.id, box: { x: z.position.x, y: z.position.y, width: z.data.zone.size.width, height: z.data.zone.size.height } }));
    applyLayout(positions, fitZonesToNodes(zones, before, after));
    toast.success("Auto layout applied");
  }, []);

  const handleNew = React.useCallback((): void => {
    const s = useTopologyStore.getState();
    if (s.nodes.length > 0 && !window.confirm("Clear the canvas and start a new topology? This can't be undone.")) return;
    s.reset();
    toast.success("Canvas cleared", { description: "Starting a new topology." });
  }, []);

  const handleBuild = React.useCallback((): void => {
    if (useTopologyStore.getState().toTopology().nodes.length === 0) {
      toast.error("Canvas is empty", { description: "Add at least one node first." });
      return;
    }
    showLaunch();
  }, [showLaunch]);

  return {
    save: handleSave,
    saving: save.isPending,
    validate: handleValidate,
    validating: validate.isPending,
    exportJson: handleExportJson,
    importJson: handleImportJson,
    generate: handleGenerate,
    generating: generate.isPending,
    autoLayout: handleAutoLayout,
    newTopology: handleNew,
    build: handleBuild,
  };
}

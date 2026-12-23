"use client";

import * as React from "react";
import {
  Background,
  BackgroundVariant,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Connection,
  type OnConnect,
} from "@xyflow/react";

import { BuildPreflightBanner } from "./BuildPreflightBanner";
import { FloatingPalette, PALETTE_DROP_KEY, readPaletteDrop } from "./FloatingPalette";
import { FloatingToolbar } from "./FloatingToolbar";
import { StatusStrip } from "./StatusStrip";
import { edgeTypes } from "./edges";
import { nodeTypes } from "./nodes";
import { AttackPathOverlay, useAttackHighlight } from "./AttackPathOverlay";
import { RulesOverlay } from "./RulesOverlay";
import { OnboardingTour } from "./OnboardingTour";
import { NodeConfigPanel } from "@/components/panels/NodeConfigPanel";
import { EdgeEditorPanel } from "@/components/panels/EdgeEditorPanel";
import { ZoneInspector } from "@/components/panels/ZoneInspector";
import { rememberZone, settleMove } from "@/lib/canvas/zone-move";
import { useUiStore } from "@/lib/store/ui-store";
import {
  type AnyFlowNode,
  type FlowEdge,
  useTopologyStore,
} from "@/lib/store/topology-store";
import {
  SAMPLE_TOPOLOGY,
  hasSeenBuild,
  markBuildSeen,
} from "@/lib/canvas/sample-topology";

function InnerCanvas() {
  const nodes = useTopologyStore((s) => s.nodes);
  const edges = useTopologyStore((s) => s.edges);
  const fitToken = useTopologyStore((s) => s.fitToken);
  const applyNodeChanges = useTopologyStore((s) => s.applyNodeChanges);
  const applyEdgeChanges = useTopologyStore((s) => s.applyEdgeChanges);
  const connect = useTopologyStore((s) => s.connect);
  const setSelectedNode = useTopologyStore((s) => s.setSelectedNode);
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const addNode = useTopologyStore((s) => s.addNode);
  const addZone = useTopologyStore((s) => s.addZone);
  const setSelectedEdge = useTopologyStore((s) => s.setSelectedEdge);
  const inspectorOpen = useTopologyStore((s) => (s.selectedEdgeId !== null && s.edges.some((e) => e.id === s.selectedEdgeId)) || (s.selectedNodeId !== null && s.nodes.some((n) => n.id === s.selectedNodeId)));
  const snapToGrid = useUiStore((s) => s.snapToGrid);
  const tool = useUiStore((s) => s.tool);

  const { fitView, getViewport, setViewport, setCenter, getNode, screenToFlowPosition } = useReactFlow();
  const lastFitToken = React.useRef(0);
  const highlight = useAttackHighlight();
  // The inspector docks beside the canvas and changes its width. Preserve the user's zoom
  // on open and on close: if the selected node would end up behind the panel, pan to recentre
  // it at the captured zoom, never call fitView (which scales the whole diagram down to fit
  // the narrower viewport, defeating the point of the preservation).
  const firstInspector = React.useRef(true);
  const zoomOnOpen = React.useRef<number | null>(null);
  React.useEffect(() => {
    if (firstInspector.current) {
      firstInspector.current = false;
      return;
    }
    if (inspectorOpen) {
      const vp = getViewport();
      zoomOnOpen.current = vp.zoom;
      // setCenter on the selected node (if any), at the captured zoom, after the layout
      // settles. If no node is selected (edge selection, say), leave the viewport alone.
      const sel = useTopologyStore.getState().selectedNodeId;
      if (!sel) return;
      const node = getNode(sel);
      if (!node) return;
      const w = node.width ?? (node.measured?.width ?? 0);
      const h = node.height ?? (node.measured?.height ?? 0);
      const cx = node.position.x + w / 2;
      const cy = node.position.y + h / 2;
      const t = window.setTimeout(
        () => void setCenter(cx, cy, { zoom: vp.zoom, duration: 200 }),
        80,
      );
      return () => window.clearTimeout(t);
    }
    // On close, restore the zoom the user had when they opened the inspector. Keep the
    // current pan; the user can reach what they want from there.
    if (zoomOnOpen.current !== null) {
      const vp = getViewport();
      const target = zoomOnOpen.current;
      zoomOnOpen.current = null;
      void setViewport({ x: vp.x, y: vp.y, zoom: target }, { duration: 200 });
    }
  }, [inspectorOpen, getViewport, setViewport, setCenter, getNode]);

  // Esc clears the selection. Delete and Backspace are handled by React Flow.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (e.key !== "Escape") return;
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      const st = useTopologyStore.getState();
      if (st.selectedNodeId || st.selectedEdgeId) st.setSelectedNode(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // When the attack-path overlay is active, dim every edge that isn't on a
  // ranked path. Computed in a memo so we don't allocate new edge style
  // objects on every render.
  const displayedEdges = React.useMemo(() => {
    if (!highlight.active) return edges;
    return edges.map((e) => ({
      ...e,
      style: {
        ...(e.style ?? {}),
        opacity: highlight.edges.has(e.id) ? 1 : 0.12,
        transition: "opacity 200ms",
      },
    }));
  }, [edges, highlight]);

  // Drag-and-drop from the NodePalette into the canvas. We only claim the
  // drag when the incoming dataTransfer carries our private MIME so a
  // user dropping a stray file from their OS isn't accidentally consumed.
  const handleDragOver = React.useCallback((e: React.DragEvent) => {
    if (e.dataTransfer.types.includes(PALETTE_DROP_KEY)) {
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
    }
  }, []);
  const handleDrop = React.useCallback(
    (e: React.DragEvent) => {
      const drop = readPaletteDrop(e);
      if (!drop) return;
      e.preventDefault();
      const position = screenToFlowPosition({ x: e.clientX, y: e.clientY });
      if (drop.kind === "zone") addZone(drop.shape, position);
      else addNode(drop.item.type, position, { label: drop.item.nodeLabel, roles: drop.item.roles });
    },
    [addNode, addZone, screenToFlowPosition],
  );

  // First-visit experience: pre-load a small sample so the canvas isn't a
  // blank screen with no idea what to do. Skipped on subsequent visits and
  // when the canvas already has content (e.g. /build/[slug] streamed in
  // a saved topology).
  React.useEffect(() => {
    if (hasSeenBuild()) return;
    if (useTopologyStore.getState().nodes.length > 0) return;
    loadTopology(SAMPLE_TOPOLOGY);
    markBuildSeen();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Re-fit the viewport whenever a new topology is loaded into the store.
  // The 80ms+280ms two-pass mirrors what TemplateGallery did, so it works
  // when the canvas is already mounted (e.g. /build/[slug]).
  //
  // On the very first render with a pre-loaded topology, ReactFlow's own `fitView`
  // prop fires, AND this effect sees fitToken flip 0 -> 1 and would fire the
  // two-pass as well. That double fit shows as a visible zoom-and-jump on open.
  // A mount ref swallows the first non-zero fitToken so mount-time fit is left
  // to ReactFlow alone; subsequent token changes (template loads, "Fit to screen"
  // button) still go through the two-pass.
  const skippedInitialFit = React.useRef(false);
  React.useEffect(() => {
    if (fitToken === lastFitToken.current) return;
    lastFitToken.current = fitToken;
    if (fitToken === 0) return; // initial mount handled by `fitView` prop
    if (!skippedInitialFit.current) {
      skippedInitialFit.current = true;
      return;
    }
    if (nodes.length === 0) return;
    const t1 = window.setTimeout(
      () => fitView({ ...FIT_OPTIONS, duration: 0 }),
      80,
    );
    const t2 = window.setTimeout(
      () => fitView({ ...FIT_OPTIONS, duration: 450 }),
      280,
    );
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, [fitToken, fitView, nodes.length]);

  // A drawn connection starts as plain TCP and the edge editor opens on it.
  const handleConnect: OnConnect = (params: Connection) => {
    connect(params, "tcp", null);
  };

  return (
    <div className="flex h-full w-full">
      <div
        className="relative h-full min-w-0 flex-1 bg-bg text-ink-dim"
        onDragOver={handleDragOver}
        onDrop={handleDrop}
      >
        {/* Shared arrow marker referenced by every edge's marker-end.
            Inherits color from `currentColor` so it matches the edge stroke. */}
        <svg className="pointer-events-none absolute h-0 w-0" aria-hidden>
          <defs>
            <marker id="labforge-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
            </marker>
          </defs>
        </svg>
        <ReactFlow<AnyFlowNode, FlowEdge>
          nodes={nodes}
          edges={displayedEdges}
          onNodesChange={applyNodeChanges}
          onEdgesChange={applyEdgeChanges}
          onConnect={handleConnect}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          nodesDraggable={tool === "select"}
          panOnDrag
          selectionOnDrag={false}
          fitView
          fitViewOptions={{ ...FIT_OPTIONS, duration: 450 }}
          snapToGrid={snapToGrid}
          snapGrid={[8, 8]}
          onPaneClick={() => setSelectedNode(null)}
          onNodeClick={(_, n) => {
            if (n.type === "zone") setSelectedNode(n.id);
          }}
          onNodeDragStart={(_, n) => void rememberZone(n.id)}
          onNodeDragStop={(_, n) => void settleMove(n.id)}
          onEdgeClick={(_, edge) => setSelectedEdge(edge.id)}
          proOptions={{ hideAttribution: true }}
          defaultEdgeOptions={{ type: "protocol" }}
        >
          <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="var(--line-2)" />
        </ReactFlow>

        {/*
          z-index ladder for floating canvas chrome:
            z-50  OnboardingTour coach-marks
            z-30  BuildPreflightBanner (red/amber blocker, must be visible)
            z-20  FloatingPalette, FloatingToolbar, StatusStrip, AttackPathOverlay
        */}
        <FloatingToolbar inspectorOpen={inspectorOpen} />
        <BuildPreflightBanner />
        <FloatingPalette />
        <StatusStrip />
        <AttackPathOverlay />
        <RulesOverlay />
        <OnboardingTour />
      </div>
      <NodeConfigPanel />
      <EdgeEditorPanel />
      <ZoneInspector />
    </div>
  );
}

// Keep the nodes clear of the floating palette (left), toolbar (top) and status strip (bottom).
const FIT_OPTIONS = {
  padding: { top: "96px", left: "96px", right: "60px", bottom: "80px" },
  minZoom: 0.2,
  maxZoom: 1.5,
} as const;

export function LabCanvas() {
  return (
    <ReactFlowProvider>
      <InnerCanvas />
    </ReactFlowProvider>
  );
}

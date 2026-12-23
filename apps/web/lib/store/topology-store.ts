"use client";

import { protocolsLabel } from "@/lib/canvas/edge-protocols";
import { generateStrongPassword } from "@/lib/settings/strong-password";
import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import { useShallow } from "zustand/react/shallow";
import {
  type Edge as RFEdge,
  type Node as RFNode,
  applyEdgeChanges,
  applyNodeChanges,
  type EdgeChange,
  type NodeChange,
  type Connection,
} from "@xyflow/react";

import {
  DEFAULT_OS_PER_NODE_TYPE,
  NODE_TYPE_LABELS,
  type LabConfig,
  type NodeType,
  type TopologyEdge,
  type TopologyNode,
  type Protocol,
  type ValidationIssue,
  type Zone,
  type ZoneShape,
} from "@labforge/schema";

import type { PlannedMachine } from "@/lib/import-plan";
import { stampOrigin, stampPosition, type StampLayout } from "@/lib/stamp";
import type { Pasted } from "@/lib/canvas/paste";
import {
  allocateSubnet,
  nextHostIn,
  smallestContaining,
} from "@/lib/canvas/subnets";
import {
  BUILTIN_NETWORK,
  getWorkspaceDefaults,
  resolveDefaultCreds,
} from "@/lib/settings/defaults";

const HISTORY_LIMIT = 100;
/** Node footprint on the canvas, used to find the zone a dropped node sits in. */
export const NODE_W = 112;
export const NODE_H = 100;

export interface FlowNodeData extends Record<string, unknown> {
  topologyNode: TopologyNode;
  /** True while the login is the workspace default and was never edited. Not exported to topology files. */
  credsFromDefault?: boolean;
}

export type FlowNode = RFNode<FlowNodeData, NodeType>;

export interface FlowZoneData extends Record<string, unknown> {
  zone: Zone;
}

export type FlowZone = RFNode<FlowZoneData, "zone">;

export interface FlowEdgeData extends Record<string, unknown> {
  topologyEdge: TopologyEdge;
}
export type FlowEdge = RFEdge<FlowEdgeData>;

export type AnyFlowNode = FlowNode | FlowZone;

interface HistoryEntry {
  nodes: AnyFlowNode[];
  edges: FlowEdge[];
  meta: LabMeta;
}

/** Extra values a palette tile gives a new node. Variant tiles reuse an existing NodeType. */
export interface NodePreset {
  label?: string;
  roles?: string[];
}

export interface LabMeta {
  id: string;
  name: string;
  description: string;
  network_cidr: string;
  provider: "virtualbox" | "vmware" | "libvirt" | "docker";
  /** Edges become real firewall rules on each VM. */
  enforce_edges?: boolean;
  /** SIEM pick at victim nodes. Unset keeps the historical Wazuh default. */
  siem?: "wazuh" | "splunk" | "elastic" | "none" | null;
  dns?: LabConfig["dns"];
  /** Scenario Story: staged narrative pinned to attack_stage'd nodes. */
  story?: LabConfig["story"];
}

interface TopologyState {
  nodes: AnyFlowNode[];
  edges: FlowEdge[];
  meta: LabMeta;
  selectedNodeId: string | null;
  validationIssues: ValidationIssue[];
  past: HistoryEntry[];
  future: HistoryEntry[];
  /** Increments every time `loadTopology` runs — the canvas observes this
   *  counter and re-fits the viewport when it changes. */
  fitToken: number;
  /** Bumped whenever the topology content changes (not for selection or zoom). */
  revision: number;
  /** Revision last written to localStorage. */
  browserRevision: number;
  /** Revision last saved to the API, or null when it never was. */
  serverRevision: number | null;
  serverSavedAt: number | null;
  markServerSaved: (revision: number, signature?: string) => void;
  /** Re-apply the workspace default login to nodes that never had their own. */
  refreshDefaultCreds: () => void;

  applyNodeChanges: (changes: NodeChange<AnyFlowNode>[]) => void;
  applyEdgeChanges: (changes: EdgeChange<FlowEdge>[]) => void;
  addNode: (
    type: NodeType,
    position: { x: number; y: number },
    preset?: NodePreset,
  ) => string | null;
  removeNode: (id: string) => void;
  updateNodeConfig: (
    id: string,
    updater: (node: TopologyNode) => TopologyNode,
  ) => void;
  setNodePositions: (
    updates: { id: string; position: { x: number; y: number } }[],
  ) => void;
  /** Move nodes and resize zones in one undo step. */
  applyLayout: (
    positions: { id: string; position: { x: number; y: number } }[],
    zoneBoxes: {
      id: string;
      box: { x: number; y: number; width: number; height: number };
    }[],
  ) => void;
  /** Returns the new edge id (selected, so the edge editor opens on it). */
  connect: (
    params: Connection,
    protocol: Protocol,
    port: number | null,
  ) => string | undefined;
  updateEdge: (
    id: string,
    updater: (edge: TopologyEdge) => TopologyEdge,
  ) => void;
  duplicateNode: (id: string) => string | null;
  /** Add machines read from a file, as one undo step. */
  importMachines: (planned: PlannedMachine[]) => string[];
  /** Many copies of one machine in a single undo step. Returns the new ids. */
  /** `zoneId`: put the copies inside that zone and give them addresses from its subnet. Omit to keep the original's place. */
  stampNode: (id: string, names: string[], layout: StampLayout, zoneId?: string | null) => string[];
  /** Paste copied machines (and the links between them) as one undo step. Returns the new ids. */
  pasteMachines: (clip: { nodes: TopologyNode[]; edges: TopologyEdge[] }, items: Pasted[]) => string[];
  selectedEdgeId: string | null;
  removeEdge: (id: string) => void;
  setSelectedNode: (id: string | null) => void;
  setSelectedEdge: (id: string | null) => void;
  setValidationIssues: (issues: ValidationIssue[]) => void;
  setMeta: (meta: Partial<LabMeta>) => void;
  loadTopology: (topology: LabConfig) => void;
  reset: () => void;
  toTopology: () => LabConfig;

  // Zones
  addZone: (shape: ZoneShape, position: { x: number; y: number }) => void;
  updateZone: (id: string, updater: (zone: Zone) => Zone) => void;
  removeZone: (id: string) => void;

  undo: () => void;
  redo: () => void;
  canUndo: () => boolean;
  canRedo: () => boolean;
}

function uid(prefix: string): string {
  return `${prefix}-${Math.random().toString(36).slice(2, 8)}-${Date.now().toString(36)}`;
}

function defaultMeta(): LabMeta {
  const net = getWorkspaceDefaults()?.network_defaults ?? BUILTIN_NETWORK;
  return {
    id: uid("lab"),
    name: "Untitled Lab",
    description: "",
    network_cidr: net.cidr,
    provider: net.provider,
  };
}

function nextIp(network: string, used: Set<string>): string {
  const first =
    getWorkspaceDefaults()?.network_defaults.first_host ??
    BUILTIN_NETWORK.first_host;
  return (
    nextHostIn(network, used, first) ??
    nextHostIn(network, new Set(), first) ??
    "192.168.56.10"
  );
}

const DEFAULT_ROLES_PER_TYPE: Partial<Record<NodeType, string[]>> = {
  domain_controller: ["AD-Domain-Services", "DNS"],
  attacker: ["nmap"],
  database: ["mysql"],
  ics_plc: ["openplc", "modbus-tcp"],
  ics_hmi: ["rapidscada", "modbus-master"],
  camera: ["mediamtx", "rtsp-server"],
  internet: ["external"],
};

const ZONE_PALETTE: Record<ZoneShape, string> = {
  rectangle: "#22d3ee",
  ellipse: "#a855f7",
  triangle: "#f59e0b",
  cloud: "#38bdf8",
};

function defaultNodeFor(
  type: NodeType,
  position: { x: number; y: number },
  network: string,
  usedIps: Set<string>,
  usedHostnames: Set<string>,
): TopologyNode {
  const ip = nextIp(network, usedIps);
  let hostname = `${type.replace(/_/g, "-")}`.toUpperCase();
  let suffix = 1;
  while (usedHostnames.has(hostname.toLowerCase())) {
    suffix += 1;
    hostname = `${type.replace(/_/g, "-").toUpperCase()}${suffix}`;
  }
  return {
    id: uid("n"),
    type,
    label: NODE_TYPE_LABELS[type],
    position,
    config: {
      os: DEFAULT_OS_PER_NODE_TYPE[type],
      ip,
      hostname,
      cves: [],
      packs: [],
      interfaces: [],
      ip_auto: false,
      start_after: [],
      start_wait: "up",
      start_delay_seconds: 30,
      roles: DEFAULT_ROLES_PER_TYPE[type] ?? [],
      memory_mb:
        type === "domain_controller" ? 4096 : type === "ics_plc" ? 1024 : 2048,
      cpus: 2,
      credentials: { ...resolveDefaultCreds(type, getWorkspaceDefaults()) },
      vlan: null,
      gateway: null,
      gui: false,
    },
    attack_tags: [],
  };
}

/** The next free address in the lab network, for pasting. */
export function freeIpFor(network: string, used: Set<string>): string {
  return nextIp(network, used);
}

function toFlowNode(node: TopologyNode): FlowNode {
  return {
    id: node.id,
    type: node.type,
    position: node.position,
    data: { topologyNode: node },
  };
}

function toFlowZone(zone: Zone): FlowZone {
  return {
    id: zone.id,
    type: "zone",
    position: zone.position,
    width: zone.size.width,
    height: zone.size.height,
    style: { width: zone.size.width, height: zone.size.height },
    // Use React Flow's own zIndex prop instead of style.zIndex. Some
    // versions of fitView's getNodesBounds excludes nodes with a negative
    // CSS z-index, which shifts the computed bounding box off-center.
    zIndex: -1,
    data: { zone },
    draggable: true,
    selectable: true,
  };
}

function toFlowEdge(edge: TopologyEdge): FlowEdge {
  return {
    id: edge.id,
    source: edge.source,
    target: edge.target,
    type: "protocol",
    label: edge.label ?? protocolsLabel(edge),
    data: { topologyEdge: edge },
  };
}

/** Zones first, biggest at the back, so a zone inside another stays clickable on top of it. */
function orderZones(nodes: AnyFlowNode[]): AnyFlowNode[] {
  const zones = nodes.filter((n): n is FlowZone => n.type === "zone");
  const rest = nodes.filter((n) => n.type !== "zone");
  zones.sort(
    (a, b) =>
      b.data.zone.size.width * b.data.zone.size.height -
      a.data.zone.size.width * a.data.zone.size.height,
  );
  return [...zones, ...rest];
}

function isZone(n: AnyFlowNode): n is FlowZone {
  return n.type === "zone";
}

function snapshot(state: TopologyState): HistoryEntry {
  return {
    nodes: state.nodes.map((n): AnyFlowNode =>
      isZone(n) ? { ...n, data: { ...n.data } } : { ...n, data: { ...n.data } },
    ),
    edges: state.edges.map((e) => ({
      ...e,
      data: e.data ? { ...e.data } : undefined,
    })),
    meta: { ...state.meta },
  };
}

// Where the nodes were when the current drag started. Undo has to return there; the state
// seen when the drag ends already contains the moved positions.
let dragOrigin: HistoryEntry | null = null;

function pushHistory(
  state: TopologyState,
): Pick<TopologyState, "past" | "future"> {
  const next = [...state.past, snapshot(state)];
  return {
    past:
      next.length > HISTORY_LIMIT
        ? next.slice(next.length - HISTORY_LIMIT)
        : next,
    future: [],
  };
}

/**
 * Persisted slice of the store. We only save the user's lab content
 * (nodes, edges, meta) — not transient state like undo history or fit
 * tokens — so reopening the canvas after a crash restores their work
 * without dragging restored selection state along.
 */
type PersistedSlice = {
  nodes: AnyFlowNode[];
  edges: FlowEdge[];
  meta: LabMeta;
};

export const useTopologyStore = create<TopologyState>()(
  persist(
    (set, get) => ({
      nodes: [],
      edges: [],
      meta: defaultMeta(),
      selectedNodeId: null,
      selectedEdgeId: null,
      validationIssues: [],
      past: [],
      future: [],
      fitToken: 0,
      revision: 0,
      browserRevision: 0,
      serverRevision: null,
      serverSavedAt: null,
      markServerSaved: (revision, signature) => {
        const at = Date.now();
        set({ serverRevision: revision, serverSavedAt: at });
        rememberServerSave(
          signature ?? contentSignature(useTopologyStore.getState()),
          at,
        );
      },
      refreshDefaultCreds: () => {
        set((state) => {
          let changed = false;
          const nodes = state.nodes.map((n) => {
            if (isZone(n) || !n.data.credsFromDefault) return n;
            const next = resolveDefaultCreds(
              n.data.topologyNode.type,
              getWorkspaceDefaults(),
            );
            const cur = n.data.topologyNode.config.credentials;
            if (
              cur.username === next.username &&
              cur.password === next.password
            )
              return n;
            changed = true;
            const top = n.data.topologyNode;
            return {
              ...n,
              data: {
                ...n.data,
                topologyNode: {
                  ...top,
                  config: { ...top.config, credentials: { ...next } },
                },
              },
            };
          });
          return changed ? { nodes } : state;
        });
      },

      applyNodeChanges: (changes) => {
        const positionDone = changes.some(
          (c) => c.type === "position" && c.dragging === false,
        );
        const positionMoving = changes.some(
          (c) => c.type === "position" && c.dragging === true,
        );
        const removed = changes.some((c) => c.type === "remove");
        const dimChanges = changes.filter((c) => c.type === "dimensions");

        // Snapshot the OLD state BEFORE applying changes; otherwise undo
        // restores the same state we just produced, i.e. no-op.
        set((state) => {
          if (positionMoving && dragOrigin === null)
            dragOrigin = snapshot(state);
          const newNodes = applyNodeChanges(changes, state.nodes);
          const update: Partial<TopologyState> = { nodes: newNodes };
          if (positionDone && dragOrigin !== null) {
            const origin = dragOrigin;
            dragOrigin = null;
            const past = [...state.past, origin];
            update.past =
              past.length > HISTORY_LIMIT
                ? past.slice(past.length - HISTORY_LIMIT)
                : past;
            update.future = [];
          } else if (removed) {
            Object.assign(update, pushHistory(state));
          }
          return update;
        });

        // Sync zone size from React Flow dimension changes (resize is fluid,
        // we deliberately don't push history for each pixel — only commit on
        // the final position-done event above).
        if (dimChanges.length) {
          set((state) => {
            const updated = state.nodes.map((n) => {
              if (!isZone(n)) return n;
              const change = dimChanges.find((c) => "id" in c && c.id === n.id);
              if (!change) return n;
              const w =
                (n.measured?.width ?? n.width) || n.data.zone.size.width;
              const h =
                (n.measured?.height ?? n.height) || n.data.zone.size.height;
              const nextZone: Zone = {
                ...n.data.zone,
                size: { width: w, height: h },
              };
              return { ...n, data: { ...n.data, zone: nextZone } };
            });
            return { nodes: updated };
          });
        }
      },
      applyEdgeChanges: (changes) => {
        const removed = changes.some((c) => c.type === "remove");
        set((state) => {
          const newEdges = applyEdgeChanges(changes, state.edges);
          const update: Partial<TopologyState> = { edges: newEdges };
          if (removed) {
            Object.assign(update, pushHistory(state));
          }
          return update;
        });
      },
      addNode: (type, position, preset) => {
        let createdId: string | null = null;
        set((state) => {
          const usedIps = new Set(
            state.nodes
              .filter((n): n is FlowNode => !isZone(n))
              .map((n) => n.data.topologyNode.config.ip),
          );
          const usedHostnames = new Set(
            state.nodes
              .filter((n): n is FlowNode => !isZone(n))
              .map((n) => n.data.topologyNode.config.hostname.toLowerCase()),
          );
          // Two nodes added from the palette used to land on the same spot. Step sideways, then down,
          // until the place is free.
          const taken = state.nodes
            .filter((n) => !isZone(n))
            .map((n) => n.position);
          const free = (pt: { x: number; y: number }): boolean =>
            !taken.some(
              (q) => Math.abs(q.x - pt.x) < 150 && Math.abs(q.y - pt.y) < 130,
            );
          let placed = { ...position };
          for (let i = 1; !free(placed) && i < 40; i += 1) {
            placed = {
              x: position.x + (i % 5) * 200,
              y: position.y + Math.floor(i / 5) * 170,
            };
          }
          const topNode = defaultNodeFor(
            type,
            placed,
            state.meta.network_cidr,
            usedIps,
            usedHostnames,
          );
          if (preset?.label) topNode.label = preset.label;
          if (preset?.roles) topNode.config.roles = [...preset.roles];
          createdId = topNode.id;

          // A node dropped inside a zone gets an address from that zone's subnet. A zone with no subnet
          // yet is given the next free block of the base network.
          let nodes = state.nodes;
          const zones = nodes.filter(isZone);
          const hit = smallestContaining(
            zones.map((z) => ({
              id: z.id,
              box: {
                x: z.position.x,
                y: z.position.y,
                width: z.data.zone.size.width,
                height: z.data.zone.size.height,
              },
            })),
            placed.x + NODE_W / 2,
            placed.y + NODE_H / 2,
          );
          if (hit) {
            const zone = zones.find((z) => z.id === hit.id)!;
            let cidr = zone.data.zone.cidr ?? null;
            if (!cidr) {
              const net =
                getWorkspaceDefaults()?.network_defaults ?? BUILTIN_NETWORK;
              cidr = allocateSubnet(
                state.meta.network_cidr,
                net.subnet_size,
                zones
                  .map((z) => z.data.zone.cidr)
                  .filter((c): c is string => !!c),
              );
              if (cidr) {
                nodes = nodes.map((n) =>
                  n.id === zone.id && isZone(n)
                    ? {
                        ...n,
                        data: { ...n.data, zone: { ...n.data.zone, cidr } },
                      }
                    : n,
                );
              }
            }
            const ip = cidr
              ? nextHostIn(
                  cidr,
                  usedIps as Set<string>,
                  getWorkspaceDefaults()?.network_defaults.first_host ?? 10,
                )
              : null;
            if (ip) topNode.config.ip = ip;
          }
          // With "generate strong passwords" on, each new node gets its own random password and no longer
          // follows the shared default.
          const strong =
            getWorkspaceDefaults()?.credential_defaults.generate_strong ===
            true;
          if (strong)
            topNode.config.credentials = {
              ...topNode.config.credentials,
              password: generateStrongPassword(),
            };
          const flow = toFlowNode(topNode);
          flow.data.credsFromDefault = !strong;
          return {
            ...pushHistory(state),
            nodes: [...nodes, flow],
          };
        });
        return createdId;
      },
      removeNode: (id) => {
        set((state) => ({
          ...pushHistory(state),
          nodes: state.nodes.filter((n) => n.id !== id),
          edges: state.edges.filter((e) => e.source !== id && e.target !== id),
          selectedNodeId:
            state.selectedNodeId === id ? null : state.selectedNodeId,
        }));
      },
      updateNodeConfig: (id, updater) => {
        set((state) => ({
          ...pushHistory(state),
          nodes: state.nodes.map((n) => {
            if (isZone(n) || n.id !== id) return n;
            const newTop = updater(n.data.topologyNode);
            const c0 = n.data.topologyNode.config.credentials;
            const c1 = newTop.config.credentials;
            const edited =
              c0.username !== c1.username || c0.password !== c1.password;
            return {
              ...n,
              type: newTop.type,
              data: {
                ...n.data,
                topologyNode: newTop,
                ...(edited ? { credsFromDefault: false } : {}),
              },
            };
          }),
        }));
      },
      applyLayout: (positions, zoneBoxes) => {
        const byId = new Map(positions.map((u) => [u.id, u.position]));
        const boxes = new Map(zoneBoxes.map((z) => [z.id, z.box]));
        set((state) => ({
          ...pushHistory(state),
          fitToken: state.fitToken + 1,
          nodes: orderZones(
            state.nodes.map((n): AnyFlowNode => {
              if (isZone(n)) {
                const b = boxes.get(n.id);
                if (!b) return n;
                const zone: Zone = {
                  ...n.data.zone,
                  position: { x: b.x, y: b.y },
                  size: { width: b.width, height: b.height },
                };
                return {
                  ...n,
                  position: zone.position,
                  width: b.width,
                  height: b.height,
                  style: { width: b.width, height: b.height },
                  data: { ...n.data, zone },
                };
              }
              const p = byId.get(n.id);
              if (!p) return n;
              return {
                ...n,
                position: p,
                data: {
                  ...n.data,
                  topologyNode: { ...n.data.topologyNode, position: p },
                },
              };
            }),
          ),
        }));
      },
      setNodePositions: (updates) => {
        if (updates.length === 0) return;
        const byId = new Map(updates.map((u) => [u.id, u.position]));
        set((state) => ({
          ...pushHistory(state),
          fitToken: state.fitToken + 1,
          nodes: state.nodes.map((n) => {
            const next = byId.get(n.id);
            if (!next) return n;
            if (isZone(n)) {
              return { ...n, position: next };
            }
            const top = n.data.topologyNode;
            return {
              ...n,
              position: next,
              data: { ...n.data, topologyNode: { ...top, position: next } },
            };
          }),
        }));
      },
      connect: (params, protocol, port) => {
        if (!params.source || !params.target) return undefined;
        const newEdge: TopologyEdge = {
          id: uid("e"),
          source: params.source,
          target: params.target,
          protocol,
          extra_protocols: [],
          port,
          label: protocol.toUpperCase(),
          attack_tags: [],
          bidirectional: false,
          dashed: false,
        };
        set((state) => ({
          ...pushHistory(state),
          edges: [...state.edges, toFlowEdge(newEdge)],
          selectedEdgeId: newEdge.id,
          selectedNodeId: null,
        }));
        return newEdge.id;
      },
      updateEdge: (id, updater) => {
        set((state) => ({
          ...pushHistory(state),
          edges: state.edges.map((e) => {
            if (e.id !== id || !e.data) return e;
            const next = updater(e.data.topologyEdge);
            return {
              ...e,
              label: next.label ?? protocolsLabel(next),
              data: { ...e.data, topologyEdge: next },
            };
          }),
        }));
      },
      duplicateNode: (id) => {
        let newId: string | null = null;
        set((state) => {
          const src = state.nodes.find(
            (n): n is FlowNode => !isZone(n) && n.id === id,
          );
          if (!src) return state;
          const nodes = state.nodes.filter((n): n is FlowNode => !isZone(n));
          const usedIps = new Set(
            nodes.map((n) => n.data.topologyNode.config.ip),
          );
          const usedHosts = new Set(
            nodes.map((n) => n.data.topologyNode.config.hostname.toLowerCase()),
          );
          const top = src.data.topologyNode;
          let hostname = top.config.hostname;
          let i = 1;
          while (usedHosts.has(hostname.toLowerCase())) {
            i += 1;
            hostname = `${top.config.hostname.replace(/\d+$/, "")}${i}`;
          }
          const copy: TopologyNode = {
            ...top,
            id: uid("n"),
            position: { x: src.position.x + 40, y: src.position.y + 40 },
            config: {
              ...top.config,
              hostname,
              ip: nextIp(state.meta.network_cidr, usedIps),
              cves: [...top.config.cves],
              packs: (top.config.packs ?? []).map((p) => ({ ...p, params: { ...(p.params ?? {}) } })),
              roles: [...top.config.roles],
            },
            attack_tags: top.attack_tags.map((t) => ({ ...t })),
          };
          newId = copy.id;
          return {
            ...pushHistory(state),
            nodes: [...state.nodes, toFlowNode(copy)],
            selectedNodeId: copy.id,
            selectedEdgeId: null,
          };
        });
        return newId;
      },
      importMachines: (planned) => {
        const made: string[] = [];
        set((state) => {
          const flow = state.nodes.filter((n): n is FlowNode => !isZone(n));
          const usedIps = new Set(flow.map((n) => n.data.topologyNode.config.ip));
          const usedHosts = new Set(flow.map((n) => n.data.topologyNode.config.hostname.toLowerCase()));
          const baseY = flow.length ? Math.max(...flow.map((n) => n.position.y)) + 180 : 0;
          const cols = Math.max(1, Math.ceil(Math.sqrt(planned.length)));
          const added = planned.map((p, i) => {
            const node = defaultNodeFor(p.type as NodeType, { x: (i % cols) * 220, y: baseY + Math.floor(i / cols) * 150 }, state.meta.network_cidr, usedIps, usedHosts);
            node.label = p.finalHost;
            node.config.hostname = p.finalHost;
            node.config.ip = p.finalIp;
            if (p.os) node.config.os = p.os as TopologyNode["config"]["os"];
            node.config.roles = [...p.roles];
            if (p.attach_packs !== false && p.packs?.length) {
              node.config.packs = p.packs.map((x) => ({ id: x.id, params: { ...x.params } }));
            }
            made.push(node.id);
            return toFlowNode(node);
          });
          return { ...pushHistory(state), nodes: [...state.nodes, ...added] };
        });
        return made;
      },
      stampNode: (id, names, layout, zoneId) => {
        const made: string[] = [];
        set((state) => {
          const src = state.nodes.find((n): n is FlowNode => !isZone(n) && n.id === id);
          if (!src || names.length === 0) return state;
          const usedIps = new Set(state.nodes.filter((n): n is FlowNode => !isZone(n)).map((n) => n.data.topologyNode.config.ip));
          const top = src.data.topologyNode;
          let nodes = state.nodes;
          const zoneNode = zoneId ? state.nodes.find((n): n is FlowZone => isZone(n) && n.id === zoneId) : undefined;
          let zoneCidr = zoneNode?.data.zone.cidr ?? null;
          if (zoneNode && !zoneCidr) {
            const net = getWorkspaceDefaults()?.network_defaults ?? BUILTIN_NETWORK;
            zoneCidr = allocateSubnet(
              state.meta.network_cidr,
              net.subnet_size,
              state.nodes.filter(isZone).map((z) => z.data.zone.cidr).filter((c): c is string => !!c),
            );
            if (zoneCidr) {
              const cidr = zoneCidr;
              nodes = nodes.map((n) => (n.id === zoneNode.id && isZone(n) ? { ...n, data: { ...n.data, zone: { ...n.data.zone, cidr } } } : n));
            }
          }
          const origin = zoneNode
            ? stampOrigin(layout, { x: zoneNode.position.x, y: zoneNode.position.y, width: zoneNode.data.zone.size.width, height: zoneNode.data.zone.size.height })
            : src.position;
          const copies = names.map((hostname, i) => {
            const ip =
              (zoneCidr ? nextHostIn(zoneCidr, usedIps, getWorkspaceDefaults()?.network_defaults.first_host ?? 10) : null) ??
              nextIp(state.meta.network_cidr, usedIps);
            usedIps.add(ip);
            const copy: TopologyNode = {
              ...top,
              id: uid("n"),
              position: stampPosition(layout, i, names.length, origin.x, origin.y),
              config: {
                ...top.config,
                hostname,
                ip,
                cves: [...top.config.cves],
                packs: (top.config.packs ?? []).map((p) => ({ ...p, params: { ...(p.params ?? {}) } })),
                roles: [...top.config.roles],
              },
              attack_tags: top.attack_tags.map((t) => ({ ...t })),
            };
            made.push(copy.id);
            return toFlowNode(copy);
          });
          return { ...pushHistory(state), nodes: [...nodes, ...copies], selectedNodeId: made[0] ?? null, selectedEdgeId: null };
        });
        return made;
      },
      pasteMachines: (clip, items) => {
        const made: string[] = [];
        set((state) => {
          if (items.length === 0) return state;
          const idMap = new Map<string, string>();
          const copies = items.flatMap((it) => {
            const top = clip.nodes.find((n) => n.id === it.sourceId);
            if (!top) return [];
            const copy: TopologyNode = {
              ...top,
              id: uid("n"),
              position: { x: top.position.x + 60, y: top.position.y + 60 },
              config: {
                ...top.config,
                hostname: it.hostname,
                ip: it.ip,
                cves: [...top.config.cves],
                packs: (top.config.packs ?? []).map((p) => ({ ...p, params: { ...(p.params ?? {}) } })),
                roles: [...top.config.roles],
              },
              attack_tags: top.attack_tags.map((t) => ({ ...t })),
            };
            idMap.set(top.id, copy.id);
            made.push(copy.id);
            return [toFlowNode(copy)];
          });
          const links = clip.edges.flatMap((e) => {
            const source = idMap.get(e.source);
            const target = idMap.get(e.target);
            return source && target ? [toFlowEdge({ ...e, id: uid("e"), source, target })] : [];
          });
          return {
            ...pushHistory(state),
            nodes: [...state.nodes, ...copies],
            edges: [...state.edges, ...links],
            selectedNodeId: made[0] ?? null,
            selectedEdgeId: null,
          };
        });
        return made;
      },
      removeEdge: (id) => {
        set((state) => ({
          ...pushHistory(state),
          edges: state.edges.filter((e) => e.id !== id),
          selectedEdgeId:
            state.selectedEdgeId === id ? null : state.selectedEdgeId,
        }));
      },
      setSelectedNode: (id) =>
        set({ selectedNodeId: id, selectedEdgeId: null }),
      setSelectedEdge: (id) =>
        set({ selectedEdgeId: id, selectedNodeId: null }),
      setValidationIssues: (issues) => set({ validationIssues: issues }),
      setMeta: (meta) => {
        // Meta updates (lab name input, etc.) fire on every keystroke; pushing
        // history each time floods undo. Skip history here.
        set((state) => ({
          meta: { ...state.meta, ...meta },
        }));
      },
      loadTopology: (topology) => {
        const flowNodes: AnyFlowNode[] = orderZones([
          ...(topology.zones ?? []).map(toFlowZone),
          ...topology.nodes.map(toFlowNode),
        ]);
        set((state) => ({
          nodes: flowNodes,
          edges: topology.edges.map(toFlowEdge),
          meta: {
            id: topology.id,
            name: topology.name,
            description: topology.description,
            network_cidr: topology.network_cidr,
            provider: topology.provider,
            enforce_edges: topology.enforce_edges ?? false,
            siem: topology.siem ?? null,
            dns: topology.dns,
            story: topology.story ?? null,
          },
          selectedNodeId: null,
          selectedEdgeId: null,
          validationIssues: [],
          past: [],
          future: [],
          fitToken: state.fitToken + 1,
        }));
      },
      reset: () => {
        set({
          nodes: [],
          edges: [],
          meta: defaultMeta(),
          selectedNodeId: null,
          selectedEdgeId: null,
          validationIssues: [],
          past: [],
          future: [],
        });
      },
      toTopology: () => {
        const { nodes, edges, meta } = get();
        const topologyNodes: TopologyNode[] = [];
        const zones: Zone[] = [];
        for (const n of nodes) {
          if (isZone(n)) {
            zones.push({
              ...n.data.zone,
              position: { x: n.position.x, y: n.position.y },
              size: n.data.zone.size,
            });
          } else {
            topologyNodes.push({
              ...n.data.topologyNode,
              position: { x: n.position.x, y: n.position.y },
            });
          }
        }
        return {
          id: meta.id,
          name: meta.name,
          description: meta.description,
          network_cidr: meta.network_cidr,
          provider: meta.provider,
          enforce_edges: meta.enforce_edges ?? false,
          siem: meta.siem ?? null,
          dns: meta.dns ?? { zones: [], records: [], point_all_at_lab_dns: true },
          version: "1.0" as const,
          nodes: topologyNodes,
          edges: edges.map((e) => e.data!.topologyEdge),
          zones,
          story: meta.story ?? null,
        };
      },

      addZone: (shape, position) => {
        const zone: Zone = {
          id: uid("z"),
          label:
            shape === "triangle"
              ? "Triangle"
              : shape === "ellipse"
                ? "Cluster"
                : "Zone",
          shape,
          position,
          size: { width: 320, height: 220 },
          color: ZONE_PALETTE[shape],
          opacity: 0.15,
          separate_network: false,
        };
        set((state) => ({
          ...pushHistory(state),
          nodes: orderZones([toFlowZone(zone), ...state.nodes]),
        }));
      },
      updateZone: (id, updater) => {
        set((state) => ({
          ...pushHistory(state),
          nodes: orderZones(
            state.nodes.map((n) => {
              if (!isZone(n) || n.id !== id) return n;
              const next = updater(n.data.zone);
              return {
                ...n,
                style: { width: next.size.width, height: next.size.height },
                width: next.size.width,
                height: next.size.height,
                zIndex: -1,
                data: { ...n.data, zone: next },
              };
            }),
          ),
        }));
      },
      removeZone: (id) => {
        set((state) => ({
          ...pushHistory(state),
          nodes: state.nodes.filter((n) => n.id !== id),
        }));
      },

      undo: () => {
        set((state) => {
          if (state.past.length === 0) return state;
          const previous = state.past[state.past.length - 1];
          if (!previous) return state;
          // If the currently-selected node no longer exists in the restored
          // state, drop the selection so the right-side panel doesn't show
          // stale content.
          const selectedStillExists = previous.nodes.some(
            (n) => n.id === state.selectedNodeId,
          );
          return {
            nodes: previous.nodes,
            edges: previous.edges,
            meta: previous.meta,
            past: state.past.slice(0, -1),
            future: [...state.future, snapshot(state)],
            selectedNodeId: selectedStillExists ? state.selectedNodeId : null,
          };
        });
      },
      redo: () => {
        set((state) => {
          if (state.future.length === 0) return state;
          const next = state.future[state.future.length - 1];
          if (!next) return state;
          const selectedStillExists = next.nodes.some(
            (n) => n.id === state.selectedNodeId,
          );
          return {
            nodes: next.nodes,
            edges: next.edges,
            meta: next.meta,
            future: state.future.slice(0, -1),
            past: [...state.past, snapshot(state)],
            selectedNodeId: selectedStillExists ? state.selectedNodeId : null,
          };
        });
      },
      canUndo: () => get().past.length > 0,
      canRedo: () => get().future.length > 0,
    }),
    {
      name: "labforge.canvas.v1",
      version: 1,
      // IndexedDB would be nicer for large topologies; localStorage is
      // synchronous and matches what users expect for ~tens of KB of
      // canvas state. Swap to ``createJSONStorage(() => indexedDB...)``
      // once we add an adapter.
      storage: createJSONStorage(() =>
        typeof window === "undefined"
          ? {
              getItem: () => null,
              setItem: () => {},
              removeItem: () => {},
            }
          : {
              getItem: (k) => window.localStorage.getItem(k),
              removeItem: (k) => window.localStorage.removeItem(k),
              setItem: (k, v) => {
                window.localStorage.setItem(k, v);
                scheduleBrowserMark();
              },
            },
      ),
      // Persist only the user-meaningful slice; reset transient pieces.
      partialize: (state): PersistedSlice => ({
        nodes: state.nodes,
        edges: state.edges,
        meta: state.meta,
      }),
      merge: (persisted, current) => {
        if (!persisted || typeof persisted !== "object") return current;
        const p = persisted as Partial<PersistedSlice>;
        // A copy saved before a field existed lacks it: fill the defaults the schema would.
        const nodes = (p.nodes ?? current.nodes).map((n): AnyFlowNode => {
          if (isZone(n)) {
            return n.data.zone.separate_network === undefined
              ? { ...n, data: { ...n.data, zone: { ...n.data.zone, separate_network: false } } }
              : n;
          }
          const c = n.data.topologyNode.config;
          if (c.interfaces && c.ip_auto !== undefined && c.start_after) return n;
          return {
            ...n,
            data: { ...n.data, topologyNode: { ...n.data.topologyNode, config: { ...c, interfaces: c.interfaces ?? [], ip_auto: c.ip_auto ?? false, start_after: c.start_after ?? [], start_wait: c.start_wait ?? "up", start_delay_seconds: c.start_delay_seconds ?? 30 } } },
          };
        });
        return {
          ...current,
          nodes,
          edges: p.edges ?? current.edges,
          meta: p.meta ?? current.meta,
        };
      },
    },
  ),
);

/* ------------------------------------------------------------------ save state */

export type SaveState = "empty" | "unsaved" | "browser" | "server";

let browserMarkTimer: ReturnType<typeof setTimeout> | undefined;

/** After localStorage accepted a write, flip unsaved to browser (short debounce so the state is visible). */
function scheduleBrowserMark(): void {
  if (typeof window === "undefined") return;
  clearTimeout(browserMarkTimer);
  browserMarkTimer = setTimeout(() => {
    const { revision, browserRevision } = useTopologyStore.getState();
    if (browserRevision !== revision)
      useTopologyStore.setState({ browserRevision: revision });
  }, 400);
}

function contentSignature(s: TopologyState): string {
  // Position, data and meta only. React Flow's measured sizes and selection must not count as edits.
  return JSON.stringify([
    s.nodes.map((n) => [n.id, n.position.x, n.position.y, n.data]),
    s.edges.map((e) => [e.id, e.source, e.target, e.data]),
    s.meta,
  ]);
}

/** Signature of the canvas content as saved to the server, kept so a reload can tell whether the copy is still current. */
const SERVER_SAVE_KEY = "labforge.server-saved.v1";

function rememberServerSave(signature: string, at: number): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      SERVER_SAVE_KEY,
      JSON.stringify({ signature, at }),
    );
  } catch {
    /* storage full or blocked: the chip just says "Saved in browser" after a reload */
  }
}

/** Current canvas content signature, taken before an async save so edits made during it are not claimed as saved. */
export function currentContentSignature(): string {
  return contentSignature(useTopologyStore.getState());
}

function restoreServerSave(): void {
  if (typeof window === "undefined") return;
  try {
    const raw = window.localStorage.getItem(SERVER_SAVE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw) as { signature?: string; at?: number };
    const state = useTopologyStore.getState();
    if (saved.signature && saved.signature === contentSignature(state)) {
      useTopologyStore.setState({
        serverRevision: state.revision,
        serverSavedAt: typeof saved.at === "number" ? saved.at : Date.now(),
      });
    }
  } catch {
    /* ignore a corrupt record */
  }
}

if (typeof window !== "undefined") {
  if (useTopologyStore.persist.hasHydrated()) restoreServerSave();
  else useTopologyStore.persist.onFinishHydration(restoreServerSave);
}

let lastSignature: string | null = null;
useTopologyStore.subscribe((state, prev) => {
  if (
    state.nodes === prev.nodes &&
    state.edges === prev.edges &&
    state.meta === prev.meta
  )
    return;
  const sig = contentSignature(state);
  if (lastSignature === null) {
    lastSignature = contentSignature(prev);
  }
  if (sig === lastSignature) return;
  lastSignature = sig;
  useTopologyStore.setState({ revision: state.revision + 1 });
});

export function selectSaveState(
  s: Pick<
    TopologyState,
    "nodes" | "revision" | "browserRevision" | "serverRevision"
  >,
): SaveState {
  if (s.nodes.length === 0) return "empty";
  if (s.serverRevision === s.revision) return "server";
  if (s.browserRevision === s.revision) return "browser";
  return "unsaved";
}

export const useTopologySelectors = {
  useNodes: () => useTopologyStore(useShallow((s) => s.nodes)),
  useEdges: () => useTopologyStore(useShallow((s) => s.edges)),
  useMeta: () => useTopologyStore(useShallow((s) => s.meta)),
};

export function findIssuesForNode(
  issues: ValidationIssue[],
  nodeId: string,
): ValidationIssue[] {
  return issues.filter((i) => i.node_id === nodeId);
}

export { isZone };

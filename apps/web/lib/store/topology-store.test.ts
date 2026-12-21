import { beforeEach, describe, expect, it } from "vitest";

import { setWorkspaceDefaults } from "@/lib/settings/defaults";

import {
  isZone,
  selectSaveState,
  useTopologyStore,
  type FlowNode,
} from "./topology-store";

const pos = (id: string) =>
  useTopologyStore.getState().nodes.find((n) => n.id === id)!.position;

describe("undo and redo", () => {
  beforeEach(() => {
    useTopologyStore.getState().reset();
    useTopologyStore.getState().addNode("server", { x: 0, y: 0 });
  });

  it("undoes a whole drag back to where it started", () => {
    const { applyNodeChanges } = useTopologyStore.getState();
    const id = useTopologyStore.getState().nodes[0]!.id;
    const start = { ...pos(id) };

    // React Flow sends one change per mouse move while dragging, then one with dragging=false.
    for (const x of [10, 30, 60]) {
      applyNodeChanges([
        { type: "position", id, position: { x, y: x }, dragging: true },
      ]);
    }
    applyNodeChanges([
      { type: "position", id, position: { x: 60, y: 60 }, dragging: false },
    ]);
    expect(pos(id)).toEqual({ x: 60, y: 60 });

    useTopologyStore.getState().undo();
    expect(pos(id)).toEqual(start);

    useTopologyStore.getState().redo();
    expect(pos(id)).toEqual({ x: 60, y: 60 });
  });

  it("records one history step per drag, not one per mouse move", () => {
    const { applyNodeChanges } = useTopologyStore.getState();
    const id = useTopologyStore.getState().nodes[0]!.id;
    const before = useTopologyStore.getState().past.length;
    for (const x of [5, 10, 15, 20]) {
      applyNodeChanges([
        { type: "position", id, position: { x, y: 0 }, dragging: true },
      ]);
    }
    applyNodeChanges([
      { type: "position", id, position: { x: 20, y: 0 }, dragging: false },
    ]);
    expect(useTopologyStore.getState().past.length).toBe(before + 1);
  });
});

describe("adding nodes", () => {
  it("does not stack a second node on top of the first", () => {
    useTopologyStore.getState().reset();
    useTopologyStore.getState().addNode("workstation", { x: 100, y: 100 });
    useTopologyStore.getState().addNode("attacker", { x: 100, y: 100 });
    const [a, b] = useTopologyStore.getState().nodes.map((n) => n.position);
    expect(Math.abs(a!.x - b!.x) >= 150 || Math.abs(a!.y - b!.y) >= 130).toBe(
      true,
    );
  });
});

describe("save state", () => {
  beforeEach(() => {
    useTopologyStore.getState().reset();
  });

  it("is empty on a blank canvas and unsaved after an edit", () => {
    expect(selectSaveState(useTopologyStore.getState())).toBe("empty");
    useTopologyStore.getState().addNode("server", { x: 0, y: 0 });
    expect(selectSaveState(useTopologyStore.getState())).toBe("unsaved");
  });

  it("becomes server when saved at the current revision, and unsaved again after an edit", () => {
    useTopologyStore.getState().addNode("server", { x: 0, y: 0 });
    const { revision } = useTopologyStore.getState();
    useTopologyStore.getState().markServerSaved(revision);
    expect(selectSaveState(useTopologyStore.getState())).toBe("server");
    useTopologyStore.getState().addNode("router", { x: 400, y: 0 });
    expect(selectSaveState(useTopologyStore.getState())).toBe("unsaved");
  });

  it("does not count selection as an edit", () => {
    useTopologyStore.getState().addNode("server", { x: 0, y: 0 });
    const id = useTopologyStore.getState().nodes[0]!.id;
    const before = useTopologyStore.getState().revision;
    useTopologyStore.getState().setSelectedNode(id);
    expect(useTopologyStore.getState().revision).toBe(before);
  });
});

describe("defaults, zones and edges", () => {
  beforeEach(() => {
    setWorkspaceDefaults(null);
    useTopologyStore.getState().reset();
  });

  it("gives a new node the shipped login and marks it as a default", () => {
    useTopologyStore.getState().addNode("attacker", { x: 0, y: 0 });
    const n = useTopologyStore.getState().nodes[0] as FlowNode;
    expect(n.data.topologyNode.config.credentials).toEqual({
      username: "kali",
      password: "kali",
    });
    expect(n.data.credsFromDefault).toBe(true);
  });

  it("follows a changed default until the user edits the login", () => {
    const s = useTopologyStore.getState();
    s.addNode("server", { x: 0, y: 0 });
    s.addNode("server", { x: 400, y: 0 });
    const [a, b] = useTopologyStore.getState().nodes as FlowNode[];
    useTopologyStore
      .getState()
      .updateNodeConfig(b!.id, (t) => ({
        ...t,
        config: {
          ...t.config,
          credentials: { username: "me", password: "mine" },
        },
      }));
    setWorkspaceDefaults({
      network_defaults: {
        provider: "docker",
        cidr: "192.168.56.0/24",
        gateway: "192.168.56.1",
        dns: [],
        subnet_size: 24,
        first_host: 10,
      },
      credential_defaults: {
        fallback: { username: "lab", password: "lab" },
        by_type: {},
        generate_strong: false,
      },
      builtin_by_type: {},
      builtin_fallback: { username: "vagrant", password: "vagrant" },
    });
    useTopologyStore.getState().refreshDefaultCreds();
    const after = useTopologyStore.getState().nodes as FlowNode[];
    expect(
      after.find((n) => n.id === a!.id)!.data.topologyNode.config.credentials
        .username,
    ).toBe("lab");
    expect(
      after.find((n) => n.id === b!.id)!.data.topologyNode.config.credentials
        .username,
    ).toBe("me");
  });

  it("gives each new node its own password when generating strong ones, and keeps it on later default changes", () => {
    const base = {
      network_defaults: {
        provider: "docker" as const,
        cidr: "192.168.56.0/24",
        gateway: "192.168.56.1",
        dns: [],
        subnet_size: 24,
        first_host: 10,
      },
      builtin_by_type: {},
      builtin_fallback: { username: "vagrant", password: "vagrant" },
    };
    setWorkspaceDefaults({
      ...base,
      credential_defaults: {
        fallback: { username: "vagrant", password: "vagrant" },
        by_type: {},
        generate_strong: true,
      },
    });
    const s = useTopologyStore.getState();
    s.addNode("server", { x: 0, y: 0 });
    s.addNode("server", { x: 400, y: 0 });
    const [a, b] = useTopologyStore.getState().nodes as FlowNode[];
    const pa = a!.data.topologyNode.config.credentials.password;
    const pb = b!.data.topologyNode.config.credentials.password;
    expect(pa).not.toBe("vagrant");
    expect(pa).not.toBe(pb);
    expect(pa).toMatch(/^[^"'`$;\\\r\n]+$/);
    expect(a!.data.credsFromDefault).toBe(false);
    expect(a!.data.topologyNode.config.credentials.username).toBe("vagrant");
    setWorkspaceDefaults({
      ...base,
      credential_defaults: {
        fallback: { username: "lab", password: "lab" },
        by_type: {},
        generate_strong: true,
      },
    });
    useTopologyStore.getState().refreshDefaultCreds();
    const after = useTopologyStore.getState().nodes as FlowNode[];
    expect(
      after.find((n) => n.id === a!.id)!.data.topologyNode.config.credentials
        .password,
    ).toBe(pa);
  });

  it("allocates a subnet for a zone and addresses nodes inside it", () => {
    const s = useTopologyStore.getState();
    s.addZone("rectangle", { x: 0, y: 0 });
    s.addNode("server", { x: 40, y: 40 });
    s.addNode("server", { x: 1000, y: 1000 });
    const nodes = useTopologyStore.getState().nodes;
    const zone = nodes.find(isZone)!;
    expect(zone.data.zone.cidr).toBe("192.168.56.0/24");
    const inside = nodes.find(
      (n) => !isZone(n) && n.position.x === 40,
    ) as FlowNode;
    expect(inside.data.topologyNode.config.ip).toBe("192.168.56.10");
  });

  it("duplicates a node with a fresh id, host name and address, and edits an edge", () => {
    const s = useTopologyStore.getState();
    s.addNode("server", { x: 0, y: 0 });
    s.addNode("router", { x: 400, y: 0 });
    const [a, b] = useTopologyStore.getState().nodes as FlowNode[];
    const copyId = useTopologyStore.getState().duplicateNode(a!.id);
    const copy = useTopologyStore
      .getState()
      .nodes.find((n) => n.id === copyId) as FlowNode;
    expect(copy.data.topologyNode.config.hostname).not.toBe(
      a!.data.topologyNode.config.hostname,
    );
    expect(copy.data.topologyNode.config.ip).not.toBe(
      a!.data.topologyNode.config.ip,
    );

    const edgeId = useTopologyStore
      .getState()
      .connect(
        {
          source: a!.id,
          target: b!.id,
          sourceHandle: null,
          targetHandle: null,
        },
        "https",
        443,
      )!;
    useTopologyStore
      .getState()
      .updateEdge(edgeId, (e) => ({ ...e, rule: "deny", dashed: true }));
    const e = useTopologyStore.getState().edges.find((x) => x.id === edgeId)!;
    expect(e.data!.topologyEdge.rule).toBe("deny");
    expect(useTopologyStore.getState().selectedEdgeId).toBe(edgeId);
  });
});

describe("stamp into a zone", () => {
  it("puts copies inside the zone, from its subnet, as one undo step", () => {
    useTopologyStore.getState().reset();
    const s = useTopologyStore.getState();
    s.addZone("rectangle", { x: 1000, y: 1000 });
    const zone = useTopologyStore.getState().nodes.find(isZone)!;
    s.addNode("server", { x: 0, y: 0 });
    const src = useTopologyStore.getState().nodes.find((n) => !isZone(n))!;
    const before = useTopologyStore.getState().nodes.length;
    const made = useTopologyStore.getState().stampNode(src.id, ["ws01", "ws02"], "row", zone.id);
    const st = useTopologyStore.getState();
    expect(made).toHaveLength(2);
    const z = st.nodes.find(isZone)!;
    expect(z.data.zone.cidr).toBeTruthy();
    const prefix = z.data.zone.cidr!.split(".").slice(0, 3).join(".") + ".";
    for (const id of made) {
      const n = st.nodes.find((x) => x.id === id) as FlowNode;
      expect(n.data.topologyNode.config.ip.startsWith(prefix)).toBe(true);
      expect(n.position.x).toBeGreaterThanOrEqual(z.position.x);
      expect(n.position.x).toBeLessThanOrEqual(z.position.x + z.data.zone.size.width);
      expect(n.position.y).toBeGreaterThanOrEqual(z.position.y);
      expect(n.position.y).toBeLessThanOrEqual(z.position.y + z.data.zone.size.height);
    }
    expect(st.nodes.length).toBe(before + 2);
    st.undo();
    expect(useTopologyStore.getState().nodes.length).toBe(before);
  });
});

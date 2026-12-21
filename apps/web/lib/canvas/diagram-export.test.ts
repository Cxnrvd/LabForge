import { describe, expect, it } from "vitest";

import { DEFAULT_DIAGRAM, bounds, diagramDrawio, diagramFileName, diagramSvg, type Scene } from "@/lib/canvas/diagram-export";

const scene: Scene = {
  machines: [
    { id: "a", x: 0, y: 0, hostname: "dc01", ip: "10.10.0.10", roles: ["AD-Domain-Services"] },
    { id: "b", x: 300, y: 100, hostname: "ws<01>", ip: "10.10.0.30", roles: [] },
  ],
  links: [{ source: "a", target: "b", label: "smb" }],
  zones: [{ x: -20, y: -30, width: 600, height: 300, label: "Corporate", color: "#22d3ee" }],
};

describe("diagramSvg", () => {
  it("draws every machine, link and zone, and escapes text", () => {
    const svg = diagramSvg(scene, DEFAULT_DIAGRAM);
    expect(svg).toContain("dc01");
    expect(svg).toContain("ws&lt;01&gt;");
    expect(svg).toContain("<line");
    expect(svg).toContain("Corporate");
    expect(svg).toContain("smb");
  });
  it("leaves zones out when asked", () => {
    expect(diagramSvg(scene, { ...DEFAULT_DIAGRAM, zones: false })).not.toContain("Corporate");
  });
  it("shows only the chosen labels", () => {
    const svg = diagramSvg(scene, { ...DEFAULT_DIAGRAM, labels: ["roles"] });
    expect(svg).toContain("AD-Domain-Services");
    expect(svg).not.toContain("10.10.0.10");
  });
  it("has no background when transparent, and a dark one for the dark theme", () => {
    expect(diagramSvg(scene, { ...DEFAULT_DIAGRAM, theme: "transparent" })).not.toContain('fill="#ffffff"');
    expect(diagramSvg(scene, { ...DEFAULT_DIAGRAM, theme: "dark" })).toContain("#18181b");
  });
  it("copes with an empty lab", () => {
    const empty: Scene = { machines: [], links: [], zones: [] };
    expect(bounds(empty, DEFAULT_DIAGRAM).width).toBeGreaterThan(0);
    expect(diagramSvg(empty, DEFAULT_DIAGRAM)).toContain("<svg");
  });
});

describe("diagramDrawio", () => {
  it("makes one vertex per machine and one edge per link", () => {
    const xml = diagramDrawio(scene, DEFAULT_DIAGRAM);
    expect(xml.match(/vertex="1"/g)).toHaveLength(3);
    expect(xml.match(/edge="1"/g)).toHaveLength(1);
    expect(xml).toContain("ws&lt;01&gt;");
  });
});

describe("diagramFileName", () => {
  it("builds a plain file name", () => {
    expect(diagramFileName("Acme IR lab", "png")).toBe("acme-ir-lab.png");
    expect(diagramFileName("  ", "drawio")).toBe("lab.drawio");
  });
});

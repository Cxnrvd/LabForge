/** Export the lab as a diagram: SVG, PNG or draw.io. Built from the lab itself, not from the screen. */

export type DiagramFormat = "png" | "svg" | "drawio";
export type DiagramTheme = "light" | "dark" | "transparent";
export type DiagramLabel = "hostname" | "ip" | "roles";

export interface DiagramOptions {
  format: DiagramFormat;
  theme: DiagramTheme;
  /** 1 or 2. Only the PNG uses it. */
  scale: 1 | 2;
  zones: boolean;
  labels: DiagramLabel[];
}

export interface Scene {
  machines: { id: string; x: number; y: number; hostname: string; ip: string; roles: string[] }[];
  links: { source: string; target: string; label?: string }[];
  zones: { x: number; y: number; width: number; height: number; label: string; color: string }[];
}

export const DEFAULT_DIAGRAM: DiagramOptions = { format: "png", theme: "light", scale: 1, zones: true, labels: ["hostname", "ip"] };

const W = 168;
const PAD = 40;
const LINE = 16;

const COLORS = {
  light: { bg: "#ffffff", box: "#f4f4f5", line: "#a1a1aa", text: "#18181b", dim: "#52525b" },
  dark: { bg: "#18181b", box: "#27272a", line: "#71717a", text: "#fafafa", dim: "#a1a1aa" },
};

export function esc(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function lines(m: Scene["machines"][number], labels: DiagramLabel[]): string[] {
  const out: string[] = [];
  if (labels.includes("hostname")) out.push(m.hostname);
  if (labels.includes("ip")) out.push(m.ip);
  if (labels.includes("roles") && m.roles.length) out.push(m.roles.slice(0, 3).join(", "));
  return out.length ? out : [""];
}

function boxHeight(m: Scene["machines"][number], labels: DiagramLabel[]): number {
  return 20 + lines(m, labels).length * LINE;
}

/** Where the picture starts and how big it is, with a margin. */
export function bounds(scene: Scene, opts: DiagramOptions): { x: number; y: number; width: number; height: number } {
  const xs: number[] = [];
  const ys: number[] = [];
  for (const m of scene.machines) {
    xs.push(m.x, m.x + W);
    ys.push(m.y, m.y + boxHeight(m, opts.labels));
  }
  if (opts.zones) {
    for (const z of scene.zones) {
      xs.push(z.x, z.x + z.width);
      ys.push(z.y, z.y + z.height);
    }
  }
  if (xs.length === 0) return { x: 0, y: 0, width: 2 * PAD, height: 2 * PAD };
  const x = Math.min(...xs) - PAD;
  const y = Math.min(...ys) - PAD;
  return { x, y, width: Math.max(...xs) + PAD - x, height: Math.max(...ys) + PAD - y };
}

export function diagramSvg(scene: Scene, opts: DiagramOptions): string {
  const c = COLORS[opts.theme === "dark" ? "dark" : "light"];
  const b = bounds(scene, opts);
  const byId = new Map(scene.machines.map((m) => [m.id, m]));
  const parts: string[] = [];
  if (opts.theme !== "transparent") parts.push(`<rect x="${b.x}" y="${b.y}" width="${b.width}" height="${b.height}" fill="${c.bg}"/>`);
  if (opts.zones) {
    for (const z of scene.zones) {
      parts.push(`<rect x="${z.x}" y="${z.y}" width="${z.width}" height="${z.height}" rx="10" fill="${esc(z.color)}" fill-opacity="0.12" stroke="${esc(z.color)}" stroke-dasharray="6 4"/>`);
      if (z.label) parts.push(`<text x="${z.x + 12}" y="${z.y + 20}" font-size="12" fill="${c.dim}">${esc(z.label)}</text>`);
    }
  }
  for (const l of scene.links) {
    const a = byId.get(l.source);
    const t = byId.get(l.target);
    if (!a || !t) continue;
    const x1 = a.x + W / 2, y1 = a.y + boxHeight(a, opts.labels) / 2;
    const x2 = t.x + W / 2, y2 = t.y + boxHeight(t, opts.labels) / 2;
    parts.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c.line}" stroke-width="1.5"/>`);
    if (l.label) parts.push(`<text x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 4}" font-size="10" text-anchor="middle" fill="${c.dim}">${esc(l.label)}</text>`);
  }
  for (const m of scene.machines) {
    const rows = lines(m, opts.labels);
    parts.push(`<rect x="${m.x}" y="${m.y}" width="${W}" height="${boxHeight(m, opts.labels)}" rx="8" fill="${c.box}" stroke="${c.line}"/>`);
    rows.forEach((r, i) => {
      const mono = i > 0 && opts.labels.includes("ip") && r === m.ip;
      parts.push(`<text x="${m.x + W / 2}" y="${m.y + 22 + i * LINE}" font-size="${i === 0 ? 13 : 11}" font-weight="${i === 0 ? 600 : 400}" text-anchor="middle" fill="${i === 0 ? c.text : c.dim}"${mono ? ' font-family="monospace"' : ""}>${esc(r)}</text>`);
    });
  }
  return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="${b.x} ${b.y} ${b.width} ${b.height}" width="${b.width}" height="${b.height}" font-family="system-ui, sans-serif">${parts.join("")}</svg>`;
}

/** A draw.io file: one box per machine and one line per link, so it can be edited there. */
export function diagramDrawio(scene: Scene, opts: DiagramOptions): string {
  const cells: string[] = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>'];
  let n = 2;
  if (opts.zones) {
    for (const z of scene.zones) {
      cells.push(`<mxCell id="z${n++}" value="${esc(z.label)}" style="rounded=1;dashed=1;fillColor=none;strokeColor=${esc(z.color)};verticalAlign=top;align=left;spacingLeft=8;" vertex="1" parent="1"><mxGeometry x="${z.x}" y="${z.y}" width="${z.width}" height="${z.height}" as="geometry"/></mxCell>`);
    }
  }
  const ids = new Map<string, string>();
  for (const m of scene.machines) {
    const id = `m${n++}`;
    ids.set(m.id, id);
    const text = lines(m, opts.labels).map(esc).join("&#xa;");
    cells.push(`<mxCell id="${id}" value="${text}" style="rounded=1;whiteSpace=wrap;html=0;" vertex="1" parent="1"><mxGeometry x="${m.x}" y="${m.y}" width="${W}" height="${boxHeight(m, opts.labels)}" as="geometry"/></mxCell>`);
  }
  for (const l of scene.links) {
    const a = ids.get(l.source);
    const t = ids.get(l.target);
    if (!a || !t) continue;
    cells.push(`<mxCell id="e${n++}" value="${esc(l.label ?? "")}" style="endArrow=none;" edge="1" parent="1" source="${a}" target="${t}"><mxGeometry relative="1" as="geometry"/></mxCell>`);
  }
  return `<?xml version="1.0" encoding="UTF-8"?>\n<mxfile><diagram name="Lab"><mxGraphModel><root>${cells.join("")}</root></mxGraphModel></diagram></mxfile>`;
}

/** A file name from the lab name: "Acme IR lab" -> "acme-ir-lab". */
export function diagramFileName(labName: string, format: DiagramFormat): string {
  const stem = labName.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "lab";
  return `${stem}.${format === "drawio" ? "drawio" : format}`;
}

/** Draw the SVG onto a canvas and return a PNG. Browser only. */
export async function svgToPng(svg: string, scale: 1 | 2): Promise<Blob> {
  const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("The picture could not be drawn."));
      img.src = url;
    });
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("The picture could not be drawn.");
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("The picture could not be saved."))), "image/png"));
  } finally {
    URL.revokeObjectURL(url);
  }
}

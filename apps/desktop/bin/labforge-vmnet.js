#!/usr/bin/env node
// `labforge-vmnet check`: Windows-only, read-only. Parses VMware Workstation's own
// network config files to tell you which vmnets exist, what subnets they cover, and
// whether your LabForge lab subnets would fit into them without triggering the admin
// prompt that creating a new vmnetN would cause.
//
// Why: the Virtual Network Editor (vmnetcfg.exe) and vagrant-vmware-utility both ask
// for UAC the moment a lab subnet does not match an existing vmnet. If every lab
// lives inside vmnet1 (hostonly) or vmnet8 (NAT), no new network gets created and
// nothing elevates. This tool reports whether that is already the case.
//
// Zero elevation. Zero writes. Nothing to install.

"use strict";

const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

function usage(code = 0) {
  process.stdout.write([
    "labforge-vmnet check  - report the local VMware vmnet layout",
    "labforge-vmnet plan   - preview the subnet remap a template would use",
    "",
    "Usage:",
    "  labforge-vmnet check",
    "  labforge-vmnet check --cidr 10.80.30.0/24 [--cidr 10.81.30.0/24]",
    "  labforge-vmnet plan  --topology <path.json> [--map CIDR=vmnet] [--json]",
    "",
    "Options:",
    "  --cidr <subnet>      Check that this /N subnet fits inside an existing vmnet;",
    "                       repeatable, so you can test every lab at once",
    "  --topology <path>    For plan: the topology JSON (a template file or exported lab)",
    "  --map CIDR=vmnet     For plan: pin this template CIDR to a specific vmnet;",
    "                       repeatable, bypasses the auto-picker for that leg",
    "  --api-base <url>     For plan: the LabForge API, default http://127.0.0.1:8100",
    "  --json               Machine-readable output",
    "",
    "Reads: %ProgramData%\\VMware\\vmnetdhcp.conf and vmnetnat.conf (world-readable).",
    "       %ProgramData% defaults to C:\\ProgramData on a standard install.",
    "plan posts the topology to /api/v1/vmnet/plan/raw; the API must be running.",
    "",
  ].join("\n"));
  process.exit(code);
}

function parseArgs(argv) {
  const out = { cmd: null, cidrs: [], maps: {}, topology: null, apiBase: "http://127.0.0.1:8100", json: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (!out.cmd && (a === "check" || a === "list" || a === "plan")) { out.cmd = a === "list" ? "check" : a; continue; }
    if (a === "--cidr") out.cidrs.push(argv[++i]);
    else if (a === "--topology") out.topology = argv[++i];
    else if (a === "--api-base") out.apiBase = argv[++i];
    else if (a === "--map") {
      const raw = argv[++i];
      const eq = raw && raw.indexOf("=");
      if (!raw || eq <= 0) { process.stderr.write(`--map expected CIDR=vmnet, got: ${raw}\n`); process.exit(1); }
      out.maps[raw.slice(0, eq).trim()] = raw.slice(eq + 1).trim();
    }
    else if (a === "--json") out.json = true;
    else if (a === "-h" || a === "--help") usage(0);
    else { process.stderr.write(`Unknown argument: ${a}\n`); usage(1); }
  }
  if (!out.cmd) out.cmd = "check";
  return out;
}

function programData() {
  return process.env.ProgramData || "C:\\ProgramData";
}

function readIf(file) {
  try { return fs.readFileSync(file, "utf8"); } catch { return null; }
}

// Walks the dhcp.conf block-by-block. Each `subnet A.B.C.D netmask M.M.M.M { ... }`
// stanza is a vmnet's IPv4 range. We also pick up the enclosing vmnet number from the
// `# VMnet N` comment that VMware writes above each block.
function parseDhcp(text) {
  const nets = [];
  if (!text) return nets;
  let currentName = null;
  for (const line of text.split(/\r?\n/)) {
    const nameMatch = line.match(/^#\s*VMnet(\d+)\b/i);
    if (nameMatch) { currentName = `vmnet${nameMatch[1]}`; continue; }
    const subnetMatch = line.match(/^subnet\s+(\d+\.\d+\.\d+\.\d+)\s+netmask\s+(\d+\.\d+\.\d+\.\d+)/i);
    if (subnetMatch) {
      nets.push({ name: currentName || "vmnet?", subnet: subnetMatch[1], netmask: subnetMatch[2], role: "hostonly" });
      currentName = null;
    }
  }
  return nets;
}

function parseNat(text) {
  if (!text) return null;
  const subnetMatch = text.match(/^\s*ip\s*=\s*(\d+\.\d+\.\d+\.\d+)/mi);
  const netmaskMatch = text.match(/^\s*netmask\s*=\s*(\d+\.\d+\.\d+\.\d+)/mi);
  if (!subnetMatch) return null;
  return { name: "vmnet8", subnet: subnetMatch[1], netmask: netmaskMatch ? netmaskMatch[1] : "255.255.255.0", role: "nat" };
}

function ipToInt(ip) {
  const parts = ip.split(".").map(Number);
  return (parts[0] << 24 >>> 0) + (parts[1] << 16) + (parts[2] << 8) + parts[3];
}

function prefixFromMask(mask) {
  const n = ipToInt(mask);
  let bits = 0;
  for (let i = 31; i >= 0; i--) if ((n >>> i) & 1) bits++; else break;
  return bits;
}

function parseCidr(cidr) {
  const [ip, bits] = cidr.split("/");
  return { base: ipToInt(ip), prefix: parseInt(bits, 10) };
}

function subnetContains(host, guest) {
  if (guest.prefix < host.prefix) return false;
  const mask = host.prefix === 0 ? 0 : (~0 << (32 - host.prefix)) >>> 0;
  return (host.base & mask) === (guest.base & mask);
}

function report(nets, cidrs) {
  const lines = [];
  lines.push("Local VMware vmnet layout:");
  if (nets.length === 0) {
    lines.push("  (no vmnets found; VMware Workstation may not be installed, or its config files are elsewhere)");
  } else {
    for (const n of nets) {
      const prefix = prefixFromMask(n.netmask);
      lines.push(`  ${n.name.padEnd(8)}  ${n.subnet}/${prefix.toString().padEnd(2)}  ${n.role}`);
    }
  }
  if (cidrs.length > 0) {
    lines.push("");
    lines.push("Lab-subnet fit check:");
    for (const raw of cidrs) {
      const guest = parseCidr(raw);
      const host = nets.find((h) => subnetContains({ base: ipToInt(h.subnet), prefix: prefixFromMask(h.netmask) }, guest));
      if (host) {
        lines.push(`  ${raw.padEnd(20)}  fits inside ${host.name} (${host.subnet}/${prefixFromMask(host.netmask)})`);
      } else {
        lines.push(`  ${raw.padEnd(20)}  NO existing vmnet covers this; launching a lab with this subnet will prompt for admin`);
      }
    }
  }
  return lines.join("\n") + "\n";
}

function planReport(plan, opts) {
  if (opts.json) return JSON.stringify(plan, null, 2) + "\n";
  const lines = [];
  lines.push("Subnet remap plan:");
  if (!plan.mappings || plan.mappings.length === 0) {
    lines.push("  (nothing to map)");
  } else {
    for (const m of plan.mappings) {
      if (m.template_cidr === m.host_cidr) {
        lines.push(`  ${m.template_cidr.padEnd(20)}  already matches ${m.host_vmnet} (${m.network_type})`);
      } else {
        lines.push(`  ${m.template_cidr.padEnd(20)}  -> ${m.host_cidr.padEnd(20)} ${m.host_vmnet} (${m.network_type})`);
      }
    }
  }
  if (plan.unmapped && plan.unmapped.length) {
    lines.push("");
    lines.push("Not mappable (build would fail):");
    for (const c of plan.unmapped) lines.push(`  ${c}  no existing vmnet of this size`);
  }
  if (plan.warnings && plan.warnings.length) {
    lines.push("");
    lines.push("Warnings:");
    for (const w of plan.warnings) lines.push(`  ${w}`);
  }
  lines.push("");
  lines.push(`Build would ${plan.complete ? "proceed" : "fail (vmnet_subnet_unmapped)"}.`);
  return lines.join("\n") + "\n";
}

async function runPlan(opts) {
  if (!opts.topology) { process.stderr.write("plan: --topology <path> is required\n"); process.exit(1); }
  let topology;
  try { topology = JSON.parse(fs.readFileSync(opts.topology, "utf8")); }
  catch (e) { process.stderr.write(`plan: could not read ${opts.topology}: ${e.message}\n`); process.exit(1); }
  const payload = { topology, overrides: opts.maps };
  const url = opts.apiBase.replace(/\/$/, "") + "/api/v1/vmnet/plan/raw";
  // When the API is token-protected it answers 401 to an /api/ request without
  // the bearer token, so send it the same way labforge-atomic.js does.
  const token = process.env.LABFORGE_AGENT_TOKEN || "";
  const headers = { "Content-Type": "application/json", ...(token ? { Authorization: "Bearer " + token } : {}) };
  let res;
  try { res = await fetch(url, { method: "POST", headers, body: JSON.stringify(payload) }); }
  catch (e) {
    process.stderr.write(`plan: could not reach the LabForge API at ${opts.apiBase}: ${e.message}\n`
      + "Start it with `labforge` (or `labforge --no-ui`) and try again.\n");
    process.exit(3);
  }
  const text = await res.text();
  if (!res.ok) {
    process.stderr.write(`plan: API returned HTTP ${res.status}\n${text}\n`);
    process.exit(res.status === 422 ? 1 : 3);
  }
  const plan = JSON.parse(text);
  process.stdout.write(planReport(plan, opts));
  process.exit(plan.complete ? 0 : 2);
}

function runCheck(opts) {
  if (process.platform !== "win32") {
    process.stdout.write("labforge-vmnet check is Windows-only; nothing to do on " + os.platform() + ".\n");
    process.exit(0);
  }
  const dhcpText = readIf(path.join(programData(), "VMware", "vmnetdhcp.conf"));
  const natText = readIf(path.join(programData(), "VMware", "vmnetnat.conf"));
  const nets = parseDhcp(dhcpText);
  const nat = parseNat(natText);
  if (nat) {
    const existing = nets.findIndex((n) => n.name === nat.name);
    if (existing >= 0) nets[existing] = { ...nets[existing], ...nat };
    else nets.push(nat);
  }
  if (opts.json) {
    process.stdout.write(JSON.stringify({ nets, cidrs: opts.cidrs }, null, 2) + "\n");
    return;
  }
  process.stdout.write(report(nets, opts.cidrs));
  const badFit = opts.cidrs.some((raw) => {
    const guest = parseCidr(raw);
    return !nets.find((h) => subnetContains({ base: ipToInt(h.subnet), prefix: prefixFromMask(h.netmask) }, guest));
  });
  process.exit(badFit ? 2 : 0);
}

function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.cmd === "plan") { void runPlan(opts); return; }
  runCheck(opts);
}

main();

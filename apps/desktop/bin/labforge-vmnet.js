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
    "",
    "Usage:",
    "  labforge-vmnet check",
    "  labforge-vmnet check --cidr 10.80.30.0/24 [--cidr 10.81.30.0/24]",
    "",
    "Options:",
    "  --cidr <subnet>   Check that this /N subnet fits inside an existing vmnet;",
    "                    repeatable, so you can test every lab at once",
    "  --json            Machine-readable output",
    "",
    "Reads: %ProgramData%\\VMware\\vmnetdhcp.conf and vmnetnat.conf (world-readable).",
    "       %ProgramData% defaults to C:\\ProgramData on a standard install.",
    "",
  ].join("\n"));
  process.exit(code);
}

function parseArgs(argv) {
  const out = { cidrs: [], json: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "check" || a === "list") continue;
    if (a === "--cidr") out.cidrs.push(argv[++i]);
    else if (a === "--json") out.json = true;
    else if (a === "-h" || a === "--help") usage(0);
    else { process.stderr.write(`Unknown argument: ${a}\n`); usage(1); }
  }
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

function main() {
  const opts = parseArgs(process.argv.slice(2));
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

main();

#!/usr/bin/env node
// `labforge atomic`: detection-as-code harness. Runs one Atomic Red Team test on a machine
// inside a running LabForge lab via the existing POST /labs/:id/nodes/:host/atomic, then polls
// GET .../atomic/history for the Wazuh/Splunk correlation, and prints a pass/fail line.
//
// Usage:
//   labforge atomic --list linux                       (find a test id first)
//   labforge atomic --lab 3 --host victim --test T1082#1
//   labforge atomic --lab 3 --host victim --test T1003.001#1 --input Target=lab-dc --no-cleanup
//
// Test ids carry a #N suffix because one technique can have several atomics; the catalog
// endpoint returns the full id. `--list windows --q lsass` to search.
//
// Honours LABFORGE_API_URL (default http://127.0.0.1:8100) and LABFORGE_AGENT_TOKEN for auth.

"use strict";

const http = require("node:http");
const https = require("node:https");
const { URL } = require("node:url");

const API = (process.env.LABFORGE_API_URL || "http://127.0.0.1:8100").replace(/\/$/, "");
const TOKEN = process.env.LABFORGE_AGENT_TOKEN || "";

function usage(code = 0) {
  const text = [
    "labforge atomic - run one Atomic Red Team test inside a running lab and read the SIEM",
    "",
    "Usage:",
    "  labforge atomic --lab <id> --host <hostname> --test <TID> [--input K=V]... [--no-cleanup]",
    "  labforge atomic --list linux|windows [--q <text>]",
    "",
    "Options:",
    "  --lab <id>           Lab id from `GET /api/v1/labs`",
    "  --host <hostname>    Node hostname inside that lab",
    "  --test <TID>         Atomic test id (e.g. T1110.001). Use --list to search.",
    "  --input K=V          Repeatable; passes an input argument to the atomic",
    "  --no-cleanup         Skip the atomic's cleanup block after it runs",
    "  --wait <seconds>     Max time to wait for a SIEM correlation (default 60)",
    "  --list <platform>    Print available tests for linux or windows",
    "  --q <text>           With --list: filter by technique id or name",
    "",
    "Environment:",
    "  LABFORGE_API_URL     Base URL of the LabForge API (default http://127.0.0.1:8100)",
    "  LABFORGE_AGENT_TOKEN Bearer token when the API is protected",
  ];
  process.stdout.write(text.join("\n") + "\n");
  process.exit(code);
}

function parseArgs(argv) {
  const out = { inputs: {}, cleanup: true, wait: 60 };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => argv[++i];
    if (a === "--lab") out.lab = Number(next());
    else if (a === "--host") out.host = next();
    else if (a === "--test") out.test = next();
    else if (a === "--input") { const kv = next(); const eq = kv.indexOf("="); if (eq > 0) out.inputs[kv.slice(0, eq)] = kv.slice(eq + 1); }
    else if (a === "--no-cleanup") out.cleanup = false;
    else if (a === "--wait") out.wait = Number(next());
    else if (a === "--list") { out.list = next(); }
    else if (a === "--q") out.q = next();
    else if (a === "-h" || a === "--help") usage(0);
    else { process.stderr.write(`Unknown argument: ${a}\n`); usage(1); }
  }
  return out;
}

function request(method, apiPath, body) {
  return new Promise((resolve, reject) => {
    const u = new URL(API + apiPath);
    const client = u.protocol === "https:" ? https : http;
    const payload = body === undefined ? null : Buffer.from(JSON.stringify(body));
    const opts = {
      method,
      host: u.hostname,
      port: u.port || (u.protocol === "https:" ? 443 : 80),
      path: u.pathname + u.search,
      headers: {
        Accept: "application/json",
        ...(payload ? { "Content-Type": "application/json", "Content-Length": payload.length } : {}),
        ...(TOKEN ? { Authorization: "Bearer " + TOKEN } : {}),
      },
    };
    const req = client.request(opts, (res) => {
      const chunks = [];
      res.on("data", (c) => chunks.push(c));
      res.on("end", () => {
        const raw = Buffer.concat(chunks).toString("utf8");
        let data;
        try { data = raw ? JSON.parse(raw) : null; } catch { data = raw; }
        if (res.statusCode >= 200 && res.statusCode < 300) resolve(data);
        else reject(new Error(`HTTP ${res.statusCode}: ${typeof data === "string" ? data : JSON.stringify(data)}`));
      });
    });
    req.on("error", reject);
    if (payload) req.write(payload);
    req.end();
  });
}

async function listTests(platform, q) {
  const res = await request("GET", `/api/v1/labs/atomics/catalog?platform=${encodeURIComponent(platform)}&q=${encodeURIComponent(q || "")}`);
  const tests = res.tests || [];
  if (tests.length === 0) {
    process.stdout.write(`No atomic tests found for platform=${platform}${q ? " q=" + q : ""}.\n`);
    return;
  }
  for (const t of tests) {
    const line = `${t.technique_id || t.id}\t${t.name || ""}`.trim();
    process.stdout.write(line + "\n");
  }
}

function findRun(runs, testId) {
  // Latest run of the given test, newest first.
  const sorted = (runs || []).slice().sort((a, b) => (b.started_at || 0) - (a.started_at || 0));
  return sorted.find((r) => r.test_id === testId || r.technique_id === testId) || null;
}

async function runAtomic(opts) {
  if (!opts.lab || !opts.host || !opts.test) {
    process.stderr.write("--lab, --host and --test are required.\n");
    usage(1);
  }
  process.stdout.write(`-> Dispatching ${opts.test} on lab ${opts.lab} / ${opts.host}\n`);
  const start = await request("POST", `/api/v1/labs/${opts.lab}/nodes/${encodeURIComponent(opts.host)}/atomic`, {
    test_id: opts.test,
    inputs: opts.inputs,
    cleanup: opts.cleanup,
  });
  process.stdout.write(`   Atomic run started: ${JSON.stringify(start)}\n`);
  // If the atomic itself failed to run on the host (wrong hostname, test precondition miss),
  // the API returns exit_code != 0 right away. Fail fast with that output instead of
  // polling the SIEM for a correlation that will never come.
  if (start && typeof start.exit_code === "number" && start.exit_code !== 0) {
    const tail = (start.stderr || start.stdout || "").toString().trim().split("\n").slice(-3).join("\n");
    process.stdout.write(`FAIL  ${opts.test}  atomic exited ${start.exit_code}\n${tail}\n`);
    process.exit(1);
  }

  // Poll the history endpoint for a correlation. We wait up to --wait seconds for the latest
  // run of this technique to flip detection != null; if it does we print it, otherwise we
  // call it a miss. That keeps the harness honest: no detection => no pass.
  const deadline = Date.now() + opts.wait * 1000;
  let latest = null;
  while (Date.now() < deadline) {
    const hist = await request("GET", `/api/v1/labs/${opts.lab}/nodes/${encodeURIComponent(opts.host)}/atomic/history`);
    latest = findRun(hist.runs, opts.test);
    if (latest && latest.detection) break;
    await new Promise((r) => setTimeout(r, 2000));
  }
  if (!latest) {
    process.stdout.write(`   No run record for ${opts.test} on ${opts.host} came back from the history endpoint within ${opts.wait}s.\n`);
    process.exit(2);
  }
  const det = latest.detection || null;
  if (det && det.matched) {
    process.stdout.write(`PASS  ${opts.test}  ${det.rule_id || ""} ${det.rule_description || ""}\n`);
    process.exit(0);
  }
  // Separate 'nothing mapped' (not a failure, just no detection authored for this atomic)
  // from 'we have a rule for this but it did not fire' (a real detection miss). The history
  // endpoint sets detection.wazuh_rules to [] when no rule is mapped to the technique.
  const unmapped = det && Array.isArray(det.wazuh_rules) && det.wazuh_rules.length === 0;
  if (unmapped) {
    process.stdout.write(`SKIP  ${opts.test}  no rule mapped for this atomic (run id ${latest.id || "?"})\n`);
    process.exit(0);
  }
  process.stdout.write(`FAIL  ${opts.test}  no SIEM correlation within ${opts.wait}s (run id ${latest.id || "?"})\n`);
  process.exit(1);
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.list) return listTests(opts.list, opts.q);
  return runAtomic(opts);
}

main().catch((err) => {
  process.stderr.write(String(err && err.message || err) + "\n");
  process.exit(1);
});

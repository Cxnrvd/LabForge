#!/usr/bin/env node
/**
 * Test a list of labs one after another through the real app window, then print one table.
 *
 * For each lab: two full rounds (build, Prove it, exercise, Stop, Destroy), then one round with
 * a deliberate break that Prove it must notice. A failed lab does not stop the list; its run
 * folder keeps the logs. Works on macOS, Linux and Windows.
 *
 *   node scripts/e2e/run_labs.js --run-dir <folder> <slug> [<slug> ...]
 *     [--twice] [--rounds 2] [--no-break] [--stop-on-fail] [--keep-on-fail] [--build-seconds 3000] [--prove-seconds 600]
 *
 * --twice builds each lab two times instead of three, and still plays the exercise twice: one full
 * round, then the break run, which plays the exercise and runs Prove it before it breaks the lab.
 */

"use strict";

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");

const slugs = [];
const opt = { rounds: "2", "build-seconds": "3000", "prove-seconds": "600" };
let withBreak = true;
let stopOnFail = false;
let twice = false;
let keepOnFail = false;
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a === "--no-break") withBreak = false;
  else if (a === "--stop-on-fail") stopOnFail = true;
  else if (a === "--twice") twice = true;
  // Leaves the machines of the first lab that fails up, so nothing may be built after it.
  else if (a === "--keep-on-fail") keepOnFail = stopOnFail = true;
  else if (a.startsWith("--")) opt[a.slice(2)] = process.argv[++i];
  else slugs.push(a);
}
if (!opt["run-dir"] || slugs.length === 0) {
  process.stderr.write("usage: run_labs.js --run-dir <folder> <slug> [<slug> ...] [--no-break]\n");
  process.exit(2);
}
const runDir = path.resolve(opt["run-dir"]);
fs.mkdirSync(runDir, { recursive: true });
const summary = path.join(runDir, "summary.txt");
const rows = [];

function write() {
  const width = Math.max(...slugs.map((s) => s.length));
  const lines = rows.map(
    (r) => `${r.ok ? "PASS" : "FAIL"}  ${r.slug.padEnd(width)}  ${r.what.padEnd(8)}  ${r.minutes} min  ${r.note}`,
  );
  const done = rows.filter((r) => !r.ok).length;
  const text = `${lines.join("\n")}\n${done} failed of ${rows.length} runs\n`;
  fs.writeFileSync(summary, text);
  return text;
}

function run(slug, what, extra) {
  const started = Date.now();
  const log = path.join(runDir, `${slug}-${what}.log`);
  const r = spawnSync(
    process.execPath,
    [path.join(__dirname, "electron_lab.js"), "--slug", slug, "--run-dir", runDir,
      "--build-seconds", opt["build-seconds"], "--prove-seconds", opt["prove-seconds"],
      ...(keepOnFail ? ["--keep-on-fail"] : []), ...extra],
    { encoding: "utf8", maxBuffer: 256 * 1024 * 1024, windowsHide: true },
  );
  const out = `${r.stdout || ""}\n${r.stderr || ""}`;
  fs.writeFileSync(log, out);
  let note = "";
  const folder = (out.match(/^run_folder=(.+)$/m) || [])[1];
  try {
    const report = JSON.parse(fs.readFileSync(path.join(folder.trim(), "run.json"), "utf8"));
    note = report.rounds
      .map((x) => (x.before_break ? `${x.before_break.verdict}, after the break ${x.verdict}` : x.verdict))
      .join(", ");
    const failed = report.rounds.flatMap((x) => ([...(x.steps || []), ...(x.before_break?.steps || [])].filter((s) => !s.ok)).map((s) => s.title));
    if (failed.length) note += `; failed steps: ${failed.join(", ")}`;
    if (report.error) note += `; ${String(report.error).split("\n")[0]}`;
  } catch {
    note = `no report, see ${log}`;
  }
  rows.push({ slug, what, ok: r.status === 0, minutes: Math.round((Date.now() - started) / 60000), note });
  process.stdout.write(`${rows.at(-1).ok ? "PASS" : "FAIL"} ${slug} ${what}: ${note}\n`);
  write();
}

for (const slug of slugs) {
  if (stopOnFail && rows.some((r) => !r.ok)) break;
  run(slug, "rounds", ["--rounds", twice ? "1" : opt.rounds]);
  if (stopOnFail && rows.some((r) => !r.ok)) break;
  if (withBreak) run(slug, "break", ["--rounds", "1", "--break", "lab", ...(twice ? ["--play-first"] : [])]);
}
process.stdout.write(`\n${write()}summary: ${summary}\n`);
process.exit(rows.every((r) => r.ok) ? 0 : 1);

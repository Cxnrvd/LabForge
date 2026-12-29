#!/usr/bin/env node
/**
 * electron_lab.js — drive LabForge in the real Electron window through:
 *   Templates → Use template → Launch → Start lab → Running → Prove it →
 *   Stop → More lab actions → Destroy lab, then check nothing is left.
 *
 * Done twice per run. One failure anywhere fails the run.
 *
 * Only clicks and reads the UI. Shells out to docker for the leftover
 * check and to kill a container in the --break mode. Never calls
 * LabForge's own API in place of a click.
 *
 * Usage:
 *   node scripts/e2e/electron_lab.js --slug <template-id> \
 *     [--name <template name>] \
 *     [--build-seconds N] [--prove-seconds N] \
 *     [--rounds 2] [--out run-report.json] [--screenshots ./screens] \
 *     [--break lab|stop-container|stop-victim|stop-agent]
 *
 * Exits 0 only when every round reaches the clean state.
 */

"use strict";

const { _electron: electron } = require("playwright-core");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

function parseArgs(argv) {
  const out = {
    slug: null,
    name: null,
    buildSeconds: 25 * 60,
    proveSeconds: 10 * 60,
    rounds: 2,
    out: "run-report.json",
    screenshots: "./screens",
    break: null,
    requireNotProven: false,
    playFirst: false,
    keepOnFail: false,
    openCloseOnly: false,
    runDir: null,
    // --leak <when>, for the CI "leftovers-*" jobs. Creates a labelled
    // volume under this lab's own compose project:
    //   before-destroy: LabForge's teardown MUST remove it; the run passes.
    //   after-destroy:  the leftover check MUST catch it; the run fails.
    leak: null,
  };
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i];
    const next = () => argv[++i];
    if (a === "--slug") out.slug = next();
    else if (a === "--name") out.name = next();
    else if (a === "--build-seconds") out.buildSeconds = Number(next());
    else if (a === "--prove-seconds") out.proveSeconds = Number(next());
    else if (a === "--rounds") out.rounds = Number(next());
    else if (a === "--out") out.out = next();
    else if (a === "--screenshots") out.screenshots = next();
    else if (a === "--break") {
      out.break = next();
      // Every break-it mode (stop-container, stop-victim, stop-agent) is
      // defined by the lab's spec as "Prove it must not say Proven after
      // we break this part". Enforce that automatically so a run that
      // reports Proven while something is broken fails the test.
      out.requireNotProven = true;
    }
    else if (a === "--play-first") out.playFirst = true;
    else if (a === "--keep-on-fail") out.keepOnFail = true;
    else if (a === "--require-not-proven") out.requireNotProven = true;
    else if (a === "--open-close-only") out.openCloseOnly = true;
    else if (a === "--leak") out.leak = next();
    else if (a === "--run-dir") out.runDir = next();
    else if (a === "--help" || a === "-h") {
      process.stdout.write(
        "node electron_lab.js --slug <id> [--name <name>] [--rounds 2]\n" +
          "  [--break lab|stop-container|stop-victim|stop-agent] [--require-not-proven]\n" +
          "                        (lab = this lab's own break, from steps/<id>.json)\n" +
          "  [--play-first]        (with --break lab: play the exercise and Prove it, then break)\n" +
          "  [--keep-on-fail]      (leave the lab up when a step or a check failed, to look at it)\n" +
          "  [--open-close-only]   (just opens the app, confirms the real window,\n" +
          "                         closes it; checks no process is left. For the\n" +
          "                         windows-latest CI smoke job.)\n",
      );
      process.exit(0);
    } else {
      process.stderr.write(`unknown arg: ${a}\n`);
      process.exit(2);
    }
  }
  if (!out.slug && !out.openCloseOnly) {
    process.stderr.write("--slug is required (or --open-close-only)\n");
    process.exit(2);
  }
  if (out.leak !== null && !["before-destroy", "after-destroy"].includes(out.leak)) {
    process.stderr.write(`--leak must be before-destroy or after-destroy\n`);
    process.exit(2);
  }
  const breakModes = [null, "lab", "stop-container", "stop-victim", "stop-agent"];
  if (!breakModes.includes(out.break)) {
    process.stderr.write(
      `--break must be one of ${breakModes.filter(Boolean).join(", ")}\n`,
    );
    process.exit(2);
  }
  return out;
}

function templateNameFromSlug(repo, slug) {
  const p = path.join(repo, "packages", "schema", "templates", `${slug}.json`);
  const t = JSON.parse(fs.readFileSync(p, "utf8"));
  return t.name;
}

function mkdirp(p) {
  fs.mkdirSync(p, { recursive: true });
}

function sh(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: "utf8" });
  return {
    code: r.status,
    stdout: (r.stdout || "").trim(),
    stderr: (r.stderr || "").trim(),
  };
}

// Read every running process on this machine. Each entry is
// {pid, ppid, start, cmd}, where cmd is the full command line as spelled by
// ps / PowerShell and start is a platform-native string that pairs with pid
// to identify a process across PID reuse. Throws if the list can't be read.
function listProcesses() {
  if (process.platform === "win32") {
    // Started is the start time in milliseconds, which tells a process from a later one with the
    // same number. It is 0 for system rows without a start time.
    const r = spawnSync(
      "powershell",
      [
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-CimInstance Win32_Process | " +
          "Select-Object ProcessId,ParentProcessId,CommandLine,@{n='Started';e={" +
          "if ($_.CreationDate) { ([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds() } else { 0 }}} | " +
          "ConvertTo-Json -Compress",
      ],
      { encoding: "utf8" },
    );
    if (r.status !== 0 || !r.stdout) {
      throw new Error(
        "Could not read the Windows process list via Get-CimInstance Win32_Process. " +
          "stderr: " +
          (r.stderr || "").slice(0, 400),
      );
    }
    let arr;
    try {
      arr = JSON.parse(r.stdout);
    } catch (e) {
      throw new Error(
        "Windows process list was not valid JSON: " + String(e.message || e),
      );
    }
    if (!Array.isArray(arr)) arr = [arr];
    return arr
      .filter((o) => o && typeof o.ProcessId === "number")
      .map((o) => ({
        pid: o.ProcessId,
        ppid: typeof o.ParentProcessId === "number" ? o.ParentProcessId : 0,
        start: String(o.Started),
        startedMs: Number(o.Started),
        cmd: String(o.CommandLine || ""),
      }));
  }
  // Mac and Linux: ps with pid, ppid, lstart (as a stable string) and the
  // full command line. `lstart` is a six-field fixed-width timestamp, so
  // we parse the row by splitting on whitespace with a max count.
  const r = sh("ps", ["-eo", "pid=,ppid=,lstart=,command="]);
  if (r.code !== 0 || !r.stdout) {
    throw new Error(
      "Could not read the process list via `ps -eo pid=,ppid=,lstart=,command=`. " +
        "exit=" + r.code + " stderr: " + r.stderr.slice(0, 400),
    );
  }
  return r.stdout
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      // pid ppid, then lstart = 5 whitespace-separated fields, then command.
      const m = /^(\d+)\s+(\d+)\s+(\S+\s+\S+\s+\S+\s+\S+\s+\S+)\s+(.*)$/.exec(
        trimmed,
      );
      if (!m) return null;
      return {
        pid: Number(m[1]),
        ppid: Number(m[2]),
        start: m[3],
        cmd: m[4],
      };
    })
    .filter(Boolean);
}

// The Electron app's PID (Playwright gives us its ChildProcess). Every API
// and web-server process the test starts is a descendant of this pid. We
// identify "our" processes by that ancestry, not by name — which means an
// unrelated "next start" belonging to a different user or project is NEVER
// touched by our cleanup, and leftover LabForge processes on Windows
// (where the command line is node.exe "...\next\dist\bin\next" start —
// quoted so no English name regex would match) are still caught.

function looksLikeApi(cmd) {
  // uvicorn running the FastAPI app, however it was spawned.
  return /labforge_core\.api\.main:app/.test(cmd);
}

function looksLikeWeb(cmd) {
  // Next.js standalone server. Matches, in this order, Next 15's own
  // next-server worker, pnpm/npm's "next start" wrapper, and Next's
  // packaged entry (node .../next/dist/bin/next start — the form
  // Windows uses).
  return (
    /\bnext-server\b/.test(cmd)
    || /\bnext start\b/.test(cmd)
    || /[\\\/]next[\\\/]dist[\\\/]bin[\\\/]next\b/.test(cmd)
  );
}

// Each Docker resource compose creates for a lab carries the label
// com.docker.compose.project=<project>, where <project> is
//   lf<lab_id>-<install_tag>-<slug>
// (see apps/api/labforge_core/services/build_runner.py ~ line 709 and
// docker_runtime.install_tag). We read the project from the workspace's
// .labforge-project file — the same source the build runner uses — so a
// test on a machine that has resources from OTHER LabForge installs
// (same lab id, different install tag) never touches them.

function readLabProject(labId, wsRoot) {
  let entries = [];
  try {
    entries = fs.readdirSync(wsRoot);
  } catch (err) {
    throw new Error(
      `cannot list LabForge workspace root ${wsRoot}: ${err.message}`,
    );
  }
  // build_runner names each workspace "<slug>-<lab_id>". Match the exact
  // suffix so lab 1 never collides with a folder for lab 12 or lab 123.
  const suffix = new RegExp(`-${labId}$`);
  const matches = entries.filter((e) => suffix.test(e));
  if (matches.length === 0) {
    throw new Error(
      `no workspace under ${wsRoot} ends with -${labId}; cannot read .labforge-project`,
    );
  }
  if (matches.length > 1) {
    throw new Error(
      `more than one workspace under ${wsRoot} ends with -${labId}: ${matches.join(", ")}`,
    );
  }
  const projectFile = path.join(wsRoot, matches[0], ".labforge-project");
  // Virtual machine labs have no Compose project.
  if (!fs.existsSync(projectFile) && fs.existsSync(path.join(wsRoot, matches[0], "Vagrantfile"))) {
    return { project: null, workspace: matches[0] };
  }
  let project;
  try {
    project = fs.readFileSync(projectFile, "utf8").trim();
  } catch (err) {
    throw new Error(
      `cannot read ${projectFile}: ${err.message}. The build runner writes this file; a missing one means the lab never fully built.`,
    );
  }
  if (!/^lf\d+-[a-z0-9]{4,8}-[a-z0-9][a-z0-9._-]*$/.test(project)) {
    throw new Error(
      `${projectFile} is not a LabForge project name: ${JSON.stringify(project)}`,
    );
  }
  return { project, workspace: matches[0] };
}

function listByLabel(kind, project) {
  const argv =
    kind === "containers"
      ? ["ps", "-a", "--filter", `label=com.docker.compose.project=${project}`, "--format", "{{.Names}}"]
      : kind === "networks"
        ? ["network", "ls", "--filter", `label=com.docker.compose.project=${project}`, "--format", "{{.Name}}"]
        : ["volume", "ls", "--filter", `label=com.docker.compose.project=${project}`, "--format", "{{.Name}}"];
  const r = sh("docker", argv);
  if (r.code !== 0) {
    throw new Error(
      `docker ${argv[0]} ls (${kind}) failed: ${r.stderr || r.stdout}`,
    );
  }
  return r.stdout
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

function dockerLeftovers(project) {
  // Label-only lookup, same filter docker_runtime.resources_left uses. The
  // previous version matched by the lf<id>- prefix, which also swept up
  // volumes from older labs (seen on Windows: six lf1- volumes left from
  // earlier labs were reported as leftovers of THIS lab).
  return {
    containers: listByLabel("containers", project),
    networks: listByLabel("networks", project),
    volumes: listByLabel("volumes", project),
  };
}

// Virtual machines the hypervisor knows: running ones for VMware (it keeps no list of the others),
// all of them for VirtualBox. A failing command is an error, never an empty list.
function vmList(provider) {
  let argv;
  if (provider === "vmware") {
    const fixed = [
      "C:\\Program Files (x86)\\VMware\\VMware Workstation\\vmrun.exe",
      "C:\\Program Files\\VMware\\VMware Workstation\\vmrun.exe",
      "/Applications/VMware Fusion.app/Contents/Library/vmrun",
    ].find((p) => fs.existsSync(p));
    argv = [fixed || "vmrun", ["list"]];
  } else {
    argv = ["VBoxManage", ["list", "vms"]];
  }
  const r = sh(argv[0], argv[1]);
  if (r.code !== 0) throw new Error(`${argv[0]} ${argv[1].join(" ")} failed: ${r.stderr || r.stdout}`);
  return r.stdout.split(/\r?\n/).filter((l) => l.trim() && !/^Total running VMs/.test(l));
}

// Same shape as dockerLeftovers. VMware lists the path of each machine, which is inside the lab's folder.
function vmLeftovers(provider, workspaceDir) {
  return { machines: vmList(provider).filter((l) => l.includes(workspaceDir)) };
}

function providerFromSlug(repo, slug) {
  const p = path.join(repo, "packages", "schema", "templates", `${slug}.json`);
  return JSON.parse(fs.readFileSync(p, "utf8")).provider;
}

// Full docker-state snapshot, used to catch cleanup that touches resources
// which belong to ANOTHER project. Networks are compared by NAME, not ID:
// Docker gives its default bridge/host/none networks a new ID each time
// the engine restarts (this is what hit Windows on fd36454). The three
// built-in networks (bridge, host, none) are also excluded entirely —
// they are managed by the engine and always present. Throws on any
// Docker error, so a broken `before` snapshot never silently passes.
const BUILTIN_NETWORKS = new Set(["bridge", "host", "none"]);

function dockerSnapshot() {
  const c = sh("docker", ["ps", "-a", "--format", "{{.ID}}"]);
  if (c.code !== 0) {
    throw new Error(
      "docker ps -a failed: exit " + c.code + " stderr: " + c.stderr.slice(0, 400),
    );
  }
  const containers = c.stdout.split("\n").map((s) => s.trim()).filter(Boolean);
  const n = sh("docker", ["network", "ls", "--format", "{{.Name}}"]);
  if (n.code !== 0) {
    throw new Error(
      "docker network ls failed: exit " + n.code + " stderr: " + n.stderr.slice(0, 400),
    );
  }
  const networks = n.stdout
    .split("\n").map((s) => s.trim())
    .filter((name) => name && !BUILTIN_NETWORKS.has(name));
  const v = sh("docker", ["volume", "ls", "--format", "{{.Name}}"]);
  if (v.code !== 0) {
    throw new Error(
      "docker volume ls failed: exit " + v.code + " stderr: " + v.stderr.slice(0, 400),
    );
  }
  const volumes = v.stdout.split("\n").map((s) => s.trim()).filter(Boolean);
  return { containers, networks, volumes };
}

function snapshotDiff(before, after) {
  const missing = {};
  for (const kind of ["containers", "networks", "volumes"]) {
    const bef = new Set(before[kind]);
    const aft = new Set(after[kind]);
    missing[kind] = [...bef].filter((x) => !aft.has(x));
  }
  return missing;
}

async function take(page, dir, name) {
  try {
    await page.screenshot({ path: path.join(dir, `${name}.png`) });
  } catch (err) {
    // The window can be gone after Destroy. Not a failure of the step, but say why: a window that
    // draws nothing also ends here.
    process.stdout.write(`no picture ${name}: ${String(err.message || err).split("\n")[0]}\n`);
  }
}

async function waitForFirstReal(app, seconds) {
  // The splash loads splash.html and then the proxy URL. We need the
  // window that is on http://127.0.0.1:... after boot. Keep polling.
  const deadline = Date.now() + seconds * 1000;
  let page = null;
  while (Date.now() < deadline) {
    for (const w of app.windows()) {
      const url = w.url();
      if (/^http:\/\/127\.0\.0\.1:\d+\//.test(url)) {
        page = w;
        break;
      }
    }
    if (page) {
      try {
        await page.waitForLoadState("domcontentloaded", { timeout: 5_000 });
        return page;
      } catch {
        // Not loaded yet, keep polling.
      }
    }
    await new Promise((r) => setTimeout(r, 1_000));
  }
  throw new Error(`No real window after ${seconds}s`);
}

async function pickTemplate(page, slug, name) {
  await page.goto(new URL("/templates", page.url()).toString(), {
    waitUntil: "domcontentloaded",
  });
  const search = page.getByRole("textbox", { name: "Search templates" });
  await search.waitFor({ state: "visible", timeout: 30_000 });
  await search.fill(slug);
  // The whole name must match: "Red Team Range" is also a part of two other names.
  const card = page.locator("li", { has: page.getByText(name, { exact: true }) }).first();
  await card.waitFor({ state: "visible", timeout: 20_000 });
  await card.getByRole("button", { name: "Use template" }).click();
  // Never build another lab than the one that was asked for.
  await page
    .getByRole("heading", { name: `Use template: ${name}`, exact: true })
    .waitFor({ state: "visible", timeout: 20_000 });
}

async function clickLaunch(page) {
  // In UseTemplateDialog, the primary button is "Launch".
  await page.getByRole("button", { name: /^Launch$/ }).click();
  // Navigates to /build/generate. The Launch validate screen appears.
  await page
    .getByRole("button", { name: /Launch lab/i })
    .waitFor({ state: "visible", timeout: 90_000 });
}

async function clickLaunchLab(page) {
  // Launch validate opens LaunchDialog.
  await page.getByRole("button", { name: /Launch lab/i }).click();
  // LaunchDialog's final action is "Start lab".
  await page
    .getByRole("button", { name: /Start lab/i })
    .waitFor({ state: "visible", timeout: 30_000 });
}

async function clickStartLab(page, seconds) {
  // The app can refuse, for example when an older lab still holds the same network. It says so
  // in a message that goes away, so take the reason from the answer itself.
  let refused = null;
  const onResponse = async (res) => {
    if (res.request().method() !== "POST" || !/\/labs\/build$/.test(new URL(res.url()).pathname)) return;
    if (!res.ok()) refused = `HTTP ${res.status()} ${await res.text().catch(() => "")}`;
  };
  page.on("response", onResponse);
  try {
    await page.getByRole("button", { name: /Start lab/i }).click();
    // A successful start navigates to /monitor/<id>.
    const deadline = Date.now() + seconds * 1000;
    while (!/\/monitor\/\d+/.test(page.url())) {
      if (refused) throw new Error(`The app refused to start the lab: ${refused}`);
      if (Date.now() > deadline) throw new Error(`The live view did not open within ${seconds}s of Start lab`);
      await page.waitForTimeout(500);
    }
  } finally {
    page.off("response", onResponse);
  }
  const m = /\/monitor\/(\d+)/.exec(page.url());
  if (!m) throw new Error("monitor URL did not arrive");
  return Number(m[1]);
}

// What the build of a lab left behind when it ended with an error, or null.
function failedBuild(labId, wsRoot) {
  let dir;
  try {
    dir = path.join(wsRoot, readLabProject(labId, wsRoot).workspace);
  } catch {
    return null; // the folder is not there yet
  }
  const exitFile = path.join(dir, ".build.exit");
  if (!fs.existsSync(exitFile)) return null;
  const code = Number.parseInt(fs.readFileSync(exitFile, "utf8"), 10);
  if (!code) return null; // 0, or still being written
  const logFile = path.join(dir, "build.log");
  const log = fs.existsSync(logFile)
    ? fs.readFileSync(logFile, "utf8").trimEnd().split(/\r?\n/).slice(-40).join("\n")
    : "(no build.log)";
  return { code, at: fs.statSync(exitFile).mtimeMs, log };
}

// Wait for the lab's StatusBadge to say Running. Partial, Starting, Building,
// Failed and Stopped are NOT good enough: if the badge stays non-running until
// the time limit, we fail and include the last state we saw in the error.
// StatusBadge renders <span data-state="running">Running</span>; we read the
// attribute rather than the English word so we don't match template titles.
// A build that has ended with an error does not have to run into the time limit: a machine that was
// still starting gets ten minutes to come up, then the wait is over.
async function waitForRunning(page, seconds, labId, wsRoot) {
  const deadline = Date.now() + seconds * 1000;
  const graceMs = 10 * 60 * 1000;
  let lastState = "unknown";
  while (Date.now() < deadline) {
    try {
      const states = await page.$$eval("[data-state]", (nodes) =>
        nodes.map((n) => n.getAttribute("data-state")).filter(Boolean),
      );
      if (states.includes("running")) return "running";
      if (states.length > 0) lastState = states.join(",");
    } catch {
      // The page may be mid-navigation; keep polling.
    }
    const ended = failedBuild(labId, wsRoot);
    if (ended && Date.now() - ended.at > graceMs) {
      throw new Error(
        `The build ended with exit code ${ended.code} and the lab is not Running ten minutes later. ` +
          `Last status badge(s): ${lastState}. End of build.log:\n${ended.log}`,
      );
    }
    await new Promise((r) => setTimeout(r, 5_000));
  }
  throw new Error(
    `Lab did not reach Running within ${seconds}s. Last status badge(s): ${lastState}`,
  );
}

async function runChecks(page, seconds) {
  const btn = page.getByRole("button", { name: /^Run the checks$|^Run again$/ });
  // Wait for the answer to this click: a second run on the same page still shows the old verdict
  // for a moment.
  const answer = page.waitForResponse(
    (r) => r.request().method() === "POST" && /\/labs\/\d+\/proof$/.test(new URL(r.url()).pathname),
    { timeout: seconds * 1000 },
  );
  await Promise.all([answer, btn.click()]);
  // The verdict badge appears next to the "Prove this lab" heading.
  const verdicts = ["Proven", "Partly proven", "Not proven", "Nothing to check"];
  const deadline = Date.now() + seconds * 1000;
  while (Date.now() < deadline) {
    for (const v of verdicts) {
      const found = await page
        .getByText(v, { exact: true })
        .first()
        .isVisible()
        .catch(() => false);
      if (found) return v;
    }
    await new Promise((r) => setTimeout(r, 2_000));
  }
  throw new Error(`Prove it did not produce a verdict within ${seconds}s`);
}

// Which checks did not pass, from the results the app keeps in the lab's folder. Without this a
// "Not proven" in the summary says nothing about the reason.
function failedChecks(workspace) {
  let hosts;
  try {
    hosts = JSON.parse(fs.readFileSync(path.join(workspace, ".labforge-verify.json"), "utf8")).hosts || {};
  } catch (err) {
    return [`no check results: ${err.message}`];
  }
  return Object.entries(hosts).flatMap(([host, r]) => [
    ...(r.error ? [`${host}: ${r.error}`] : []),
    ...(r.checks || []).filter((c) => c.status !== "ok").map((c) => `${host}: ${c.check}: ${c.detail}`),
  ]);
}

// Run `wait` and end early, with the app's own reason, when it answers the request with an error.
async function orRefused(page, method, urlPattern, wait) {
  let onResponse;
  const refused = new Promise((_, reject) => {
    onResponse = async (res) => {
      if (res.ok() || res.request().method() !== method || !urlPattern.test(new URL(res.url()).pathname)) return;
      const text = await res.text().catch(() => "");
      reject(new Error(`The app answered ${method} with HTTP ${res.status()} ${text}`));
    };
  });
  page.on("response", onResponse);
  try {
    return await Promise.race([wait(), refused]);
  } finally {
    page.off("response", onResponse);
  }
}

async function stopLab(page, minutes = 5) {
  // Stop also uses window.confirm — accept before the click.
  page.once("dialog", (d) => d.accept().catch(() => undefined));
  await orRefused(page, "POST", /\/labs\/\d+\/halt$/, async () => {
    await page.getByRole("button", { name: /^Stop$/ }).click();
    // Wait for the toast or the header's Start/Resume button to come back.
    await page
      .getByRole("button", { name: /^(Start|Resume|Retry start)$/ })
      .waitFor({ state: "visible", timeout: minutes * 60 * 1000 });
  });
}

async function destroyLab(page, minutes = 2) {
  // Open the kebab, click "Destroy lab", accept the confirm, wait for /labs.
  page.once("dialog", (d) => d.accept().catch(() => undefined));
  await page.getByRole("button", { name: "More lab actions" }).click();
  await orRefused(page, "DELETE", /\/labs\/\d+$/, async () => {
    await page.getByRole("menuitem", { name: "Destroy lab" }).click();
    await page.waitForURL(/\/labs(\?|#|$)/, { timeout: minutes * 60 * 1000 });
  });
}

async function breakOneContainer(project) {
  // Stop ONE container belonging to this lab's compose project so Prove it
  // has something to notice. Match by the compose project label so this
  // can never hit a container belonging to another LabForge install.
  const names = listByLabel("containers", project).filter((n) =>
    sh("docker", ["inspect", "-f", "{{.State.Running}}", n]).stdout.trim() ===
      "true",
  );
  if (names.length === 0) return null;
  sh("docker", ["stop", names[0]]);
  return names[0];
}

// Create a volume labelled with this lab's compose project so a CI job can
// prove the leftover check works both ways:
//   before-destroy: LabForge's teardown (docker_runtime._force_remove) MUST
//                   drop it, so the leftover check still finds nothing.
//   after-destroy:  Destroy has already run; nothing will clean it, so the
//                   leftover check MUST catch it and the run MUST fail.
function leakLabelledVolume(project, when) {
  const name = `${project}_leaked-${when}`;
  const r = sh("docker", [
    "volume",
    "create",
    "--label",
    `com.docker.compose.project=${project}`,
    name,
  ]);
  if (r.code !== 0) {
    throw new Error(
      `docker volume create ${name} failed: exit ${r.code} stderr: ${r.stderr}`,
    );
  }
  return name;
}

const exerciseRegistry = require("./exercises/index.js");
const { loadSteps } = require("./play_steps.js");
const { descendantsOf } = require("./process_tree.js");

// Driver log sink: stdout plus a run-folder file when one is set (so a
// finished run keeps its own narrative next to run.json and the
// screenshots, instead of losing it when the test's pipe is torn down).
let DRIVER_LOG_FILE = null;
function setDriverLogFile(p) { DRIVER_LOG_FILE = p; }
function stdoutLog(line) {
  process.stdout.write(line + "\n");
  if (DRIVER_LOG_FILE) {
    try { fs.appendFileSync(DRIVER_LOG_FILE, line + "\n"); } catch { /* best effort */ }
  }
}

// Run play_steps.js next to the open app, without blocking the window: the lab's own story and
// extra steps, or with --break the lab's own break. Resolves to the list of step results.
function playSteps(slug, workspace, extra = []) {
  const outFile = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "lab-steps-")), "steps.json");
  return new Promise((resolve, reject) => {
    const child = spawn(
      process.execPath,
      [path.join(__dirname, "play_steps.js"), "--slug", slug, "--workspace", workspace, "--out", outFile, ...extra],
      { windowsHide: true },
    );
    let err = "";
    child.stdout.on("data", (d) => stdoutLog(String(d).trimEnd()));
    child.stderr.on("data", (d) => { err += d; });
    child.on("error", reject);
    child.on("close", (code) => {
      if (!fs.existsSync(outFile)) reject(new Error(`play_steps.js exit ${code}: ${err.slice(-600)}`));
      else resolve(JSON.parse(fs.readFileSync(outFile, "utf8")));
    });
  });
}

async function runOnce(app, args, screensDir, round, repo) {
  const page = await waitForFirstReal(app, 240);
  await take(page, screensDir, `r${round}-01-start`);

  await pickTemplate(page, args.slug, args.name);
  await take(page, screensDir, `r${round}-02-template`);

  await clickLaunch(page);
  await take(page, screensDir, `r${round}-03-launch`);

  await clickLaunchLab(page);
  await take(page, screensDir, `r${round}-04-launch-dialog`);

  const labId = await clickStartLab(page, 120);
  await take(page, screensDir, `r${round}-05-monitor`);

  const wsRoot = process.env.LABFORGE_WORKSPACE_ROOT || "/tmp/labforge-workspaces";
  await waitForRunning(page, args.buildSeconds, labId, wsRoot);
  await take(page, screensDir, `r${round}-06-running`);

  // Read THIS lab's exact compose project name. Fail the test if we can't.
  const { project, workspace: workspaceDir } = readLabProject(labId, wsRoot);

  const provider = providerFromSlug(repo, args.slug);
  const isVm = project === null;

  const exercise = exerciseRegistry.get(args.slug);

  let breakStopped = null;
  let breakMode = args.break;
  const { steps: labSteps, breakIt } = loadSteps(args.slug);
  const fullWorkspace = path.join(wsRoot, workspaceDir);
  if (breakMode === "lab" && !breakIt) {
    breakMode = exercise?.stopVictim ? "stop-victim" : "stop-container";
  }
  if (isVm && (args.leak || (breakMode && breakMode !== "lab"))) {
    throw new Error("a virtual machine lab can only use --break lab with its own steps file");
  }
  // One build can show both: the exercise works and Prove it says Proven, then the break is noticed.
  let beforeBreak = null;
  if (args.playFirst && breakMode === "lab" && round === 1) {
    const steps = !exercise && labSteps.length > 0 ? await playSteps(args.slug, fullWorkspace) : [];
    const verdict = await runChecks(page, args.proveSeconds);
    await take(page, screensDir, `r${round}-06b-before-break`);
    const failed = verdict === "Proven" ? [] : failedChecks(fullWorkspace);
    for (const line of failed) stdoutLog(`[verdict] round ${round}, before the break: ${verdict}: ${line}`);
    beforeBreak = { verdict, checks_failed: failed, steps };
    if (args.keepOnFail && (verdict !== "Proven" || steps.some((s) => !s.ok))) {
      return keptLab({ round, lab_id: labId, project, verdict, checks_failed: failed, before_break: beforeBreak, steps: null });
    }
  }
  if (breakMode === "lab" && round === 1) {
    const [done] = await playSteps(args.slug, fullWorkspace, ["--break"]);
    if (!done.ok) throw new Error(`${done.title} did not work: ${done.output}`);
    breakStopped = done.title;
  }
  if (breakMode === "stop-container" && round === 1) {
    breakStopped = await breakOneContainer(project);
  }
  if (breakMode === "stop-victim" && round === 1 && exercise?.stopVictim) {
    const r = exercise.stopVictim({ labId, project, log: stdoutLog });
    breakStopped = r.stopped;
  }

  // Exercise runs BEFORE Prove it when we have a slug-specific hook and
  // we're not in a break-it mode that would compromise the lab. Attack
  // alerts are ours to check; the pack's own read-only checks run under
  // Prove it, below.
  let exerciseReport = null;
  if (exercise && !args.break) {
    exerciseReport = await runExerciseAndAssert({
      labId,
      project,
      round,
      exercise,
      args,
      screensDir,
    });
  }
  if (breakMode === "stop-agent" && round === 1 && exercise?.stopAgent) {
    const stop = exercise.stopAgent({ labId, project, log: stdoutLog });
    breakStopped = stop.stopped + " (agent only)";
    exerciseReport = await runExerciseAndAssert({
      labId,
      project,
      round,
      exercise,
      args,
      screensDir,
      expectNoAlerts: true,
    });
  }

  let stepResults = null;
  if (!exercise && !args.break && labSteps.length > 0) {
    stepResults = await playSteps(args.slug, fullWorkspace);
  }

  const verdict = await runChecks(page, args.proveSeconds);
  await take(page, screensDir, `r${round}-07-verdict`);
  const checksFailed = verdict === "Proven" ? [] : failedChecks(fullWorkspace);
  for (const line of checksFailed) stdoutLog(`[verdict] round ${round}: ${verdict}: ${line}`);
  if (args.keepOnFail && !args.break && (verdict !== "Proven" || (stepResults || []).some((s) => !s.ok))) {
    return keptLab({ round, lab_id: labId, project, verdict, checks_failed: checksFailed, before_break: null, steps: stepResults });
  }

  // Windows machines shut down one after another, each with minutes to finish.
  await stopLab(page, isVm ? 35 : 5);
  await take(page, screensDir, `r${round}-08-stopped`);

  // --leak before-destroy: create a labelled volume under this lab's
  // project BEFORE Destroy runs. LabForge's teardown
  // (docker_runtime._force_remove) will drop every resource with this
  // project's label, including the one we just created, so the leftover
  // check still sees nothing and the run passes.
  let leakedVolume = null;
  if (args.leak === "before-destroy" && round === 1) {
    leakedVolume = leakLabelledVolume(project, "before-destroy");
  }

  await destroyLab(page, isVm ? 45 : 2);
  await take(page, screensDir, `r${round}-09-destroyed`);

  // --leak after-destroy: create the labelled volume AFTER Destroy has
  // finished and BEFORE the leftover check. Nothing is going to clean it
  // now, so the check MUST catch it and the round MUST fail. This is how
  // the leftovers-detected CI job proves the leftover check works.
  if (args.leak === "after-destroy" && round === 1) {
    leakedVolume = leakLabelledVolume(project, "after-destroy");
  }

  const leftovers = isVm ? vmLeftovers(provider, workspaceDir) : dockerLeftovers(project);
  // Workspace folder of THIS lab only. The wsRoot may still hold folders of
  // other labs (another install, another id); we check only ours.
  const workspaceExists = fs.existsSync(path.join(wsRoot, workspaceDir));

  return {
    round,
    lab_id: labId,
    project,
    verdict,
    checks_failed: checksFailed,
    break_stopped: breakStopped,
    before_break: beforeBreak,
    leaked_volume: leakedVolume,
    leftovers,
    workspace_present_after_delete: workspaceExists,
    workspace_hits: workspaceExists ? [workspaceDir] : [],
    exercise: exerciseReport,
    steps: stepResults,
  };
}

// The report of a round that failed under --keep-on-fail: its machines stay up for someone to look at.
function keptLab(report) {
  stdoutLog(`[kept] round ${report.round} failed, lab ${report.lab_id} is left running`);
  return { ...report, kept: true, leftovers: {}, workspace_present_after_delete: false, workspace_hits: [] };
}

// Attack + reset + re-attack + assertion for a lab that has a slug-specific
// exercise module. The module decides what the attack looks like and what
// alert set the indexer must show. Resetting the attack and running it a
// second time proves the FIM watches still fire after userdel and sed -i
// replace /etc/passwd and /etc/sudoers.
async function runExerciseAndAssert({
  labId,
  project,
  round,
  exercise,
  args,
  screensDir,
  expectNoAlerts = false,
}) {
  const steps = [];
  try {
    const first = await exercise.runExercise({ labId, project, log: stdoutLog });
    await take(null, screensDir, `r${round}-ex1-attacked`);
    const alerts1 = await exercise.readAlerts({
      labId,
      project,
      attackStart: first.attackStart,
      log: stdoutLog,
    });
    const summary1 = exercise.summarizeAlerts(alerts1);
    steps.push({ step: "pass1", attack_start: first.attackStart, attack_end: first.attackEnd, summary: summary1 });
    if (expectNoAlerts) {
      if (summary1.missing.length === 0) {
        throw new Error(
          "break-it stop-agent: every required alert still arrived, which means stopping the Wazuh agent did not actually stop its telemetry.",
        );
      }
      return { pass: "expected no alerts; missing ok", steps };
    }
    if (summary1.missing.length > 0) {
      throw new Error(
        `pass 1 missing required alerts: ${summary1.missing.join(", ")}. Found: ${Object.keys(summary1.found).join(", ")}`,
      );
    }
    if (exercise.runReset) {
      await exercise.runReset({ labId, project, log: stdoutLog });
      await take(null, screensDir, `r${round}-ex2-reset`);
    }
    const second = await exercise.runExercise({ labId, project, log: stdoutLog });
    await take(null, screensDir, `r${round}-ex3-attacked-again`);
    const alerts2 = await exercise.readAlerts({
      labId,
      project,
      attackStart: second.attackStart,
      log: stdoutLog,
    });
    const summary2 = exercise.summarizeAlerts(alerts2);
    steps.push({ step: "pass2_after_reset", attack_start: second.attackStart, attack_end: second.attackEnd, summary: summary2 });
    const fimRequired = [
      "FIM /etc/passwd modified",
      "FIM /etc/sudoers modified",
    ];
    const fimMissing = fimRequired.filter((r) => summary2.missing.includes(r));
    if (fimMissing.length > 0) {
      throw new Error(
        `pass 2 (after reset) missing FIM alerts: ${fimMissing.join(", ")}`,
      );
    }
    return { pass: "ok", steps };
  } finally {
    try {
      exercise.stopAttacker();
    } catch {
      // ignore
    }
  }
}

async function main() {
  const args = parseArgs(process.argv);
  const repo = path.resolve(__dirname, "..", "..");
  if (!args.openCloseOnly && !args.name) {
    args.name = templateNameFromSlug(repo, args.slug);
  }
  // --run-dir: each invocation writes to its own time-stamped folder, so a
  // retry never overwrites the previous report's artifacts. The first Mac
  // failure couldn't be explained because the retry replaced its report.
  let runFolder = null;
  if (args.runDir) {
    const now = new Date().toISOString().replace(/[-:T.Z]/g, "").slice(0, 15);
    const slugPart = args.slug || "open-close";
    const leakPart = args.leak ? `-leak-${args.leak}` : "";
    const breakPart = args.break ? `-break-${args.break}` : "";
    runFolder = path.resolve(args.runDir, `${now}-${slugPart}${leakPart}${breakPart}`);
    mkdirp(runFolder);
    setDriverLogFile(path.join(runFolder, "driver.log"));
    args.out = path.join(runFolder, "run.json");
    args.screenshots = path.join(runFolder, "screens");
  }
  const screensDir = path.resolve(args.screenshots);
  mkdirp(screensDir);

  // The desktop package's bin/ensure-electron.js installs electron for apps/desktop.
  // We launch its own node_modules/.bin/electron against src/main.js so there is no
  // second copy of Electron. The test does not touch apps/desktop sources.
  const desktopDir = path.join(repo, "apps", "desktop");
  const electronBin = path.join(
    desktopDir,
    "node_modules",
    ".bin",
    process.platform === "win32" ? "electron.cmd" : "electron",
  );
  if (!fs.existsSync(electronBin)) {
    throw new Error(
      `electron is not installed at ${electronBin}. Run \"pnpm --filter @labforge/desktop exec node bin/ensure-electron.js\" first.`,
    );
  }

  // Linux CI has no display. Playwright's _electron.launch spawns the given
  // executablePath directly and expects it to print the devtools endpoint,
  // so we can't wrap it with xvfb-run. Start Xvfb ourselves and pass DISPLAY.
  let xvfb = null;
  const env = {
    ...process.env,
    LABFORGE_REPO: repo,
    LABFORGE_DESKTOP_DEBUG: "1",
  };
  if (
    process.platform === "linux" &&
    !process.env.DISPLAY &&
    !process.env.WAYLAND_DISPLAY
  ) {
    const display = ":99";
    xvfb = spawn("Xvfb", [display, "-screen", "0", "1440x900x24"], {
      stdio: ["ignore", "ignore", "pipe"],
      detached: true,
    });
    xvfb.unref();
    // Give Xvfb a moment to bind the socket before Electron tries to connect.
    await new Promise((r) => setTimeout(r, 1_000));
    env.DISPLAY = display;
  }

  const launchOpts = {
    executablePath: electronBin,
    args: [
      desktopDir,
      ...(process.platform === "linux" ? ["--no-sandbox"] : []),
    ],
    cwd: repo,
    env,
    timeout: 180_000,
  };

  // Docker-state snapshot BEFORE the test. We require every pre-existing
  // container, network (by name, so an engine restart's new bridge id
  // doesn't make the test fail) and volume to still be there afterwards.
  // --open-close-only skips Docker entirely.
  // Virtual machine labs don't need Docker; there the running machines are compared instead.
  const provider = args.openCloseOnly ? null : providerFromSlug(repo, args.slug);
  const dockerBefore = provider === "docker" ? dockerSnapshot() : null;
  const vmsBefore = provider && provider !== "docker" ? vmList(provider) : null;

  // We identify "our" processes by ancestry from the Electron main PID
  // (Playwright gives it to us). Every API, web-server and child we start
  // is a descendant, however its command line is spelled. recordedProcs
  // is filled just before cleanup — see captureOurProcesses().
  let electronPid = null;
  let recordedProcs = null;

  const started = Date.now();
  const report = {
    slug: args.slug,
    name: args.name,
    rounds: [],
    started_at: new Date(started).toISOString(),
    electron: process.platform,
    break_mode: args.break,
    open_close_only: args.openCloseOnly,
    require_not_proven: args.requireNotProven,
  };

  let app = null;
  let anyFailure = false;
  let cleanedUp = false;
  const writeReport = () => {
    try {
      fs.writeFileSync(args.out, JSON.stringify(report, null, 2));
    } catch {
      // The out dir may be gone on a very dirty exit.
    }
  };

  // Snapshot every process under the Electron app, and require an API
  // and a web-server among them. Must be called while the app is still
  // alive. Writes recordedProcs and sets anyFailure if the required ones
  // are not there — the point is to prove the straggler check could
  // actually see something, so "nothing left" isn't a false pass.
  function captureOurProcesses() {
    if (!electronPid) return;
    let procs;
    try {
      procs = listProcesses();
    } catch (err) {
      report.process_snapshot_error = String(err.message || err);
      anyFailure = true;
      return;
    }
    const tree = descendantsOf(procs, electronPid);
    const entries = [...tree.entries()].map(([pid, p]) => ({
      pid,
      ppid: p.ppid,
      start: p.start,
      cmd: p.cmd,
    }));
    const api = entries.find((p) => looksLikeApi(p.cmd));
    const web = entries.find((p) => looksLikeWeb(p.cmd));
    report.processes_recorded = entries;
    report.processes_api_before_close = api ? { pid: api.pid, start: api.start } : null;
    report.processes_web_before_close = web ? { pid: web.pid, start: web.start } : null;
    if (!api || !web) {
      report.process_presence_missing = [
        !api && "API (labforge_core.api.main:app)",
        !web && "web (next-server / next start / next/dist/bin/next)",
      ].filter(Boolean);
      anyFailure = true;
    }
    recordedProcs = entries;
  }

  // Close the app, kill Xvfb, then check the exact processes we recorded.
  // Any still alive (same pid AND same start time) is a straggler, which
  // fails the run whether or not we manage to kill it. Called from the
  // try/finally AND from SIGINT/SIGTERM so Ctrl+C leaves nothing behind.
  async function cleanup(reason) {
    if (cleanedUp) return;
    cleanedUp = true;
    if (reason) {
      process.stderr.write(`[labforge-e2e] cleanup: ${reason}\n`);
      report.cleanup_reason = reason;
    }
    // Capture descendants BEFORE close, if the main path didn't already.
    // On a SIGINT that fires mid-run we still want a presence check.
    if (!recordedProcs) captureOurProcesses();
    if (app) {
      try {
        await app.close();
      } catch {
        // ignore
      }
    }
    if (xvfb && xvfb.pid) {
      try {
        process.kill(-xvfb.pid, "SIGTERM");
      } catch {
        try {
          process.kill(xvfb.pid, "SIGTERM");
        } catch {
          // already gone
        }
      }
    }
    // Give the app a moment to propagate close through its child group.
    // services.js kills the uv / pnpm / next process groups; six seconds is
    // enough for even a cold open-close to settle.
    await new Promise((r) => setTimeout(r, 6_000));
    if (!recordedProcs || recordedProcs.length === 0) return;
    let after;
    try {
      after = listProcesses();
    } catch (err) {
      report.straggler_check_error = String(err.message || err);
      anyFailure = true;
      return;
    }
    const afterByPid = new Map(after.map((p) => [p.pid, p]));
    // A process from our recorded set is alive only if the SAME pid and
    // the SAME start time are in the current list. Different start time
    // means the pid was reused by an unrelated process.
    const stray = recordedProcs.filter((r) => {
      if (r.pid === electronPid) return false; // the Electron main pid is gone with app.close
      const now = afterByPid.get(r.pid);
      return now && now.start === r.start;
    });
    if (stray.length > 0) {
      report.stragglers_found = stray.map(
        (s) => `${s.pid} (started ${s.start}) ${s.cmd}`.trim(),
      );
      anyFailure = true;
      for (const s of stray) {
        try {
          process.kill(s.pid, "SIGTERM");
        } catch {
          // already gone
        }
      }
      await new Promise((r) => setTimeout(r, 5_000));
      let still;
      try {
        const nowList = listProcesses();
        const nowByPid = new Map(nowList.map((p) => [p.pid, p]));
        still = stray.filter((s) => {
          const now = nowByPid.get(s.pid);
          return now && now.start === s.start;
        });
      } catch {
        still = [];
      }
      for (const s of still) {
        try {
          process.kill(s.pid, process.platform === "win32" ? "SIGTERM" : "SIGKILL");
        } catch {
          // already gone
        }
      }
      if (still.length > 0) {
        report.stragglers_after_kill = still.map((s) => s.pid);
      }
    }
  }

  const onSignal = (sig) => {
    // Node runs listeners sequentially; the await inside cleanup is honoured
    // because we installed an async handler. Exit after cleanup finishes.
    cleanup(sig)
      .catch(() => undefined)
      .finally(() => {
        writeReport();
        process.exit(130);
      });
  };
  process.on("SIGINT", onSignal);
  process.on("SIGTERM", onSignal);

  try {
    app = await electron.launch(launchOpts);
    const proc = app.process();
    if (!proc || typeof proc.pid !== "number") {
      throw new Error("Playwright did not give us the Electron main pid");
    }
    electronPid = proc.pid;
    report.electron_pid = electronPid;
    // Chromium's own messages, such as a graphics process that crashed.
    const chromium = fs.createWriteStream(path.join(path.dirname(args.out), "electron-stderr.log"));
    proc.stderr.on("data", (d) => chromium.write(d));
    // What the app says, with the messages of its API and web server.
    const appLog = fs.createWriteStream(path.join(path.dirname(args.out), "electron-app.log"));
    proc.stdout.on("data", (d) => appLog.write(d));
    if (args.openCloseOnly) {
      const page = await waitForFirstReal(app, 420);
      await take(page, screensDir, "smoke-01-real-window");
      // Snapshot and presence-check the API + web BEFORE we start closing.
      // Finding nothing afterwards only counts if we found them here first.
      captureOurProcesses();
      report.rounds.push({ round: 1, lab_id: null, verdict: "skipped (open-close only)" });
    } else {
      for (let i = 1; i <= args.rounds; i++) {
        const r = await runOnce(app, args, screensDir, i, repo);
        report.rounds.push(r);
        const left =
          Object.values(r.leftovers).reduce((n, list) => n + list.length, 0);
        // Leftovers always fail the run. Even in --leak after-destroy mode,
        // where we WANT the check to catch our leaked volume: the driver
        // exits 1 because a leftover was found, which is the point.
        if (left > 0 || r.workspace_present_after_delete) {
          anyFailure = true;
        }
        if ([...(r.steps || []), ...(r.before_break?.steps || [])].some((step) => !step.ok)) {
          anyFailure = true;
        }
        if (r.before_break && r.before_break.verdict !== "Proven") {
          anyFailure = true;
        }
        if (args.leak === "after-destroy" && left === 0) {
          // We leaked a labelled volume after Destroy; the check should
          // have caught it. Not catching it is a different failure.
          anyFailure = true;
          report.leftover_required_missing = true;
        }
        if (args.requireNotProven) {
          // Break-it CI job: verdict MUST be Partly proven or Not proven.
          // Nothing-to-check and Proven both fail.
          if (!/^(Partly proven|Not proven)$/.test(r.verdict)) {
            anyFailure = true;
            report.require_not_proven_failed = r.verdict;
          }
        } else if (r.verdict !== "Proven") {
          anyFailure = true;
        }
        if (r.kept) {
          anyFailure = true;
          break;
        }
      }
      // Same presence check for full-lab runs: snapshot BEFORE close so
      // finding nothing in the after-list isn't a silent pass.
      captureOurProcesses();
    }
  } catch (err) {
    anyFailure = true;
    report.error = err && err.stack ? err.stack : String(err);
    if (app) {
      for (const w of app.windows()) {
        await take(w, screensDir, `failure-${Date.now()}`);
      }
    }
  } finally {
    await cleanup(null);
  }
  // Compare docker state to the pre-test snapshot. --open-close-only
  // skipped the before-snapshot, so skip here too.
  if (dockerBefore) {
    try {
      const dockerAfter = dockerSnapshot();
      const missing = snapshotDiff(dockerBefore, dockerAfter);
      const totalMissing =
        missing.containers.length + missing.networks.length + missing.volumes.length;
      report.docker_before_counts = {
        containers: dockerBefore.containers.length,
        networks: dockerBefore.networks.length,
        volumes: dockerBefore.volumes.length,
      };
      if (totalMissing > 0) {
        report.docker_resources_removed = missing;
        anyFailure = true;
      }
    } catch (err) {
      report.docker_snapshot_error = String(err.message || err);
      anyFailure = true;
    }
  }
  if (vmsBefore) {
    try {
      const after = vmList(provider);
      const gone = vmsBefore.filter((m) => !after.includes(m));
      if (gone.length > 0) {
        report.machines_removed = gone;
        anyFailure = true;
      }
    } catch (err) {
      report.machine_list_error = String(err.message || err);
      anyFailure = true;
    }
  }
  report.ended_at = new Date().toISOString();
  report.seconds = Math.round((Date.now() - started) / 1000);
  // Pull the desktop log into the run folder so a failed run keeps it.
  if (runFolder) {
    const candidates = [];
    if (process.platform === "darwin") {
      candidates.push(path.join(process.env.HOME || "", "Library/Application Support/LabForge/labforge-desktop.log"));
      candidates.push(path.join(process.env.HOME || "", "Library/Application Support/@labforge/desktop/labforge-desktop.log"));
    } else if (process.platform === "win32") {
      candidates.push(path.join(process.env.APPDATA || "", "LabForge/labforge-desktop.log"));
      candidates.push(path.join(process.env.APPDATA || "", "@labforge/desktop/labforge-desktop.log"));
    } else {
      candidates.push(path.join(process.env.HOME || "", ".config/LabForge/labforge-desktop.log"));
      candidates.push(path.join(process.env.HOME || "", ".config/@labforge/desktop/labforge-desktop.log"));
    }
    for (const src of candidates) {
      if (src && fs.existsSync(src)) {
        try {
          fs.copyFileSync(src, path.join(runFolder, "labforge-desktop.log"));
          break;
        } catch {
          // ignore
        }
      }
    }
    report.run_folder = runFolder;
  }
  writeReport();
  process.stdout.write(JSON.stringify(report, null, 2) + "\n");
  if (runFolder) process.stdout.write(`run_folder=${runFolder}\n`);
  process.exit(anyFailure ? 1 : 0);
}

main().catch((err) => {
  process.stderr.write((err && err.stack ? err.stack : String(err)) + "\n");
  process.exit(1);
});

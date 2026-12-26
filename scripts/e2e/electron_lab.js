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
 *     [--break stop-container]
 *
 * Exits 0 only when every round reaches the clean state.
 */

"use strict";

const { _electron: electron } = require("playwright-core");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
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
    openCloseOnly: false,
    // For the CI "leftovers-detected" job: leak a labelled volume under this
    // lab's own compose project just before Destroy, so we can prove the
    // leftover check FAILS when it should.
    leakAfter: false,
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
    else if (a === "--break") out.break = next();
    else if (a === "--require-not-proven") out.requireNotProven = true;
    else if (a === "--open-close-only") out.openCloseOnly = true;
    else if (a === "--leak-after") out.leakAfter = true;
    else if (a === "--help" || a === "-h") {
      process.stdout.write(
        "node electron_lab.js --slug <id> [--name <name>] [--rounds 2]\n" +
          "  [--break stop-container] [--require-not-proven]\n" +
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

// Read every running process on this machine. Each entry is {pid, cmd},
// where cmd is the full command line as spelled by ps / PowerShell. Throws
// if the list can't be read, so the test fails rather than silently passing.
function listProcesses() {
  if (process.platform === "win32") {
    // PowerShell's Get-CimInstance returns ProcessId + CommandLine. PID is a
    // UInt32, CommandLine is nullable (null for some kernel-protected processes).
    const r = spawnSync(
      "powershell",
      [
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "Get-CimInstance Win32_Process | " +
          "Select-Object ProcessId,CommandLine | " +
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
      .map((o) => ({ pid: o.ProcessId, cmd: String(o.CommandLine || "") }));
  }
  // Mac and Linux: ps -eo pid=,command= prints "<pid> <command line>" per row.
  const r = sh("ps", ["-eo", "pid=,command="]);
  if (r.code !== 0 || !r.stdout) {
    throw new Error(
      "Could not read the process list via `ps -eo pid=,command=`. " +
        "exit=" + r.code + " stderr: " + r.stderr.slice(0, 400),
    );
  }
  return r.stdout
    .split("\n")
    .map((line) => {
      const trimmed = line.trim();
      const m = /^(\d+)\s+(.*)$/.exec(trimmed);
      if (!m) return null;
      return { pid: Number(m[1]), cmd: m[2] };
    })
    .filter(Boolean);
}

// Names we recognize as LabForge's own child processes (the ones spawned by
// apps/desktop/src/services.js on behalf of the Electron app): the API's
// uvicorn, pnpm's "next start" wrapper, and Next.js's own next-server
// worker. The old regex also matched "/electron" and swept up every other
// Electron app that happened to be running (VS Code, among others). We
// now identify our own processes by name alone, and for uvicorn require
// the command line to mention THIS checkout's path so two LabForge
// checkouts running at once never step on each other.
const LABFORGE_PROC_RE =
  /labforge_core\.api\.main:app|\bnext start\b|^next-server\s+\(v/m;

function labforgeShapedPids(procs, repoPath) {
  const own = process.pid;
  return new Set(
    procs
      .filter((p) => LABFORGE_PROC_RE.test(p.cmd))
      .filter((p) => !/\bgrep\b/.test(p.cmd))
      .filter((p) => p.pid !== own)
      .filter((p) => {
        if (/labforge_core\.api\.main:app/.test(p.cmd)) {
          return !repoPath || p.cmd.includes(repoPath);
        }
        // "next start" and "next-server" may not carry an absolute path on
        // their command line. For those we rely on the before-snapshot in
        // main() to skip anything that was already there when we started.
        return true;
      })
      .map((p) => p.pid),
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
  const matches = entries.filter((e) => e.includes(String(labId)));
  if (matches.length === 0) {
    throw new Error(
      `no workspace under ${wsRoot} mentions lab id ${labId}; cannot read .labforge-project`,
    );
  }
  if (matches.length > 1) {
    throw new Error(
      `more than one workspace under ${wsRoot} mentions lab id ${labId}: ${matches.join(", ")}`,
    );
  }
  const projectFile = path.join(wsRoot, matches[0], ".labforge-project");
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

// Full docker-state snapshot, used to catch cleanup that touches resources
// which belong to ANOTHER project. Returns three lists of ids/names.
function dockerSnapshot() {
  const containers = sh("docker", ["ps", "-a", "--format", "{{.ID}}"]).stdout
    .split("\n").map((s) => s.trim()).filter(Boolean);
  const networks = sh("docker", ["network", "ls", "--format", "{{.ID}}"]).stdout
    .split("\n").map((s) => s.trim()).filter(Boolean);
  const volumes = sh("docker", ["volume", "ls", "--format", "{{.Name}}"]).stdout
    .split("\n").map((s) => s.trim()).filter(Boolean);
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
  } catch {
    // The window can be gone after Destroy. Not a failure of the step.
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
  // The card for the right template shows the template name as a heading.
  const card = page.locator("li", { has: page.getByText(name, { exact: false }) }).first();
  await card.waitFor({ state: "visible", timeout: 20_000 });
  await card.getByRole("button", { name: "Use template" }).click();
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
  await page.getByRole("button", { name: /Start lab/i }).click();
  // A successful start navigates to /monitor/<id>.
  await page.waitForURL(/\/monitor\/\d+/, { timeout: seconds * 1000 });
  const m = /\/monitor\/(\d+)/.exec(page.url());
  if (!m) throw new Error("monitor URL did not arrive");
  return Number(m[1]);
}

// Wait for the lab's StatusBadge to say Running. Partial, Starting, Building,
// Failed and Stopped are NOT good enough: if the badge stays non-running until
// the time limit, we fail and include the last state we saw in the error.
// StatusBadge renders <span data-state="running">Running</span>; we read the
// attribute rather than the English word so we don't match template titles.
async function waitForRunning(page, seconds) {
  const deadline = Date.now() + seconds * 1000;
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
    await new Promise((r) => setTimeout(r, 5_000));
  }
  throw new Error(
    `Lab did not reach Running within ${seconds}s. Last status badge(s): ${lastState}`,
  );
}

async function runChecks(page, seconds) {
  const btn = page.getByRole("button", { name: /^Run the checks$|^Run again$/ });
  await btn.click();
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

async function stopLab(page) {
  // Stop also uses window.confirm — accept before the click.
  page.once("dialog", (d) => d.accept().catch(() => undefined));
  await page.getByRole("button", { name: /^Stop$/ }).click();
  // Wait for the toast or the header's Start/Resume button to come back.
  await page
    .getByRole("button", { name: /Start|Resume|Retry start/ })
    .waitFor({ state: "visible", timeout: 5 * 60 * 1000 });
}

async function destroyLab(page) {
  // Open the kebab, click "Destroy lab", accept the confirm, wait for /labs.
  page.once("dialog", (d) => d.accept().catch(() => undefined));
  await page.getByRole("button", { name: "More lab actions" }).click();
  await page.getByRole("menuitem", { name: "Destroy lab" }).click();
  await page.waitForURL(/\/labs(\?|#|$)/, { timeout: 2 * 60 * 1000 });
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

// Leak a labelled volume under this lab's project, so a CI job can prove
// the leftover check does fail when it should. Used by --leak-after only.
function leakLabelledVolume(project) {
  const name = `${project}_leaked-test-volume`;
  sh("docker", [
    "volume",
    "create",
    "--label",
    `com.docker.compose.project=${project}`,
    name,
  ]);
  return name;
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

  await waitForRunning(page, args.buildSeconds);
  await take(page, screensDir, `r${round}-06-running`);

  // Read THIS lab's exact compose project name. Fail the test if we can't.
  const wsRoot = process.env.LABFORGE_WORKSPACE_ROOT || "/tmp/labforge-workspaces";
  const { project, workspace: workspaceDir } = readLabProject(labId, wsRoot);

  let breakStopped = null;
  if (args.break === "stop-container" && round === 1) {
    breakStopped = await breakOneContainer(project);
  }

  const verdict = await runChecks(page, args.proveSeconds);
  await take(page, screensDir, `r${round}-07-verdict`);

  await stopLab(page);
  await take(page, screensDir, `r${round}-08-stopped`);

  // --leak-after: before Destroy, create a labelled volume under this
  // lab's project. Destroy must still remove it; if it doesn't, the
  // leftover check below fails. This is how the CI "leftovers-detected"
  // job proves the leftover check does fail when it should.
  let leakedVolume = null;
  if (args.leakAfter && round === 1) {
    leakedVolume = leakLabelledVolume(project);
  }

  await destroyLab(page);
  await take(page, screensDir, `r${round}-09-destroyed`);

  const leftovers = dockerLeftovers(project);
  // Workspace folder of THIS lab only. The wsRoot may still hold folders of
  // other labs (another install, another id); we check only ours.
  const workspaceExists = fs.existsSync(path.join(wsRoot, workspaceDir));

  return {
    round,
    lab_id: labId,
    project,
    verdict,
    break_stopped: breakStopped,
    leaked_volume: leakedVolume,
    leftovers,
    workspace_present_after_delete: workspaceExists,
    workspace_hits: workspaceExists ? [workspaceDir] : [],
  };
}

async function main() {
  const args = parseArgs(process.argv);
  const repo = path.resolve(__dirname, "..", "..");
  if (!args.openCloseOnly && !args.name) {
    args.name = templateNameFromSlug(repo, args.slug);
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

  // Record LabForge-shaped processes that existed BEFORE we start the app, so
  // we can tell ours apart from a pre-existing dev server and only kill ours.
  // listProcesses() throws if the process list can't be read on any platform.
  // Pass the repo path: a uvicorn process whose command line doesn't mention
  // this checkout belongs to another install and is not ours.
  const before = labforgeShapedPids(listProcesses(), repo);

  // Full Docker-state snapshot BEFORE the test. We require every container,
  // network and volume that was there to still be there afterwards. This
  // catches a cleanup bug that would stop another LabForge install's
  // resources (what the Windows agent hit: six lf1- volumes from older
  // labs reported as leftovers of this one).
  const dockerBefore = dockerSnapshot();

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

  // Close the app, kill Xvfb and kill only the LabForge-shaped processes WE
  // started. Called from the try/finally AND from SIGINT/SIGTERM so Ctrl+C
  // leaves nothing behind.
  async function cleanup(reason) {
    if (cleanedUp) return;
    cleanedUp = true;
    if (reason) {
      process.stderr.write(`[labforge-e2e] cleanup: ${reason}\n`);
      report.cleanup_reason = reason;
    }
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
    // Give the app a moment to propagate SIGTERM through its child group.
    // services.js kills the uv / pnpm / next process groups; six seconds is
    // enough for even a cold open-close to settle, and still short enough to
    // catch real leaks.
    await new Promise((r) => setTimeout(r, 6_000));
    let after;
    try {
      after = listProcesses();
    } catch (err) {
      // Not being able to list after the app closes is itself a failure.
      report.straggler_check_error = String(err.message || err);
      anyFailure = true;
      return;
    }
    const strayPids = [...labforgeShapedPids(after, repo)].filter(
      (p) => !before.has(p),
    );
    if (strayPids.length > 0) {
      report.stragglers_found = strayPids.map((p) => {
        const row = after.find((o) => o.pid === p);
        return row ? `${p} ${row.cmd}`.trim() : String(p);
      });
      // A straggler is a test failure, whether or not we manage to kill it.
      anyFailure = true;
      for (const p of strayPids) {
        try {
          process.kill(p, "SIGTERM");
        } catch {
          // already gone
        }
      }
      await new Promise((r) => setTimeout(r, 5_000));
      let still;
      try {
        still = labforgeShapedPids(listProcesses(), repo);
      } catch {
        still = new Set();
      }
      const stubborn = strayPids.filter((p) => still.has(p));
      for (const p of stubborn) {
        try {
          process.kill(p, process.platform === "win32" ? "SIGTERM" : "SIGKILL");
        } catch {
          // already gone
        }
      }
      if (stubborn.length > 0) {
        report.stragglers_after_kill = stubborn;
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
    if (args.openCloseOnly) {
      const page = await waitForFirstReal(app, 420);
      await take(page, screensDir, "smoke-01-real-window");
      report.rounds.push({ round: 1, lab_id: null, verdict: "skipped (open-close only)" });
    } else {
      for (let i = 1; i <= args.rounds; i++) {
        const r = await runOnce(app, args, screensDir, i, repo);
        report.rounds.push(r);
        const left =
          r.leftovers.containers.length +
          r.leftovers.networks.length +
          r.leftovers.volumes.length;
        if (left > 0 || r.workspace_present_after_delete) {
          anyFailure = true;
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
      }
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
  // Compare docker state to the pre-test snapshot. Anything that was there
  // before and is not there now means our cleanup touched another project.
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
  report.ended_at = new Date().toISOString();
  report.seconds = Math.round((Date.now() - started) / 1000);
  writeReport();
  process.stdout.write(JSON.stringify(report, null, 2) + "\n");
  process.exit(anyFailure ? 1 : 0);
}

main().catch((err) => {
  process.stderr.write((err && err.stack ? err.stack : String(err)) + "\n");
  process.exit(1);
});

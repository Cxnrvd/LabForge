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
// apps/desktop/src/services.js on behalf of the Electron app). These match
// on Windows, Mac and Linux.
const LABFORGE_PROC_RE =
  /labforge_core\.api\.main:app|next-server|\bnext start\b|[\\\/]electron(?:\.exe)?\b/i;

function labforgeShapedPids(procs) {
  const own = process.pid;
  return new Set(
    procs
      .filter((p) => LABFORGE_PROC_RE.test(p.cmd))
      .filter((p) => !/\bgrep\b/.test(p.cmd))
      .filter((p) => p.pid !== own)
      .map((p) => p.pid),
  );
}

function dockerLeftovers(labId) {
  const needle = `lf${labId}-`;
  const containers = sh("docker", [
    "ps",
    "-a",
    "--format",
    "{{.Names}}",
  ]).stdout
    .split("\n")
    .filter((n) => n.startsWith(needle));
  const networks = sh("docker", ["network", "ls", "--format", "{{.Name}}"])
    .stdout.split("\n")
    .filter((n) => n.startsWith(needle));
  const volumes = sh("docker", ["volume", "ls", "--format", "{{.Name}}"])
    .stdout.split("\n")
    .filter((n) => n.startsWith(needle));
  return { containers, networks, volumes };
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

async function breakOneContainer(labId) {
  // Stop ONE lf<id>- container so Prove it has something to notice.
  const names = sh("docker", ["ps", "--format", "{{.Names}}"])
    .stdout.split("\n")
    .filter((n) => n.startsWith(`lf${labId}-`));
  if (names.length === 0) return null;
  // Pick the first — any one is enough to break the lab.
  sh("docker", ["stop", names[0]]);
  return names[0];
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

  let breakStopped = null;
  if (args.break === "stop-container" && round === 1) {
    breakStopped = await breakOneContainer(labId);
  }

  const verdict = await runChecks(page, args.proveSeconds);
  await take(page, screensDir, `r${round}-07-verdict`);

  await stopLab(page);
  await take(page, screensDir, `r${round}-08-stopped`);

  await destroyLab(page);
  await take(page, screensDir, `r${round}-09-destroyed`);

  const leftovers = dockerLeftovers(labId);
  // Any file or folder under the workspace root whose name mentions this lab
  // id is a leftover. LabForge uses the workspace name inside; this is a
  // deliberately broad match so we never miss one.
  const wsRoot = process.env.LABFORGE_WORKSPACE_ROOT || "/tmp/labforge-workspaces";
  const workspaceHits = [];
  try {
    const entries = fs.readdirSync(wsRoot);
    for (const e of entries) {
      if (e.includes(String(labId))) workspaceHits.push(e);
    }
  } catch {
    // workspace root may not exist yet; that is fine
  }
  const workspaceExists = workspaceHits.length > 0;

  return {
    round,
    lab_id: labId,
    verdict,
    break_stopped: breakStopped,
    leftovers,
    workspace_present_after_delete: workspaceExists,
    workspace_hits: workspaceHits,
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
  const before = labforgeShapedPids(listProcesses());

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
    const strayPids = [...labforgeShapedPids(after)].filter(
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
        still = labforgeShapedPids(listProcesses());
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

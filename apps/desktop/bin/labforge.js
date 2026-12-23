#!/usr/bin/env node
// `labforge` on PATH: opens the desktop shell against the real services, or runs a subset.
// Flags:
//   --attach    attach the desktop window to services already running on this machine
//   --api-only  start only the FastAPI service (no Next.js, no window)
//   --web-only  start only the Next.js app (no FastAPI, no window)
//   --no-ui     start both services without opening a window (headless, prints the URL)
//   --dev       pass through to the desktop shell's Next.js dev mode
//   --verbose   stream subprocess output to this terminal
//   -h / --help print this usage and exit 0
// pid tracking: SIGINT, SIGTERM and SIGHUP from this process kill every child it started, so
// closing the terminal closes LabForge too.

const { spawn } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");

const IS_WIN = process.platform === "win32";

const ROOT = path.resolve(__dirname, "..", "..", "..");
const DESKTOP = path.resolve(__dirname, "..");
const API = path.join(ROOT, "apps", "api");
const WEB = path.join(ROOT, "apps", "web");

const ARGS = process.argv.slice(2);
const FLAGS = new Set(ARGS.filter((a) => a.startsWith("--") || a === "-h"));
const HELP = FLAGS.has("--help") || FLAGS.has("-h");
const VERBOSE = FLAGS.has("--verbose");

function usage() {
  const lines = [
    "labforge - open LabForge like an app",
    "",
    "Usage:",
    "  labforge                open the desktop window with both services",
    "  labforge --attach       open the window and attach to services already running",
    "  labforge --api-only     run only the FastAPI service on :8100",
    "  labforge --web-only     run only the Next.js app on :3000",
    "  labforge --no-ui        run both services without a window (prints the URL)",
    "  labforge --dev          desktop window with the Next.js dev server",
    "  labforge --verbose      stream subprocess output to this terminal",
    "  labforge -h             print this usage",
    "",
    "The command sits in apps/desktop. Link it on PATH:",
    "  cd apps/desktop",
    "  pnpm link --global          # pnpm 9 and earlier",
    "  pnpm add -g link:.          # pnpm 10 and later",
    "and then run it from anywhere.",
  ];
  process.stdout.write(lines.join("\n") + "\n");
}

if (HELP) {
  usage();
  process.exit(0);
}

const children = new Set();
let shuttingDown = false;

// Shell-quote one Windows argument. cmd.exe keeps arguments wrapped in double quotes verbatim
// except for " and ^, so escape those. Everything else passes through cleanly, and our args in
// this file are simple path/flag text, so this is a safe-enough quoter for them.
function quoteWinArg(a) {
  const s = String(a);
  if (s === "") return '""';
  if (!/[\s"^&|<>%!]/.test(s)) return s;
  return '"' + s.replace(/\^/g, "^^").replace(/"/g, '^"') + '"';
}

function spawnChild(label, cmd, args, cwd, env) {
  const stdio = VERBOSE ? "inherit" : ["ignore", "pipe", "pipe"];
  // On Windows, build the whole command as one string and pass no args array. Node's DEP0190
  // warns against mixing shell:true with an args array (it joins without escaping). shell:true
  // itself we still need so .cmd shims like pnpm.cmd and uv.cmd resolve.
  const child = IS_WIN
    ? spawn([quoteWinArg(cmd), ...args.map(quoteWinArg)].join(" "), {
        cwd, env: { ...process.env, ...env }, stdio, shell: true, windowsHide: true,
      })
    : spawn(cmd, args, { cwd, env: { ...process.env, ...env }, stdio });
  children.add(child);
  child.on("exit", (code, signal) => {
    children.delete(child);
    if (shuttingDown) return;
    if (code !== 0 && code !== null) {
      process.stderr.write(`${label} exited with code ${code}; shutting down.\n`);
      shutdown(1);
    } else if (signal) {
      process.stderr.write(`${label} was killed by ${signal}; shutting down.\n`);
      shutdown(1);
    }
  });
  return child;
}

function shutdown(code) {
  if (shuttingDown) return;
  shuttingDown = true;
  for (const c of children) {
    try {
      if (IS_WIN && c.pid) {
        // With shell: true, c is cmd.exe; c.kill() only kills the shell, not the real
        // python / node under it. taskkill /T walks the process tree, /F is force.
        spawn("taskkill", ["/pid", String(c.pid), "/T", "/F"], { stdio: "ignore" });
      } else {
        c.kill("SIGTERM");
      }
    } catch {}
  }
  setTimeout(() => process.exit(code ?? 0), 500);
}

for (const sig of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(sig, () => shutdown(0));
}

function ensureDir(dir, label) {
  if (!fs.existsSync(dir)) {
    process.stderr.write(`${label} not found at ${dir}. Are you running inside the LabForge repo?\n`);
    process.exit(1);
  }
}

function runApi() {
  ensureDir(API, "apps/api");
  return spawnChild("api", "uv", ["run", "uvicorn", "labforge_core.api.main:app", "--host", "127.0.0.1", "--port", "8100"], API, {});
}

function waitForUrl(url, label, seconds = 60) {
  return new Promise((resolve) => {
    const deadline = Date.now() + seconds * 1000;
    const tick = () => {
      if (shuttingDown) return resolve(false);
      const req = http.get(url, (res) => { res.resume(); resolve(true); });
      req.on("error", () => {
        if (Date.now() > deadline) {
          process.stderr.write(`${label} did not answer at ${url} within ${seconds}s.\n`);
          return resolve(false);
        }
        setTimeout(tick, 500);
      });
      req.setTimeout(1500, () => req.destroy(new Error("timeout")));
    };
    tick();
  });
}

function runWeb() {
  ensureDir(WEB, "apps/web");
  return spawnChild("web", "pnpm", ["-s", "dev"], WEB, { NEXT_PUBLIC_API_BASE: "http://127.0.0.1:8100" });
}

function runDesktop(extra) {
  ensureDir(DESKTOP, "apps/desktop");
  const args = ["bin/ensure-electron.js"];
  const electron = spawn(process.execPath, args, { cwd: DESKTOP, stdio: VERBOSE ? "inherit" : "ignore" });
  children.add(electron);
  electron.on("error", (err) => { process.stderr.write(`ensure-electron failed: ${err.message}\n`); shutdown(1); });
  electron.on("exit", (code) => {
    children.delete(electron);
    if (code !== 0) {
      process.stderr.write("ensure-electron failed; run `pnpm -C apps/desktop smoke` for details.\n");
      shutdown(1);
      return;
    }
    // Same DEP0190-safe pattern as spawnChild: one string on Windows, args array elsewhere.
    const pnpmArgs = ["-s", "start", ...extra];
    const shell = IS_WIN
      ? spawn([quoteWinArg("pnpm"), ...pnpmArgs.map(quoteWinArg)].join(" "), {
          cwd: DESKTOP, stdio: VERBOSE ? "inherit" : "ignore", shell: true, windowsHide: true,
        })
      : spawn("pnpm", pnpmArgs, { cwd: DESKTOP, stdio: VERBOSE ? "inherit" : "ignore" });
    children.add(shell);
    shell.on("error", (err) => { process.stderr.write(`pnpm start failed: ${err.message}\n`); shutdown(1); });
    shell.on("exit", (code) => {
      children.delete(shell);
      shutdown(code ?? 0);
    });
  });
}

async function main() {
  if (FLAGS.has("--api-only")) {
    runApi();
    const ok = await waitForUrl("http://127.0.0.1:8100/api/v1/health", "FastAPI", 90);
    if (!ok) return shutdown(1);
    process.stdout.write("FastAPI on http://127.0.0.1:8100 (Ctrl-C to stop)\n");
    return;
  }
  if (FLAGS.has("--web-only")) {
    runWeb();
    const ok = await waitForUrl("http://127.0.0.1:3000", "Next.js", 90);
    if (!ok) return shutdown(1);
    process.stdout.write("Next.js on http://127.0.0.1:3000 (Ctrl-C to stop)\n");
    return;
  }
  if (FLAGS.has("--no-ui")) {
    runApi();
    runWeb();
    const apiOk = await waitForUrl("http://127.0.0.1:8100/api/v1/health", "FastAPI", 90);
    const webOk = apiOk && await waitForUrl("http://127.0.0.1:3000", "Next.js", 90);
    if (!apiOk || !webOk) return shutdown(1);
    process.stdout.write("FastAPI on 8100, Next.js on 3000 (Ctrl-C to stop both)\n");
    return;
  }
  if (FLAGS.has("--attach")) {
    runDesktop([]);
    return;
  }
  runApi();
  runWeb();
  // Tell Electron to attach to the stack we just started instead of spawning its own
  // (which used to double up: two uvicorns, two next starts, two sets of ports).
  process.env.LABFORGE_API_URL = process.env.LABFORGE_API_URL || "http://127.0.0.1:8100";
  process.env.LABFORGE_WEB_URL = process.env.LABFORGE_WEB_URL || "http://127.0.0.1:3000";
  const apiOk = await waitForUrl(process.env.LABFORGE_API_URL + "/api/v1/health", "FastAPI", 90);
  const webOk = apiOk && await waitForUrl(process.env.LABFORGE_WEB_URL, "Next.js", 90);
  if (!apiOk || !webOk) return shutdown(1);
  runDesktop(FLAGS.has("--dev") ? ["--", "--dev"] : []);
}

if (require.main === module) main().catch((err) => { process.stderr.write(String(err && err.stack || err) + "\n"); shutdown(1); });

module.exports = { children, shutdown, main };

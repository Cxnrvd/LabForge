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
const net = require("node:net");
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
    "  labforge --dev          desktop window with Electron dev-mode (devtools open)",
    "  labforge --web-dev      serve the Next.js app from the dev server (hot reload)",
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
  // Non-verbose piped stdout/stderr that nobody reads will deadlock the child once the OS
  // pipe buffer fills (~64 KB on Windows). Uvicorn's access log on a busy API fills that
  // in minutes, and the next log write blocks inside StreamHandler.flush, freezing the
  // event loop and making :8100 look hung while still LISTENING. "ignore" sends both
  // streams to /dev/null in the child without allocating a pipe, so there is nothing to
  // back up. --verbose keeps "inherit" for debugging.
  const stdio = VERBOSE ? "inherit" : "ignore";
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

// Two phase readiness:
//   phase 1: TCP connect to the port, retrying every 500 ms. This is enough to tell that
//            `pnpm dev` or uvicorn is listening; `pnpm dev` only compiles on a real request,
//            so probing GET / here used to trigger (and then abort) a 30 s+ compile.
//   phase 2: one long GET to confirm the server answers, with a generous 60 s per-request
//            timeout so the first `next dev` compile can finish.
function waitForUrl(url, label, seconds = 180) {
  const u = new URL(url);
  const port = Number(u.port) || (u.protocol === "https:" ? 443 : 80);
  const host = u.hostname;
  const path = u.pathname + (u.search || "") || "/";
  const deadline = Date.now() + seconds * 1000;
  return new Promise((resolve) => {
    const giveUp = () => {
      process.stderr.write(`${label} did not answer at ${url} within ${seconds}s.\n`);
      resolve(false);
    };
    const tcpTick = () => {
      if (shuttingDown) return resolve(false);
      if (Date.now() > deadline) return giveUp();
      const sock = net.connect({ host, port });
      let settled = false;
      const done = (ok) => {
        if (settled) return;
        settled = true;
        try { sock.destroy(); } catch { /* ignored */ }
        if (ok) return httpOnce();
        setTimeout(tcpTick, 500);
      };
      sock.once("connect", () => done(true));
      sock.once("error", () => done(false));
      sock.setTimeout(1000, () => done(false));
    };
    const httpOnce = () => {
      if (shuttingDown) return resolve(false);
      const req = http.get(url, (res) => { res.resume(); resolve(true); });
      req.on("error", () => {
        if (Date.now() > deadline) return giveUp();
        setTimeout(tcpTick, 500);
      });
      // Give the first-request compile up to the whole remaining budget.
      req.setTimeout(Math.max(10000, deadline - Date.now()), () => req.destroy(new Error("timeout")));
    };
    tcpTick();
  });
}

// Watched source paths for the production-build-freshness check. Same list as
// apps/desktop/src/services.js; keep them in sync.
const WEB_WATCH = ["app", "components", "lib", "styles", "public", "package.json", "next.config.ts", "next.config.js", "next.config.mjs", "tsconfig.json"];

function latestWebMtime() {
  let newest = 0;
  const visit = (p) => {
    let st;
    try { st = fs.statSync(p); } catch { return; }
    if (st.isDirectory()) {
      let kids;
      try { kids = fs.readdirSync(p); } catch { return; }
      for (const k of kids) {
        if (k === "node_modules" || k === ".next" || k.startsWith(".")) continue;
        visit(path.join(p, k));
      }
    } else if (st.mtimeMs > newest) {
      newest = st.mtimeMs;
    }
  };
  for (const item of WEB_WATCH) visit(path.join(WEB, item));
  return newest;
}

function webNeedsRebuild() {
  const buildId = path.join(WEB, ".next", "BUILD_ID");
  if (!fs.existsSync(buildId)) return true;
  const stamp = path.join(WEB, ".next", ".labforge-source-mtime");
  let stamped = 0;
  try { stamped = Number(fs.readFileSync(stamp, "utf8").split("\n")[0].trim()) || 0; } catch { /* no stamp yet */ }
  return !stamped || latestWebMtime() > stamped + 1000;
}

function stampWebBuild() {
  // Line 1: latest source mtime. Line 2: the API URL baked into the production build, so a
  // later labforge run with a different API URL triggers a rebuild.
  const stamp = path.join(WEB, ".next", ".labforge-source-mtime");
  try { fs.writeFileSync(stamp, `${latestWebMtime()}\n${WEB_API_URL}\n`, "utf8"); } catch { /* best effort */ }
}

// The web app's next.config bakes LABFORGE_API_URL into the production build's /api/*
// rewrite target. Without this, the build default is http://127.0.0.1:8000 and /api/*
// hits a 500 at 3000 when the user opens the UI in a browser against --no-ui or
// --web-only (the Electron proxy was the only path that worked because Electron
// forwarded /api/* itself). Set it once here for build, start and dev.
const WEB_API_URL = "http://127.0.0.1:8100";
const WEB_ENV = { NEXT_PUBLIC_API_BASE: WEB_API_URL, LABFORGE_API_URL: WEB_API_URL };

function runWebDev() {
  ensureDir(WEB, "apps/web");
  return spawnChild("web", "pnpm", ["-s", "dev"], WEB, WEB_ENV);
}

function runWebProd() {
  ensureDir(WEB, "apps/web");
  return spawnChild("web", "pnpm", ["exec", "next", "start", "-H", "127.0.0.1", "-p", "3000"], WEB, WEB_ENV);
}

// Rebuild when the baked API URL in the stamp no longer matches the one we would bake now
// (a later change to WEB_API_URL would otherwise ship a stale rewrite without a rebuild).
function webStampMatches() {
  const stamp = path.join(WEB, ".next", ".labforge-source-mtime");
  try {
    const body = fs.readFileSync(stamp, "utf8").trim().split("\n");
    const bakedUrl = body[1] || "";
    return bakedUrl === WEB_API_URL;
  } catch { return false; }
}

async function buildWebIfStale() {
  if (!webNeedsRebuild() && webStampMatches()) return true;
  process.stdout.write("Building the interface (first start only, a minute or two)...\n");
  const b = spawnChild("web-build", "pnpm", ["exec", "next", "build"], WEB, WEB_ENV);
  return new Promise((resolve) => {
    b.on("exit", (code) => {
      if (code === 0) {
        stampWebBuild();
        resolve(true);
      } else {
        process.stderr.write("Interface build failed; run `pnpm -C apps/web build` for details.\n");
        resolve(false);
      }
    });
  });
}

// Default: production build + next start. Dev-mode hot-reload with --web-dev.
async function runWeb({ dev = false } = {}) {
  if (dev) return runWebDev();
  const ok = await buildWebIfStale();
  if (!ok) return null;
  return runWebProd();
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
  const webDev = FLAGS.has("--web-dev");
  if (FLAGS.has("--web-only")) {
    const w = await runWeb({ dev: webDev });
    if (!w) return shutdown(1);
    const ok = await waitForUrl("http://127.0.0.1:3000", "Next.js");
    if (!ok) return shutdown(1);
    process.stdout.write("Next.js on http://127.0.0.1:3000 (Ctrl-C to stop)\n");
    return;
  }
  if (FLAGS.has("--no-ui")) {
    runApi();
    const w = await runWeb({ dev: webDev });
    if (!w) return shutdown(1);
    const apiOk = await waitForUrl("http://127.0.0.1:8100/api/v1/health", "FastAPI");
    const webOk = apiOk && await waitForUrl("http://127.0.0.1:3000", "Next.js");
    if (!apiOk || !webOk) return shutdown(1);
    process.stdout.write("FastAPI on 8100, Next.js on 3000 (Ctrl-C to stop both)\n");
    return;
  }
  if (FLAGS.has("--attach")) {
    // Reuse a stack already running on 8100 / 3000 instead of spawning a second one.
    process.env.LABFORGE_API_URL = process.env.LABFORGE_API_URL || "http://127.0.0.1:8100";
    process.env.LABFORGE_WEB_URL = process.env.LABFORGE_WEB_URL || "http://127.0.0.1:3000";
    const apiOk = await waitForUrl(process.env.LABFORGE_API_URL + "/api/v1/health", "FastAPI", 30);
    const webOk = apiOk && await waitForUrl(process.env.LABFORGE_WEB_URL, "Next.js", 30);
    if (!apiOk || !webOk) {
      process.stderr.write("Nothing is listening on 8100 and 3000 for --attach. Start `labforge --no-ui` first, or just run `labforge` without --attach.\n");
      return shutdown(1);
    }
    runDesktop([]);
    return;
  }
  runApi();
  const w = await runWeb({ dev: webDev });
  if (!w) return shutdown(1);
  // Tell Electron to attach to the stack we just started instead of spawning its own
  // (which used to double up: two uvicorns, two next starts, two sets of ports).
  process.env.LABFORGE_API_URL = process.env.LABFORGE_API_URL || "http://127.0.0.1:8100";
  process.env.LABFORGE_WEB_URL = process.env.LABFORGE_WEB_URL || "http://127.0.0.1:3000";
  const apiOk = await waitForUrl(process.env.LABFORGE_API_URL + "/api/v1/health", "FastAPI");
  const webOk = apiOk && await waitForUrl(process.env.LABFORGE_WEB_URL, "Next.js");
  if (!apiOk || !webOk) return shutdown(1);
  runDesktop(FLAGS.has("--dev") ? ["--", "--dev"] : []);
}

if (require.main === module) main().catch((err) => { process.stderr.write(String(err && err.stack || err) + "\n"); shutdown(1); });

module.exports = { children, shutdown, main };

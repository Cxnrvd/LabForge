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
const path = require("node:path");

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
    "The command sits in apps/desktop. Link it on PATH with:",
    "  cd apps/desktop && pnpm link --global",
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

function spawnChild(label, cmd, args, cwd, env) {
  const stdio = VERBOSE ? "inherit" : ["ignore", "pipe", "pipe"];
  const child = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, stdio });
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
      c.kill(process.platform === "win32" ? undefined : "SIGTERM");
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
  return spawnChild("api", "uv", ["run", "uvicorn", "labforge_core.api.app:app", "--host", "127.0.0.1", "--port", "8100"], API, {});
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
  electron.on("exit", (code) => {
    children.delete(electron);
    if (code !== 0) {
      process.stderr.write("ensure-electron failed; run `pnpm -C apps/desktop smoke` for details.\n");
      shutdown(1);
      return;
    }
    const shell = spawn("pnpm", ["-s", "start", ...extra], { cwd: DESKTOP, stdio: VERBOSE ? "inherit" : "ignore" });
    children.add(shell);
    shell.on("exit", (code) => {
      children.delete(shell);
      shutdown(code ?? 0);
    });
  });
}

function main() {
  if (FLAGS.has("--api-only")) {
    runApi();
    process.stdout.write("FastAPI on http://127.0.0.1:8100 (Ctrl-C to stop)\n");
    return;
  }
  if (FLAGS.has("--web-only")) {
    runWeb();
    process.stdout.write("Next.js on http://127.0.0.1:3000 (Ctrl-C to stop)\n");
    return;
  }
  if (FLAGS.has("--no-ui")) {
    runApi();
    runWeb();
    process.stdout.write("FastAPI on 8100, Next.js on 3000 (Ctrl-C to stop both)\n");
    return;
  }
  if (FLAGS.has("--attach")) {
    runDesktop([]);
    return;
  }
  runApi();
  runWeb();
  runDesktop(FLAGS.has("--dev") ? ["--", "--dev"] : []);
}

if (require.main === module) main();

module.exports = { children, shutdown, main };

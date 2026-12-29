"use strict";
// Starts the API and the web app, and one local proxy in front of both.
//
// The proxy gives the window a single origin: /api/ (including WebSockets) goes to the API and
// everything else goes to the web server. A built Next server cannot forward WebSockets itself,
// and the web app already works when everything sits behind one hostname.

const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const httpProxy = require("http-proxy");

const isWin = process.platform === "win32";

// Treat the pre-built apps/web/.next as stale and rebuild when any watched source file is
// newer than the stamp we write next to BUILD_ID. Without this, a Next production build left
// over from an older commit can serve 500s to `next start` and the window hangs on splash.
const WEB_WATCH = ["app", "components", "lib", "styles", "public", "package.json", "next.config.ts", "next.config.js", "next.config.mjs", "tsconfig.json"];

function latestMtime(root) {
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
  for (const item of WEB_WATCH) visit(path.join(root, item));
  return newest;
}

function needsRebuild(webDir) {
  const buildId = path.join(webDir, ".next", "BUILD_ID");
  if (!fs.existsSync(buildId)) return true;
  const stamp = path.join(webDir, ".next", ".labforge-source-mtime");
  let stamped = 0;
  try { stamped = Number(fs.readFileSync(stamp, "utf8").split("\n")[0].trim()) || 0; } catch { /* no stamp yet */ }
  const latest = latestMtime(webDir);
  // Rebuild if either (a) we have no stamp at all (the build came from somewhere else), or
  // (b) a source file has changed since the stamp. A small 1 s epsilon avoids filesystem
  // timestamp noise.
  return !stamped || latest > stamped + 1000;
}

function stampBuild(webDir) {
  const stamp = path.join(webDir, ".next", ".labforge-source-mtime");
  try { fs.writeFileSync(stamp, String(latestMtime(webDir)), "utf8"); } catch { /* best effort */ }
}

// A port that is only handed out, and not in use yet, can be given again: name those in `taken`.
async function freePort(taken = []) {
  for (;;) {
    const port = await anyFreePort();
    if (!taken.includes(port)) return port;
  }
}

function anyFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once("error", reject);
    // Port 0: the system picks one that is free. This also avoids the ranges Windows reserves.
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

function findRepo(startDirs) {
  const forced = process.env.LABFORGE_REPO;
  if (forced) {
    if (fs.existsSync(path.join(forced, "apps", "api", "pyproject.toml")) && fs.existsSync(path.join(forced, "apps", "web", "package.json"))) return forced;
    return null; // an invalid LABFORGE_REPO is reported as "not found", not silently ignored
  }
  for (const start of startDirs) {
    let dir = start;
    for (let i = 0; i < 8; i++) {
      if (fs.existsSync(path.join(dir, "apps", "api", "pyproject.toml")) && fs.existsSync(path.join(dir, "apps", "web", "package.json"))) {
        return dir;
      }
      const up = path.dirname(dir);
      if (up === dir) break;
      dir = up;
    }
  }
  return null;
}

function haveTool(name) {
  const r = spawnSync(isWin ? "where" : "which", [name], { stdio: "ignore" });
  return r.status === 0;
}

function get(url, timeoutMs = 2000) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: timeoutMs }, (res) => {
      res.resume();
      resolve(res.statusCode ?? 0);
    });
    req.on("error", () => resolve(0));
    req.on("timeout", () => {
      req.destroy();
      resolve(0);
    });
  });
}

async function waitFor(url, { seconds, isOk = (c) => c > 0 && c < 500, alive = () => true, label }) {
  const end = Date.now() + seconds * 1000;
  while (Date.now() < end) {
    if (!alive()) throw new Error(`${label} stopped before it was ready`);
    if (isOk(await get(url))) return;
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`${label} did not answer within ${seconds} seconds`);
}

class Services {
  constructor({ dataDir, onStatus, onLog }) {
    this.dataDir = dataDir;
    this.onStatus = onStatus;
    this.onLog = onLog;
    this.children = [];
    this.proxyServer = null;
    this.url = null;
    this.stopped = false;
  }

  spawn(name, cmd, args, opts) {
    const child = spawn(cmd, args, { ...opts, shell: isWin, windowsHide: true, detached: !isWin, stdio: ["ignore", "pipe", "pipe"] });
    const entry = { name, child, exited: false, code: null };
    child.stdout.on("data", (b) => this.onLog(name, b.toString()));
    child.stderr.on("data", (b) => this.onLog(name, b.toString()));
    child.on("exit", (code) => {
      entry.exited = true;
      entry.code = code;
      this.onLog(name, `exited with code ${code}\n`);
    });
    this.children.push(entry);
    return entry;
  }

  async start(searchDirs) {
    const repo = findRepo(searchDirs);
    if (!repo) {
      throw new Error(process.env.LABFORGE_REPO ? `LABFORGE_REPO is set to ${process.env.LABFORGE_REPO}, but apps/api and apps/web are not inside it.` : "Could not find the LabForge folder. Set LABFORGE_REPO to the folder that holds apps/api and apps/web.");
    }
    const missing = ["uv", "pnpm"].filter((t) => !haveTool(t));
    if (missing.length) {
      throw new Error(`These tools are needed to run LabForge from its folder and were not found: ${missing.join(", ")}. Install them and open the app again.`);
    }
    // Attach to a stack the caller already has running (the labforge CLI's default mode
    // does this via LABFORGE_API_URL + LABFORGE_WEB_URL) instead of spawning a second one.
    const attachApi = process.env.LABFORGE_API_URL;
    const attachWeb = process.env.LABFORGE_WEB_URL;
    const attached = Boolean(attachApi && attachWeb);

    const apiPort = attached ? Number(new URL(attachApi).port) : await freePort();
    const apiUrl = attached ? attachApi : `http://127.0.0.1:${apiPort}`;
    let webUrl = attachWeb;
    const env = {
      ...process.env,
      LABFORGE_API_PORT: String(apiPort),
      LABFORGE_API_URL: apiUrl,
      ...(this.dataDir ? { LABFORGE_CONFIG_DIR: process.env.LABFORGE_CONFIG_DIR || this.dataDir } : {}),
    };

    if (!attached) {
      this.onStatus("Starting the LabForge engine");
      const api = this.spawn("api", "uv", ["run", "uvicorn", "labforge_core.api.main:app", "--host", "127.0.0.1", "--port", String(apiPort)], {
        cwd: path.join(repo, "apps", "api"),
        env,
      });

      const webDir = path.join(repo, "apps", "web");
      if (needsRebuild(webDir)) {
        this.onStatus("Building the interface (first start only, a minute or two)");
        const b = this.spawn("web-build", "pnpm", ["exec", "next", "build"], { cwd: webDir, env });
        await new Promise((resolve, reject) => {
          b.child.on("exit", (code) => (code === 0 ? resolve() : reject(new Error("Building the interface failed. The log has the details."))));
        });
        stampBuild(webDir);
      }
      this.onStatus("Starting the interface");
      // Chosen here and not before the build, which can take minutes: the port could be gone by then.
      const webPort = await freePort([apiPort]);
      webUrl = `http://127.0.0.1:${webPort}`;
      const web = this.spawn("web", "pnpm", ["exec", "next", "start", "-H", "127.0.0.1", "-p", String(webPort)], { cwd: webDir, env });

      await waitFor(`${apiUrl}/api/v1/health`, { seconds: 90, alive: () => !api.exited, label: "The engine" });
      await waitFor(webUrl, { seconds: 90, alive: () => !web.exited, label: "The interface" });
    } else {
      this.onStatus("Attaching to the running LabForge services");
      await waitFor(`${apiUrl}/api/v1/health`, { seconds: 90, alive: () => true, label: "The engine" });
      await waitFor(webUrl, { seconds: 90, alive: () => true, label: "The interface" });
    }

    const proxy = httpProxy.createProxyServer({ ws: true, xfwd: false });
    proxy.on("error", (_err, _req, res) => {
      if (res && typeof res.writeHead === "function" && !res.headersSent) {
        res.writeHead(502, { "content-type": "text/plain" });
        res.end("LabForge could not reach its engine. Close the app and open it again.");
      } else if (res && typeof res.destroy === "function") {
        res.destroy();
      }
    });
    const pick = (req) => ((req.url || "").startsWith("/api/") ? apiUrl : webUrl);
    this.proxyServer = http.createServer((req, res) => proxy.web(req, res, { target: pick(req) }));
    this.proxyServer.on("upgrade", (req, socket, head) => proxy.ws(req, socket, head, { target: pick(req) }));
    await new Promise((resolve, reject) => {
      this.proxyServer.once("error", reject);
      this.proxyServer.listen(0, "127.0.0.1", resolve);
    });
    this.url = `http://127.0.0.1:${this.proxyServer.address().port}`;
    this.apiUrl = apiUrl;
    return this.url;
  }

  stop() {
    if (this.stopped) return;
    this.stopped = true;
    if (this.proxyServer) this.proxyServer.close();
    for (const { child, exited } of this.children) {
      if (exited || !child.pid) continue;
      if (isWin) spawnSync("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
      else {
        try {
          process.kill(-child.pid, "SIGTERM"); // the whole group: pnpm and uv start their own children
        } catch {
          /* already gone */
        }
      }
    }
  }
}

module.exports = { Services, findRepo, freePort };

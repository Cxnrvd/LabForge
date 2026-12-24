"use strict";

const { app, BrowserWindow, Menu, shell, dialog, ipcMain } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { Services } = require("./services");

const SMOKE = process.argv.includes("--smoke");

// A program started from the Dock or Start menu gets a short PATH. Add the usual homes of uv and pnpm.
if (process.platform !== "win32") {
  const home = process.env.HOME || "";
  const extra = ["/opt/homebrew/bin", "/usr/local/bin", `${home}/.local/bin`, `${home}/.cargo/bin`, `${home}/Library/pnpm`];
  process.env.PATH = [...extra, process.env.PATH || ""].join(path.delimiter);
}

let win = null;
let services = null;
let quitting = false;
const logLines = [];

function log(name, text) {
  const line = `[${name}] ${text}`;
  logLines.push(line);
  if (logLines.length > 400) logLines.shift();
  if (SMOKE || process.env.LABFORGE_DESKTOP_DEBUG) process.stdout.write(line.endsWith("\n") ? line : `${line}\n`);
}

function logFile() {
  return path.join(app.getPath("userData"), "labforge-desktop.log");
}

function installAgentToken(sess) {
  // When the API is token-protected (LABFORGE_AGENT_TOKEN set), the app-wide
  // auth middleware answers 401 to any /api/ request without the bearer token.
  // The window's own fetches, XHR and WebSocket upgrades carry no token, so
  // attach it here, on the window's outgoing requests. We do NOT do this in the
  // local proxy: the proxy stays a dumb pass-through, and the token never has to
  // live in a forwarding rule or be handed to the web server. Scoped to /api/ on
  // loopback, which is the only thing the window talks to. The machine console
  // is a WebSocket, and Electron's `*://` match pattern does NOT cover the ws
  // scheme, so ws:// loopback is listed explicitly or the upgrade goes out with
  // no token and the console gets a 401.
  const token = process.env.LABFORGE_AGENT_TOKEN;
  if (!token || typeof sess?.webRequest?.onBeforeSendHeaders !== "function") return;
  const filter = {
    urls: ["*://127.0.0.1/*", "*://localhost/*", "ws://127.0.0.1/*", "ws://localhost/*"],
  };
  sess.webRequest.onBeforeSendHeaders(filter, (details, callback) => {
    let pathname = "";
    try {
      pathname = new URL(details.url).pathname;
    } catch {
      pathname = "";
    }
    const headers = details.requestHeaders || {};
    if (pathname.startsWith("/api/") && !headers.Authorization && !headers.authorization) {
      headers.Authorization = `Bearer ${token}`;
    }
    callback({ requestHeaders: headers });
  });
}

function createWindow() {
  win = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    show: !SMOKE,
    title: "LabForge",
    backgroundColor: "#0e1116",
    webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false, preload: path.join(__dirname, "preload.js") },
  });
  installAgentToken(win.webContents.session);
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) void shell.openExternal(url);
    return { action: "deny" };
  });
  // Keep the window on LabForge. Anything else opens in the normal browser.
  win.webContents.on("will-navigate", (event, url) => {
    if (services?.url && !url.startsWith(services.url) && !url.startsWith("file://")) {
      event.preventDefault();
      if (/^https?:\/\//.test(url)) void shell.openExternal(url);
    }
  });
  win.on("closed", () => {
    win = null;
  });
  void win.loadFile(path.join(__dirname, "splash.html"));
}

async function say(fn, ...args) {
  if (!win || win.isDestroyed()) return;
  await win.webContents.executeJavaScript(`window.${fn}(${args.map((a) => JSON.stringify(a)).join(",")})`).catch(() => undefined);
}

async function boot() {
  if (services) services.stop();
  services = new Services({
    dataDir: null,
    onStatus: (t) => void say("setStatus", t),
    onLog: log,
  });
  try {
    const url = await services.start([process.cwd(), path.resolve(__dirname, "..", "..", ".."), app.getAppPath()]);
    if (!win || win.isDestroyed()) return url;
    await win.loadURL(url);
    return url;
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    fs.mkdirSync(path.dirname(logFile()), { recursive: true });
    fs.writeFileSync(logFile(), logLines.join(""));
    await say("setError", "LabForge could not start", `${message}\n\nLog: ${logFile()}`);
    services.stop();
    throw err;
  }
}

ipcMain.handle("labforge:retry", async () => {
  if (win && !win.isDestroyed()) await win.loadFile(path.join(__dirname, "splash.html"));
  boot().catch(() => undefined);
});

function buildMenu() {
  const mac = process.platform === "darwin";
  const template = [
    ...(mac ? [{ role: "appMenu" }] : []),
    { label: "File", submenu: [mac ? { role: "close" } : { role: "quit" }] },
    { role: "editMenu" },
    {
      label: "View",
      submenu: [{ role: "reload" }, { role: "forceReload" }, { type: "separator" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { type: "separator" }, { role: "togglefullscreen" }, { role: "toggleDevTools" }],
    },
    { role: "windowMenu" },
    {
      label: "Help",
      submenu: [
        {
          label: "Show the log file",
          click: () => {
            fs.mkdirSync(path.dirname(logFile()), { recursive: true });
            fs.writeFileSync(logFile(), logLines.join(""));
            shell.showItemInFolder(logFile());
          },
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

async function smoke() {
  // Start everything, load the real page, check it, and leave. Used to test the shell without clicking.
  const result = { ok: false };
  try {
    const url = await boot();
    const title = await win.webContents.executeJavaScript("document.title");
    const health = await win.webContents.executeJavaScript(`fetch("/api/v1/health").then(r => r.status)`);
    // A guarded GET: with LABFORGE_AGENT_TOKEN set this proves the window's
    // own requests carry the injected bearer token (else it is a 401). With no
    // token it is simply open, so 200 either way is the pass condition.
    const guarded = await win.webContents.executeJavaScript(`fetch("/api/v1/labs").then(r => r.status).catch(() => "error")`);
    // Watch the WebSocket UPGRADE itself, not just whether the socket opened. A
    // closed-by-server socket (there is no lab 0) still sends an upgrade request,
    // and that request is where the token must appear. onSendHeaders sees the
    // final headers and is a separate event from the onBeforeSendHeaders injector,
    // so it does not clobber it. "none" here with a token set is the real failure
    // the old smoke hid by passing on the close reason alone.
    const tokenSet = Boolean(process.env.LABFORGE_AGENT_TOKEN);
    let wsUpgradeAuth = "none";
    const wsHeaderSeen = new Promise((res) => {
      win.webContents.session.webRequest.onSendHeaders(
        { urls: ["ws://127.0.0.1/*", "ws://localhost/*", "*://127.0.0.1/*", "*://localhost/*"] },
        (details) => {
          if (!/\/ws(\?|$)/.test(details.url)) return;
          const h = details.requestHeaders || {};
          wsUpgradeAuth = h.Authorization || h.authorization ? "bearer" : "none";
          res(wsUpgradeAuth);
        },
      );
    });
    const ws = await win.webContents.executeJavaScript(`new Promise((res) => { const s = new WebSocket(location.origin.replace("http", "ws") + "/api/v1/labs/0/ws"); s.onerror = () => res("closed-by-server"); s.onclose = () => res("closed"); s.onopen = () => res("open"); setTimeout(() => res("timeout"), 4000); })`);
    await Promise.race([wsHeaderSeen, new Promise((r) => setTimeout(() => r("timeout"), 4000))]);
    // With a token set the upgrade MUST carry the bearer header; with none the
    // API is open, so any value passes.
    const wsTokenOk = !tokenSet || wsUpgradeAuth === "bearer";
    const bridge = await win.webContents.executeJavaScript(`typeof (window.labforge && window.labforge.retry)`);
    Object.assign(result, { ok: health === 200 && guarded === 200 && wsTokenOk && /labforge/i.test(title) && bridge === "function", platform: process.platform, url, title, health, guarded, bridge, websocket: ws, wsUpgradeAuth });
  } catch (err) {
    result.error = err instanceof Error ? err.message : String(err);
  }
  process.stdout.write(`SMOKE ${JSON.stringify(result)}\n`);
  quitting = true;
  services?.stop();
  app.exit(result.ok ? 0 : 1);
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock && !SMOKE) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
  app.whenReady().then(async () => {
    buildMenu();
    createWindow();
    if (SMOKE) return void smoke();
    boot().catch(() => undefined);
    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) {
        createWindow();
        if (services?.url) void win.loadURL(services.url);
        else void boot().catch(() => undefined);
      }
    });
  });
  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
  app.on("before-quit", (event) => {
    if (quitting) return;
    quitting = true;
    services?.stop();
    void event;
  });
  process.on("uncaughtException", (err) => {
    log("main", `uncaught: ${err.stack || err}\n`);
    if (!SMOKE) dialog.showErrorBox("LabForge", String(err.message || err));
  });
}

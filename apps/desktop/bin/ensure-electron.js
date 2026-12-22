#!/usr/bin/env node
// Makes sure the Electron app binary is on disk. Some pnpm versions skip Electron's own install
// script, and on some Node versions the script exits 0 without downloading anything, which leaves
// `electron` installed without the app binary ("Electron failed to install correctly").
// Strategy, in order: try Electron's own install script; if that still leaves no binary, download
// the release zip from github.com directly and unzip it with the platform's own unzipper; on any
// failure, print clear next steps.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const https = require("node:https");
const os = require("node:os");
const path = require("node:path");

function electronDir() {
  try {
    return path.dirname(require.resolve("electron/package.json", { paths: [__dirname, process.cwd()] }));
  } catch {
    return null;
  }
}

function electronVersion(dir) {
  try {
    return require(path.join(dir, "package.json")).version;
  } catch {
    return null;
  }
}

function binaryPath(dir) {
  const txt = path.join(dir, "path.txt");
  if (!fs.existsSync(txt)) return null;
  try {
    const rel = fs.readFileSync(txt, "utf8").trim();
    return rel ? path.join(dir, "dist", rel) : null;
  } catch {
    return null;
  }
}

function hasBinary(dir) {
  const bin = binaryPath(dir);
  return !!(bin && fs.existsSync(bin));
}

function runInstallScript(dir) {
  const r = spawnSync(process.execPath, [path.join(dir, "install.js")], {
    cwd: dir,
    env: { ...process.env, ELECTRON_SKIP_BINARY_DOWNLOAD: "" },
    encoding: "utf8",
  });
  return { status: r.status, stdout: (r.stdout || "").trim(), stderr: (r.stderr || "").trim() };
}

// Mirror @electron/get's platform/arch mapping without taking a dependency on it.
function assetName(version) {
  const platform = process.platform === "win32" ? "win32" : process.platform === "darwin" ? "darwin" : "linux";
  const archMap = { x64: "x64", arm64: "arm64", ia32: "ia32", arm: "armv7l" };
  const arch = archMap[process.arch] || process.arch;
  return { name: `electron-v${version}-${platform}-${arch}.zip`, platform };
}

function download(url, dest) {
  return new Promise((resolve, reject) => {
    const file = fs.createWriteStream(dest);
    const req = https.get(url, { headers: { "user-agent": "labforge-ensure-electron" } }, (res) => {
      if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
        file.close();
        fs.unlink(dest, () => {});
        return download(res.headers.location, dest).then(resolve, reject);
      }
      if (res.statusCode !== 200) {
        file.close();
        fs.unlink(dest, () => {});
        return reject(new Error(`HTTP ${res.statusCode} from ${url}`));
      }
      res.pipe(file);
      file.on("finish", () => file.close(() => resolve(dest)));
    });
    req.on("error", (err) => {
      file.close();
      fs.unlink(dest, () => {});
      reject(err);
    });
  });
}

function unzip(zip, dest) {
  fs.mkdirSync(dest, { recursive: true });
  if (process.platform === "win32") {
    const r = spawnSync("powershell", ["-NoProfile", "-Command",
      `Expand-Archive -Force -Path '${zip}' -DestinationPath '${dest}'`], { encoding: "utf8" });
    if (r.status !== 0) throw new Error(`Expand-Archive failed: ${r.stderr || r.stdout || "unknown"}`);
    return;
  }
  const r = spawnSync("unzip", ["-o", zip, "-d", dest], { encoding: "utf8" });
  if (r.status !== 0) throw new Error(`unzip failed: ${r.stderr || r.stdout || "unknown"}`);
}

async function downloadDirect(dir) {
  const version = electronVersion(dir);
  if (!version) return { ok: false, reason: "Could not read the Electron version." };
  const { name, platform } = assetName(version);
  const url = `https://github.com/electron/electron/releases/download/v${version}/${name}`;
  console.log(`Downloading Electron ${version} (${name}) from github.com...`);
  const tmp = path.join(os.tmpdir(), `labforge-${name}`);
  try {
    await download(url, tmp);
    unzip(tmp, path.join(dir, "dist"));
    const relBin = platform === "win32" ? "electron.exe"
      : platform === "darwin" ? "Electron.app/Contents/MacOS/Electron"
      : "electron";
    fs.writeFileSync(path.join(dir, "path.txt"), relBin);
    return { ok: true };
  } catch (err) {
    return { ok: false, reason: `Download failed: ${err && err.message ? err.message : err}` };
  } finally {
    fs.unlink(tmp, () => {});
  }
}

async function main() {
  const dir = electronDir();
  if (!dir) {
    console.error("Electron is not installed. Run `pnpm install` from the repository root.");
    process.exit(1);
  }
  if (hasBinary(dir)) return;

  console.log("Electron's app binary is missing. Trying Electron's own install script first...");
  const script = runInstallScript(dir);
  if (script.stdout) console.log(script.stdout);
  if (script.stderr) console.log(script.stderr);
  if (hasBinary(dir)) return;

  console.log("The install script left no binary behind. Downloading the release zip directly...");
  const result = await downloadDirect(dir);
  if (result && result.ok === false) console.error(result.reason);
  if (hasBinary(dir)) {
    console.log(`Electron ${electronVersion(dir)} is ready.`);
    return;
  }

  console.error("");
  console.error("Could not download Electron automatically. Common causes and what to try:");
  console.error("  - No internet from this machine, or a proxy that blocks github.com releases.");
  console.error("  - A Node version Electron's installer does not support. Try Node 20 LTS:");
  console.error("      nvm install 20 && nvm use 20 && pnpm install --force");
  const v = electronVersion(dir) || "<version>";
  console.error(`  - Download it by hand from https://github.com/electron/electron/releases/tag/v${v}`);
  console.error(`    and unzip into ${path.join(dir, "dist")}, then write the binary's relative path`);
  console.error(`    (e.g. electron.exe or electron) into ${path.join(dir, "path.txt")}`);
  process.exit(1);
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});

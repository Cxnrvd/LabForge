#!/usr/bin/env node
// Makes sure the Electron app binary is on disk. Some pnpm versions skip Electron's own install
// script, and on some Node versions the script exits 0 without downloading anything, which leaves
// `electron` installed without the app binary ("Electron failed to install correctly").
// This runs the install script when the binary is missing. If that silently fails, it downloads
// the binary directly with @electron/get, and prints a clear next step on failure.
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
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

function downloadDirect(dir) {
  // @electron/get is Electron's own downloader; install.js calls it, and calling it directly here
  // bypasses any "already attempted" guard that makes install.js exit 0 without downloading.
  let gotModule;
  try {
    gotModule = require.resolve("@electron/get", { paths: [dir, path.dirname(dir), process.cwd()] });
  } catch {
    return { ok: false, reason: "@electron/get is not installed; run `pnpm install` from the repository root." };
  }
  const { downloadArtifact } = require(gotModule);
  const version = electronVersion(dir);
  if (!version) return { ok: false, reason: "Could not read the Electron version." };
  const platform = process.platform;
  const arch = process.arch;
  console.log(`Downloading Electron ${version} for ${platform}-${arch} from the official releases page...`);
  const extract = require("node:child_process").spawnSync;
  return downloadArtifact({ version, platform, arch, artifactName: "electron" }).then(
    (zip) => {
      const distDir = path.join(dir, "dist");
      fs.mkdirSync(distDir, { recursive: true });
      // Use the extract-zip Electron itself ships with, so we do not pick up another version.
      const { extractFile } = require("@electron/get");
      if (typeof extractFile === "function") {
        return extractFile(zip, { dir: distDir }).then(() => true);
      }
      // Fallback: Node's unzip is not built in, so shell out to the platform's own unzipper.
      const unzip = platform === "win32"
        ? extract("powershell", ["-NoProfile", "-Command",
            `Expand-Archive -Force -Path '${zip}' -DestinationPath '${distDir}'`])
        : extract("unzip", ["-o", zip, "-d", distDir]);
      if (unzip.status !== 0) {
        throw new Error("Could not unzip the Electron archive: " + (unzip.stderr || unzip.stdout || "unknown"));
      }
      return true;
    },
    (err) => ({ ok: false, reason: `Download failed: ${err && err.message ? err.message : err}` }),
  );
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

  console.log("The install script left no binary behind. Downloading directly...");
  try {
    const result = await downloadDirect(dir);
    if (result && result.ok === false) {
      console.error(result.reason);
    }
  } catch (err) {
    console.error(`Could not download Electron: ${err && err.message ? err.message : err}`);
  }
  if (hasBinary(dir)) {
    const version = electronVersion(dir);
    console.log(`Electron ${version} is ready.`);
    return;
  }

  console.error("");
  console.error("Could not download Electron automatically. Common causes and what to try:");
  console.error("  - No internet from this machine, or a proxy that blocks github.com releases.");
  console.error("  - A very new Node version Electron's installer does not support. Try Node 20 LTS:");
  console.error("      nvm install 20 && nvm use 20 && pnpm install --force");
  console.error("  - Download it by hand from https://github.com/electron/electron/releases/tag/v" +
    (electronVersion(dir) || "<version>") +
    ` and unzip it into ${path.join(dir, "dist")}, then create ${path.join(dir, "path.txt")}`);
  process.exit(1);
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});

#!/usr/bin/env node
// Makes sure the Electron binary is on disk. Some pnpm versions skip Electron's own install script,
// which leaves `electron` installed without the app binary ("Electron failed to install correctly").
// This runs that script when the binary is missing, which downloads it once from Electron's release page.
const { spawnSync } = require("node:child_process");
const path = require("node:path");

function electronDir() {
  try {
    return path.dirname(require.resolve("electron/package.json", { paths: [__dirname, process.cwd()] }));
  } catch {
    return null;
  }
}

function hasBinary(dir) {
  try {
    // electron/index.js throws when path.txt or the binary is missing.
    delete require.cache[require.resolve(path.join(dir, "index.js"))];
    require(path.join(dir, "index.js"));
    return true;
  } catch {
    return false;
  }
}

const dir = electronDir();
if (!dir) {
  console.error("Electron is not installed. Run `pnpm install` from the repository root.");
  process.exit(1);
}
if (!hasBinary(dir)) {
  console.log("Electron's app binary is missing. Downloading it now (one time, about 100 MB)...");
  const r = spawnSync(process.execPath, [path.join(dir, "install.js")], { stdio: "inherit", cwd: dir });
  if (r.status !== 0 || !hasBinary(dir)) {
    console.error("Could not download Electron. Check the internet connection, then run `pnpm run ensure-electron` in apps/desktop.");
    process.exit(1);
  }
}

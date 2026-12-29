"use strict";
// Tells whether the built interface in apps/web/.next still matches its source.
// Used by the desktop app, the labforge command and `pnpm build` in apps/web, so that a build made
// by one of them is recognised by the others and nobody waits for a second one.

const fs = require("node:fs");
const path = require("node:path");

// The build is stale when any of these is newer than the stamp written next to BUILD_ID. Without
// this, a build left over from an older version can serve 500s and the window hangs on the splash.
const WEB_WATCH = ["app", "components", "lib", "styles", "public", "package.json", "next.config.ts", "next.config.js", "next.config.mjs", "tsconfig.json"];

const stampFile = (webDir) => path.join(webDir, ".next", ".labforge-source-mtime");

function latestMtime(webDir) {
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
  for (const item of WEB_WATCH) visit(path.join(webDir, item));
  return newest;
}

function readStamp(webDir) {
  try {
    const [mtime, apiUrl = ""] = fs.readFileSync(stampFile(webDir), "utf8").trim().split("\n");
    return { mtime: Number(mtime.trim()) || 0, apiUrl: apiUrl.trim() };
  } catch {
    return { mtime: 0, apiUrl: "" }; // no stamp: the build came from somewhere else
  }
}

// Pass `apiUrl` when the build is used without the desktop app's proxy: the address of the API is
// part of the build, so another address needs another build.
function needsRebuild(webDir, apiUrl) {
  if (!fs.existsSync(path.join(webDir, ".next", "BUILD_ID"))) return true;
  const stamp = readStamp(webDir);
  if (apiUrl && stamp.apiUrl !== apiUrl) return true;
  // One second of room for file systems that round their times.
  return !stamp.mtime || latestMtime(webDir) > stamp.mtime + 1000;
}

function stampBuild(webDir, apiUrl = "") {
  try { fs.writeFileSync(stampFile(webDir), `${latestMtime(webDir)}\n${apiUrl}\n`, "utf8"); } catch { /* best effort */ }
}

module.exports = { needsRebuild, stampBuild };

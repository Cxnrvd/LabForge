// node --test test/web-build.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { needsRebuild, stampBuild } = require("../src/web-build.js");

function webDir(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lf-web-"));
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  fs.mkdirSync(path.join(dir, "app"));
  fs.mkdirSync(path.join(dir, ".next"));
  fs.writeFileSync(path.join(dir, "app", "page.tsx"), "x");
  return dir;
}

test("a stamped build is used until a source file changes", (t) => {
  const dir = webDir(t);
  assert.equal(needsRebuild(dir), true); // nothing built
  fs.writeFileSync(path.join(dir, ".next", "BUILD_ID"), "1");
  assert.equal(needsRebuild(dir), true); // built, but nobody knows from what
  stampBuild(dir, "http://127.0.0.1:8000");
  assert.equal(needsRebuild(dir), false);
  const later = new Date(Date.now() + 60_000);
  fs.utimesSync(path.join(dir, "app", "page.tsx"), later, later);
  assert.equal(needsRebuild(dir), true);
});

test("without the app's proxy, a build for another API address is not used", (t) => {
  const dir = webDir(t);
  fs.writeFileSync(path.join(dir, ".next", "BUILD_ID"), "1");
  stampBuild(dir, "http://127.0.0.1:8000");
  assert.equal(needsRebuild(dir, "http://127.0.0.1:8000"), false);
  assert.equal(needsRebuild(dir, "http://127.0.0.1:8100"), true);
});

test("the interface's own build command leaves the stamp", () => {
  const pkg = JSON.parse(fs.readFileSync(new URL("../../web/package.json", import.meta.url), "utf8"));
  assert.match(pkg.scripts.build, /^next build && node scripts\/stamp-build\.mjs$/);
});

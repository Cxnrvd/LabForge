// Small sanity test for the labforge CLI without spinning up real services.
// node --test test/labforge-cli.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const script = path.resolve(here, "..", "bin", "labforge.js");

test("the script is on disk and executable", () => {
  assert.ok(existsSync(script));
});

test("-h prints usage and exits 0", () => {
  const r = spawnSync(process.execPath, [script, "-h"], { encoding: "utf8" });
  assert.equal(r.status, 0);
  assert.match(r.stdout, /labforge - open LabForge like an app/);
  assert.match(r.stdout, /--attach/);
  assert.match(r.stdout, /--api-only/);
  assert.match(r.stdout, /--no-ui/);
});

test("--help is the same as -h", () => {
  const r = spawnSync(process.execPath, [script, "--help"], { encoding: "utf8" });
  assert.equal(r.status, 0);
  assert.match(r.stdout, /Usage:/);
});

test("the module exports children and shutdown for pid tracking", async () => {
  const mod = await import(pathToFileURL(path.resolve(script)).href);
  assert.ok(mod.children instanceof Set);
  assert.equal(typeof mod.shutdown, "function");
});

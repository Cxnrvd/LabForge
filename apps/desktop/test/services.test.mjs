// node --test test/services.test.mjs
import { test, mock } from "node:test";
import assert from "node:assert/strict";
import net from "node:net";
import { createRequire } from "node:module";

const { freePort } = createRequire(import.meta.url)("../src/services.js");

test("a port that was handed out already is not handed out again", async () => {
  const offered = [38055, 38055, 40123];
  mock.method(net, "createServer", () => ({
    once() {},
    listen(_port, _host, done) { this.port = offered.shift(); done(); },
    address() { return { port: this.port }; },
    close(done) { done(); },
  }));
  assert.equal(await freePort(), 38055);
  assert.equal(await freePort([38055]), 40123);
});

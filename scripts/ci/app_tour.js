#!/usr/bin/env node
"use strict";
/**
 * Photograph the app while it builds a lab, checks it, misses a stopped machine and finds it again,
 * then play the lab's exercise and photograph the machines. For the clip and the pictures in docs.
 *
 *   node scripts/ci/app_tour.js <template-id> <output folder>
 */

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("../e2e/node_modules/playwright-core");

const [slug, out] = process.argv.slice(2);
const REPO = path.resolve(__dirname, "..", "..");
const APP = "http://localhost:3000";
const API = "http://127.0.0.1:8000/api/v1";
const STOPPED = "virt-host";
const template = JSON.parse(fs.readFileSync(path.join(REPO, "packages", "schema", "templates", `${slug}.json`), "utf8"));

(async () => {
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 860 }, deviceScaleFactor: 2, colorScheme: "dark" });
  await context.addInitScript(() => {
    localStorage.setItem("labforge.onboarding.v1", "1");
    localStorage.setItem("lf-rail", "1");
  });
  const page = await context.newPage();
  let n = 0;
  const frame = async (name) => {
    await page.screenshot({ path: path.join(out, `tour-${String(++n).padStart(3, "0")}-${name}.png`) });
    console.log(`${n} ${name} ${page.url()}`);
  };
  const button = (name) => page.getByRole("button", { name });
  try {
    await page.goto(`${APP}/templates`, { waitUntil: "load" });
    await page.waitForTimeout(6000);
    await frame("templates");
    await page.getByRole("textbox", { name: "Search templates" }).fill(template.name.split(" ")[0]);
    await page.waitForTimeout(2000);
    await frame("search");
    await page.goto(`${APP}/build?template=${slug}`, { waitUntil: "load" });
    await page.waitForTimeout(6000);
    await frame("canvas");
    await page.goto(`${APP}/templates`, { waitUntil: "load" });
    await page.getByRole("textbox", { name: "Search templates" }).fill(slug);
    const card = page.locator("li", { has: page.getByText(template.name, { exact: true }) }).first();
    await card.getByRole("button", { name: "Use template" }).click();
    await page.waitForTimeout(1500);
    await frame("use");
    await button(/^Launch$/).click();
    await button(/Launch lab/i).waitFor({ timeout: 90000 });
    await page.waitForTimeout(2000);
    await frame("ready");
    await button(/Launch lab/i).click();
    await button(/Start lab/i).waitFor({ timeout: 30000 });
    await page.waitForTimeout(1000);
    await frame("start");
    await button(/Start lab/i).click();
    await page.waitForURL(/\/monitor\/\d+/, { timeout: 120000 });
    const lab = Number(/\/monitor\/(\d+)/.exec(page.url())[1]);
    const status = async () => (await fetch(`${API}/labs/${lab}`)).json();
    for (let i = 0; i < 400; i++) {
      const now = await status();
      if (now.status === "running") break;
      if (/fail|error/.test(now.status)) throw new Error(`the lab is ${now.status}`);
      if (i < 4 || i % 4 === 0) await frame("building");
      await page.waitForTimeout(4000);
    }
    await page.waitForTimeout(45000);
    await frame("running");
    const check = async (name) => {
      const answer = page.waitForResponse((r) => r.request().method() === "POST" && /\/labs\/\d+\/proof$/.test(new URL(r.url()).pathname), { timeout: 600000 });
      await Promise.all([answer, button(/^Run the checks$|^Run again$/).click()]);
      const { verdict } = await (await answer).json();
      await page.waitForTimeout(3000);
      await button(/^Run the checks$|^Run again$/).scrollIntoViewIfNeeded();
      await page.waitForTimeout(1500);
      await frame(name);
      console.log(`${name}: ${verdict}`);
      return verdict;
    };
    await check("proven");
    const container = spawnSync("docker", ["ps", "--filter", `label=com.docker.compose.service=${STOPPED}`, "--format", "{{.Names}}"], { encoding: "utf8" }).stdout.trim();
    spawnSync("docker", ["stop", container]);
    await page.waitForTimeout(15000);
    await check("broken");
    spawnSync("docker", ["start", container]); // it reconnects to Wazuh after about a minute
    await page.waitForTimeout(60000);
    for (let i = 0; i < 6; i++) {
      await page.waitForTimeout(45000);
      if ((await check("repaired")) === "proven") break;
    }
    const { workspace_path } = await status();
    const played = spawnSync("node", [path.join(REPO, "scripts", "e2e", "play_steps.js"), "--slug", slug, "--workspace", workspace_path], { encoding: "utf8", timeout: 1800000 });
    console.log(played.stdout.slice(-1500), played.stderr.slice(-500));
    await page.waitForTimeout(30000);
    await frame("after");
  } catch (e) {
    console.log(`FAILED ${e.message}`);
    await frame("failed").catch(() => {});
    process.exitCode = 1;
  }
  await browser.close();
  const inside = spawnSync("node", [path.join(__dirname, "lab_screens.js"), slug, out], { encoding: "utf8", timeout: 1800000 });
  console.log(inside.stdout.slice(-3000));
})();

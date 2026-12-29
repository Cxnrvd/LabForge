#!/usr/bin/env node
"use strict";
// Load what BloodHound's collector read into BloodHound and photograph the map.
//   node scripts/ci/domain_map.js <collected.zip> <output folder>

const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("../e2e/node_modules/playwright-core");

const [zip, out] = process.argv.slice(2);
const BASE = "http://localhost:8080";
const wait = (s) => new Promise((r) => setTimeout(r, s * 1000));
const login = { login_method: "secret", username: "admin", secret: process.env.BHE_DEFAULT_ADMIN_PASSWORD };
// Who belongs to what. Rights over other accounts stay out: finding those is the exercise.
const QUERY = "MATCH p=(a:Base)-[:MemberOf]->(b:Group) RETURN p LIMIT 120";

(async () => {
  fs.mkdirSync(out, { recursive: true });
  let token = "";
  for (let i = 0; i < 60 && !token; i++) {
    await wait(5);
    try {
      const r = await fetch(`${BASE}/api/v2/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(login) });
      if (r.ok) token = (await r.json()).data.session_token;
      else console.log(`login: ${r.status}`);
    } catch {
      // not up yet
    }
  }
  if (!token) throw new Error("BloodHound did not let us in");
  const call = async (method, where, body, type = "application/json") => {
    const r = await fetch(`${BASE}/api/v2/${where}`, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": type }, body });
    const text = await r.text();
    console.log(`${where}: ${r.status}`);
    if (!r.ok) throw new Error(text.slice(0, 300));
    return text ? JSON.parse(text) : {};
  };
  const { id } = (await call("POST", "file-upload/start")).data;
  await call("POST", `file-upload/${id}`, fs.readFileSync(zip), "application/zip");
  await call("POST", `file-upload/${id}/end`);
  for (let i = 0; i < 40; i++) {  // 2: loaded. 3, 4, 5: given up.
    await wait(5);
    const job = (await call("GET", "file-upload?limit=5")).data.find((j) => j.id === id);
    if (job.status >= 2 && job.status <= 5) {
      console.log(`loaded: ${job.status_message}`);
      break;
    }
  }
  await wait(30);

  // The map needs WebGL, and Chrome no longer draws it in software unless told to. Runners have no graphics card.
  const gl = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"];
  const browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox", ...gl] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark" });
  const page = await context.newPage();
  await page.goto(`${BASE}/ui/login`, { waitUntil: "load" });
  await page.waitForTimeout(5000);
  await page.locator("input").first().fill("admin");
  await page.locator('input[type="password"]').fill(login.secret);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(8000);
  const q = encodeURIComponent(Buffer.from(QUERY).toString("base64"));
  await page.goto(`${BASE}/ui/explore?searchType=cypher&exploreSearchTab=cypher&cypherSearch=${q}`, { waitUntil: "load" });
  const fit = page.getByRole("button", { name: "Reset Graph" });
  for (let i = 0; i < 6; i++) {  // the map can still be empty just after loading: ask again
    await page.waitForTimeout(20000);
    if (await fit.count()) break;
    await page.reload({ waitUntil: "load" });
  }
  const close = page.getByRole("button", { name: "Close", exact: true });
  if (await close.count()) await close.first().click();
  await page.waitForTimeout(1500);
  await page.mouse.click(259, 68); // fold the menu, then the search box, so the map is free
  await page.waitForTimeout(1500);
  const fold = page.getByRole("button", { name: "Hide search widget" });
  if (await fold.count()) await fold.click();
  await page.waitForTimeout(1500);
  await fit.click(); // fit it in the window
  await page.waitForTimeout(1500);
  await page.mouse.move(760, 470);
  await page.mouse.wheel(0, 120); // and leave some room around it
  await page.waitForTimeout(1000);
  await page.mouse.move(1300, 860);
  await page.waitForTimeout(3000);
  await page.screenshot({ path: path.join(out, "telecom-ad-rts-domain-map.png") });
  await browser.close();
})().catch((e) => {
  console.log(`FAILED ${e.message}`);
  process.exit(1);
});

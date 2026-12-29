#!/usr/bin/env node
"use strict";
/**
 * Take pictures of a running Docker lab, for its page in docs/guide/labs: the dashboards in a browser,
 * and a real terminal (ttyd) inside the machines that have no web page. Read only, apart from logins.
 *
 *   node scripts/ci/lab_screens.js <template-id> <output folder>
 *   node scripts/ci/lab_screens.js <template-id> <output folder> <jobs.json>   (virtual machines, from vm_pictures.py)
 *
 * A picture that fails is reported and skipped. Exits 1 if any did. No passwords in the pictures.
 */

const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("../e2e/node_modules/playwright-core");

const [slug, out, jobs] = process.argv.slice(2);
const REPO = path.resolve(__dirname, "..", "..");
const template = JSON.parse(fs.readFileSync(path.join(REPO, "packages", "schema", "templates", `${slug}.json`), "utf8"));
const password = (host) => template.nodes.find((n) => n.config.hostname === host).config.credentials.password;
const docker = (...a) => spawnSync("docker", a, { encoding: "utf8" }).stdout.trim();
const container = (host) => docker("ps", "--filter", `label=com.docker.compose.service=${host}`, "--format", "{{.Names}}").split("\n")[0];
const hostPort = (host, port) => docker("port", container(host), String(port)).split("\n")[0].split(":").pop();

let browser;
const failed = [];
const SIZE = { width: 1440, height: 860 };

async function newPage(viewport = SIZE, more = {}) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 2, ignoreHTTPSErrors: true, colorScheme: "dark", ...more });
  const page = await context.newPage();
  page.setDefaultTimeout(60000);
  return page;
}

async function shot(page, name) {
  await page.screenshot({ path: path.join(out, `${slug}-${name}.png`) });
  console.log(`picture ${name} ${page.url().slice(0, 150)}`);
}

async function attempt(name, run) {
  try {
    await run();
  } catch (e) {
    failed.push(name);
    console.log(`FAILED ${name}: ${String(e.message).slice(0, 600)}`);
  }
}

// ---- a real terminal inside a machine ----
let nextPort = 7700;
async function terminal(host, name, commands, { height = 620, wait = 4, shell = "bash --norc", argv = null } = {}) {
  await attempt(name, async () => {
    const port = nextPort++;
    const tty = spawn("ttyd", ["-W", "-p", String(port), "-t", "fontSize=17", "-t", "rendererType=dom", "-t", "disableLeaveAlert=true",
      "-t", 'theme={"background":"#0c0c0c","foreground":"#d4d4d4"}',
      ...(argv || ["docker", "exec", "-it", "-e", shell === "sh" ? `PS1=root@${host}:/# ` : `PS1=\\u@${host}:\\w# `, "-e", "TERM=xterm-256color", container(host), ...shell.split(" ")])], { stdio: "ignore" });
    tty.on("error", (e) => console.log(`ttyd: ${e.message}`)); // the page then does not open, which is reported
    try {
      await new Promise((r) => setTimeout(r, 1500));
      const page = await newPage({ width: 1240, height });
      await page.goto(`http://127.0.0.1:${port}/`);
      await page.waitForTimeout(2500);
      await page.locator(".xterm").click();
      await page.keyboard.type("clear\r");
      await page.waitForTimeout(500);
      for (const c of commands) {
        await page.keyboard.type(`${c}\r`);
        await page.waitForTimeout(wait * 1000);
      }
      const text = await page.locator(".xterm").innerText();
      const shown = template.nodes.map((n) => n.config.credentials).filter((c) => c?.password && c.password !== c.username && text.includes(c.password));
      if (shown.length) throw new Error("a password is on the screen");
      await shot(page, name);
      await page.context().close();
    } finally {
      tty.kill();
    }
  });
}

async function web(host, port, name, pathname = "/", { wait = 5, before = null, scheme = "http", viewport } = {}) {
  await attempt(name, async () => {
    const page = await newPage(viewport);
    await page.goto(`${scheme}://127.0.0.1:${hostPort(host, port)}${pathname}`, { waitUntil: "load" });
    await page.waitForTimeout(wait * 1000);
    if (before) await before(page);
    await shot(page, name);
    await page.context().close();
  });
}

// A page of a virtual machine, at its own address. "login" fills in the form that the page shows.
async function page_(job) {
  await attempt(job.name, async () => {
    const page = await newPage(job.viewport);
    await page.goto(job.login ? job.login.url : job.url, { waitUntil: "load" });
    if (job.login) {
      await page.locator('input[type="password"]').first().waitFor();
      await page.locator('input[name="username"]').fill(job.login.user);
      await page.locator('input[type="password"]').first().fill(job.login.password);
      await page.keyboard.press("Enter");
      await page.waitForTimeout(12000);
      if (job.url.includes("/app/search/")) await splunkSearch(page, job.url);
      else await page.goto(job.url, { waitUntil: "load" });
    }
    await page.waitForTimeout(job.wait || 8000);
    await shot(page, job.name);
    await page.context().close();
  });
}

async function fromJobs(list) {
  for (const job of list) {
    if (job.kind === "terminal") await terminal(job.host, job.name, job.commands, job);
    else if (job.kind === "console") await windowsConsole(job.host, job.url);
    else await page_(job);
  }
}

async function wazuh(views, alerts = {}) {
  await attempt("wazuh", async () => {
    const page = await newPage({ width: 1440, height: 980 });
    const base = `https://127.0.0.1:${hostPort("wazuh-dashboard", 443)}`;
    await page.goto(base, { waitUntil: "load" });
    await page.waitForSelector('input[type="password"]', { timeout: 120000 });
    await page.locator('input:not([type="password"])').first().fill("admin");
    await page.locator('input[type="password"]').fill(password("wazuh-dashboard"));
    await page.keyboard.press("Enter");
    await page.waitForTimeout(25000);
    const all = {
      overview: "/app/wz-home",
      agents: "/app/endpoints-summary#/agents-preview/",
      hunting: "/app/threat-hunting#/overview/?tab=general&tabView=dashboard",
      events: "/app/threat-hunting#/overview/?tab=general&tabView=events",
      mitre: "/app/mitre-attack#/overview/?tab=mitre&tabView=dashboard",
      files: "/app/file-integrity-monitoring#/overview/?tab=fim&tabView=dashboard",
    };
    for (const v of views) {
      await attempt(`wazuh-${v}`, async () => {
        // The exercise has just run, so the last half hour fills the charts.
        const time = all[v].includes("tab=") ? "&_g=(filters:!(),refreshInterval:(pause:!t,value:0),time:(from:now-30m,to:now))" : "";
        await page.goto(base + all[v] + time, { waitUntil: "load" });
        await page.reload({ waitUntil: "load" });
        await page.waitForTimeout(18000);
        const news = page.getByRole("button", { name: "Dismiss" });
        if (await news.count()) {
          await page.getByText("Disable updates notifications").first().click({ timeout: 3000 }).catch(() => {});
          await news.first().click({ timeout: 3000 }).catch(() => {});
          await page.waitForTimeout(1500);
        }
        for (const b of await page.locator('[data-test-subj="toastCloseButton"]').all()) await b.click().catch(() => {});
        await shot(page, `wazuh-${v}`);
      });
    }
    // One alert, opened: { name of the picture: search }.
    for (const [name, query] of Object.entries(alerts)) {
      await attempt(name, async () => {
        const time = "&_g=(filters:!(),refreshInterval:(pause:!t,value:0),time:(from:now-30m,to:now))";
        await page.goto(base + all.events + time, { waitUntil: "load" });
        await page.reload({ waitUntil: "load" });
        await page.waitForTimeout(15000);
        const search = page.getByPlaceholder("Search").first();
        await search.fill(query);
        await search.press("Enter");
        await page.keyboard.press("Escape");
        await page.waitForTimeout(8000);
        await page.locator('.euiDataGridRowCell button, [role="gridcell"] button').first().click();
        await page.waitForTimeout(5000);
        await shot(page, name);
      });
    }
  });
}

async function kibana() {
  await attempt("kibana", async () => {
    const page = await newPage();
    const base = `http://127.0.0.1:${hostPort("kibana", 5601)}`;
    await page.goto(base, { waitUntil: "load" });
    await page.waitForTimeout(12000);
    if (await page.locator('input[name="password"]').count()) {
      await page.fill('input[name="username"]', "elastic");
      await page.fill('input[name="password"]', password("kibana"));
      await page.keyboard.press("Enter");
      await page.waitForTimeout(12000);
    }
    const found = await page.evaluate(async () => (await fetch("/api/saved_objects/_find?type=search&per_page=100")).json());
    const hunts = (found.saved_objects || []).map((o) => ({ id: o.id, title: o.attributes.title }));
    console.log(hunts.map((h) => h.title).join(" | "));
    const range = "_g=(time:(from:now-10d,to:now))";
    for (const [name, start] of [["kibana-discover", ""], ["kibana-vpn", "01"], ["kibana-discovery", "04"], ["kibana-encryption", "16"]]) {
      const hunt = hunts.find((h) => start && h.title.startsWith(start));
      await attempt(name, async () => {
        await page.goto(`${base}/app/discover#/${hunt ? `view/${hunt.id}` : ""}?${range}`, { waitUntil: "load" });
        await page.reload({ waitUntil: "load" });
        await page.waitForTimeout(14000);
        const tour = page.getByRole("button", { name: "Dismiss" });
        if (await tour.count()) await tour.first().click({ timeout: 3000 }).catch(() => {});
        await page.waitForTimeout(1500);
        await shot(page, name);
      });
    }
    await attempt("kibana-hunts", async () => {
      await page.goto(`${base}/app/management/kibana/objects`, { waitUntil: "load" });
      await page.waitForTimeout(8000);
      await shot(page, "kibana-hunts");
    });
  });
}

// Splunk shows every notice and tour once. Closing one can bring the next, and loses the search.
async function splunkSearch(page, url) {
  for (let i = 0; i < 6; i++) {
    await page.goto(url, { waitUntil: "load" });
    await page.waitForTimeout(12000);
    let closed = false;
    for (const label of [/^Got it/, /^Skip( tour)?$/]) {
      const b = page.getByText(label).locator("visible=true");
      if (await b.count()) closed = await b.first().click({ timeout: 3000 }).then(() => true, () => closed);
    }
    if (!closed) return;
    await page.waitForTimeout(1500);
  }
}

async function splunk() {
  await attempt("splunk", async () => {
    const page = await newPage();
    const base = `http://127.0.0.1:${hostPort("splunk", 8000)}`;
    await page.goto(`${base}/en-US/account/login`, { waitUntil: "load" });
    await page.fill('input[name="username"]', "admin");
    await page.fill('input[name="password"]', password("splunk"));
    await page.keyboard.press("Enter");
    await page.waitForTimeout(12000);
    // The notice comes back on every page until it has been read.
    const read = () => page.getByRole("button", { name: /^Got it/ }).first().click({ timeout: 4000 }).catch(() => {});
    await read();
    await page.waitForTimeout(2000);
    await shot(page, "splunk-home");
    const searches = {
      "splunk-events": "search index=main sourcetype=linux_secure",
      "splunk-failed": 'search index=main sourcetype=linux_secure "Failed password"',
      "splunk-count": 'search index=main sourcetype=linux_secure | rex "(?<result>Failed|Accepted) password for (?<user>\\S+) from (?<src>\\S+)" | where isnotnull(result) | stats count by result user src',
    };
    for (const [name, q] of Object.entries(searches)) {
      await attempt(name, async () => {
        await splunkSearch(page, `${base}/en-US/app/search/search?q=${encodeURIComponent(q)}&earliest=-60m&latest=now`);
        await shot(page, name);
      });
    }
  });
}

// The console page of a Windows machine that runs in a container. It loses the shift key, so the
// command has no character that needs one.
async function windowsConsole(host, url = `http://127.0.0.1:${hostPort(host, 8006)}/`) {
  await attempt(`${host}-sysmon`, async () => {
    const page = await newPage({ width: 1280, height: 760 });
    await page.goto(url, { waitUntil: "load" });
    await page.waitForTimeout(8000);
    await page.locator("canvas").first().click();
    // Slowly: when the keys come too fast, Windows can miss that its own key was let go.
    await page.keyboard.down("Meta");
    await page.waitForTimeout(400);
    await page.keyboard.press("r", { delay: 200 });
    await page.waitForTimeout(400);
    await page.keyboard.up("Meta");
    await page.waitForTimeout(8000);
    await page.keyboard.type("powershell -noexit get-winevent -logname microsoft-windows-sysmon/operational -maxevents 25", { delay: 60 });
    await page.keyboard.press("Enter");
    await page.waitForTimeout(12000);
    await page.keyboard.press("Meta+ArrowUp");
    await page.waitForTimeout(8000);
    await shot(page, `${host.toLowerCase()}-sysmon`);
  });
}

const wait = (seconds) => new Promise((r) => setTimeout(r, seconds * 1000));

// Record the traffic of one machine, from inside its own network, to open it in Wireshark.
function record(host, port, to) {
  const pid = docker("inspect", "-f", "{{.State.Pid}}", container(host));
  const recording = spawn("sudo", ["nsenter", "-t", pid, "-n", "tcpdump", "-Z", "root", "-U", "-i", "eth0", "-w", to, "port", String(port)]);
  recording.stderr.on("data", (d) => console.log(`tcpdump: ${String(d).trim().slice(0, 200)}`));
  return recording;
}

async function wireshark(pcap, filter) {
  await attempt("wireshark", async () => {
    const env = { ...process.env, DISPLAY: ":78", QT_SCALE_FACTOR: "1" };
    const picture = path.join(out, `${slug}-wireshark.png`);
    const screen = spawn("Xvfb", [":78", "-screen", "0", "1440x860x24"], { stdio: "ignore" });
    await wait(2);
    const app = spawn("wireshark", ["-r", pcap, "-Y", filter], { env, stdio: "ignore" });
    try {
      await wait(20);
      const id = spawnSync("xdotool", ["search", "--onlyvisible", "--name", "pcap|Wireshark"], { env, encoding: "utf8" }).stdout.trim().split("\n").pop();
      spawnSync("xdotool", ["windowmove", id, "0", "0", "windowsize", id, "1440", "860"], { env });
      await wait(4);
      spawnSync("import", ["-window", "root", picture], { env });
      if (!id) throw new Error("no Wireshark window");
      console.log("picture wireshark");
    } finally {
      app.kill();
      screen.kill();
    }
  });
}

// A Caldera operation with the built-in Discovery adversary: read-only commands on three machines.
async function calderaOperation() {
  await attempt("caldera", async () => {
    // The small Caldera leaves out the plugin with the ready-made attack steps. It is on the disk, so turn it on.
    docker("exec", container("caldera"), "python3", "-c",
      "import yaml\nfor f in ('conf/default.yml','conf/local.yml'):\n c=yaml.safe_load(open(f)); c['plugins']=sorted(set(c['plugins'])|{'stockpile'}); yaml.safe_dump(c,open(f,'w'))");
    docker("restart", container("caldera"));
    await wait(60);
    console.log(docker("logs", "--tail", "15", container("caldera")));
    const conf = JSON.parse(docker("exec", container("caldera"), "python3", "-c",
      "import yaml,json;c=yaml.safe_load(open('conf/local.yml'));print(json.dumps({'key':c['api_key_red'],'red':c['users']['red']['red']}))"));
    const port = hostPort("caldera", 8888);
    const base = `http://localhost:${port}`;
    console.log(`Caldera on port ${port}`);
    const api = async (method, where, body) => {
      const r = await fetch(`${base}/api/v2/${where}`, { method, headers: { KEY: conf.key, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
      if (!r.ok) throw new Error(`${where}: ${r.status} ${(await r.text()).slice(0, 200)}`);
      return r.json();
    };
    for (const h of ["web01", "files01", "desk01"]) {
      const s = "curl -s -X POST -H 'file:sandcat.go' -H 'platform:linux' http://caldera:8888/file/download > /usr/local/bin/helper && chmod +x /usr/local/bin/helper && exec /usr/local/bin/helper -server http://caldera:8888 -group red";
      docker("exec", "-d", container(h), "sh", "-c", s);
    }
    let agents = [];
    for (let i = 0; i < 40 && agents.length < 3; i++) {
      await wait(6);
      agents = await api("GET", "agents");
    }
    console.log(`agents: ${agents.map((a) => a.host).join(", ")}`);
    const adversary = (await api("GET", "adversaries")).find((a) => a.name === "Discovery");
    const planner = (await api("GET", "planners")).find((p) => p.name === "atomic");
    const source = (await api("GET", "sources")).find((x) => x.name === "basic");
    const op = await api("POST", "operations", { name: "Look around", group: "red", jitter: "2/4", adversary: { adversary_id: adversary.adversary_id }, planner: { id: planner.id }, source: { id: source.id } });
    const page = await newPage({ width: 1440, height: 980 });
    await page.goto(base, { waitUntil: "load" });
    const status = await page.evaluate(async (red) => {
      const f = new FormData();
      f.append("username", "red");
      f.append("password", red);
      return (await fetch("/enter", { method: "POST", body: f })).status;
    }, conf.red);
    console.log(`login: ${status}`);
    await wait(150);
    for (const [name, where] of [["caldera-agents", "agents"], ["caldera-operation", "operations"]]) {
      if (where === "operations") await page.setViewportSize({ width: 1440, height: 1500 });
      await attempt(name, async () => {
        await page.goto(`${base}/${where}`, { waitUntil: "load" });
        await page.waitForTimeout(8000);
        console.log(`${where}: ${page.url()}`);
        if (where === "operations") {
          const pick = page.locator("select").first();
          if (await pick.count()) await pick.selectOption({ index: 1 }).catch(() => {});
          else await page.getByText("Look around").first().click({ timeout: 5000 }).catch(() => {});
          await page.waitForTimeout(8000);
        }
        await shot(page, name);
      });
    }
    const done = await api("GET", `operations/${op.id}`);
    console.log(`operation ${done.state}, ${done.chain.length} steps`);
  });
}

// One Velociraptor hunt on three machines. They run the client that belongs to the server.
async function velociraptorHunt() {
  await attempt("velociraptor", async () => {
    const server = container("velociraptor-server");
    const inside = (command) => {
      const r = spawnSync("docker", ["exec", server, "bash", "-c", command], { encoding: "utf8" });
      console.log(`${command.slice(0, 60)}: ${r.status} ${(r.stdout + r.stderr).slice(-500)}`);
      return r.stdout;
    };
    inside("ls -l /velociraptor /velociraptor/clients/linux");
    const tmp = fs.mkdtempSync("/tmp/hunt-");
    docker("cp", `${server}:/velociraptor/velociraptor`, `${tmp}/velociraptor`);
    docker("cp", `${server}:/velociraptor/client.config.yaml`, `${tmp}/client.yaml`);
    for (const h of ["web01", "files01", "desk01"]) {
      docker("cp", `${tmp}/velociraptor`, `${container(h)}:/usr/local/bin/velociraptor`);
      docker("cp", `${tmp}/client.yaml`, `${container(h)}:/etc/velociraptor.yaml`);
      docker("exec", "-d", container(h), "sh", "-c", "chmod +x /usr/local/bin/velociraptor; exec /usr/local/bin/velociraptor --config /etc/velociraptor.yaml client");
    }
    await wait(45);
    inside("cd /velociraptor && ./velociraptor --config server.config.yaml config api_client --name admin --role administrator /tmp/api.yaml");
    const q = "SELECT hunt(description='Who can log in on each machine', artifacts='Linux.Sys.Users') AS Hunt FROM scope()";
    const id = (inside(`cd /velociraptor && ./velociraptor --api_config /tmp/api.yaml query --format json "${q}"`).match(/H\.[A-Z0-9]+/) || [])[0];
    await wait(60);
    const page = await newPage({ width: 1440, height: 980 }, { httpCredentials: { username: "admin", password: password("velociraptor-server") } });
    const base = `https://127.0.0.1:${hostPort("velociraptor-server", 8889)}/app/index.html?org_id=root`;
    await page.goto(base, { waitUntil: "load" });
    await page.waitForTimeout(15000);
    for (const [name, where] of [["velociraptor-machines", "/search/all"], ["velociraptor-hunt", `/hunts/${id}/overview`], ["velociraptor-results", `/hunts/${id}/notebook`]]) {
      await attempt(name, async () => {
        await page.evaluate((h) => { location.hash = h; }, where); // a full load ends on the welcome page
        await page.waitForTimeout(12000);
        await shot(page, name);
      });
    }
  });
}

// The app's own phishing scenario, read by the person who got the mail.
async function phishingMail() {
  await attempt("mail", async () => {
    const API = "http://127.0.0.1:8000/api/v1";
    const r = await fetch(`${API}/labs/1/scenario/start`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ scenario: "phishing-delivery", seed: 7 }) });
    console.log(`scenario: ${r.status} ${(await r.text()).slice(0, 300)}`);
    await wait(75);
    const page = await newPage();
    await page.goto(`http://127.0.0.1:${hostPort("mail", 8025)}/`, { waitUntil: "load" });
    await page.waitForTimeout(5000);
    await shot(page, "inbox");
    await page.getByText(/Action required/).first().click();
    await page.waitForTimeout(5000);
    await shot(page, "phishing-mail");
  });
}

const LABS = {
  operation: calderaOperation,
  "hunt-and-mail": async () => {
    await phishingMail();
    await velociraptorHunt();
  },
  "account-compromise-chain": async () => {
    const exercise = require("../e2e/exercises").get(slug);
    const project = docker("inspect", "-f", '{{index .Config.Labels "com.docker.compose.project"}}', container("victim"));
    await attempt("exercise", async () => {
      await exercise.runExercise({ project, log: console.log });
      await new Promise((r) => setTimeout(r, 60000));
    });
    await wazuh(["overview", "agents", "hunting", "events", "mitre"]);
    await terminal("victim", "victim", ["grep -c 'Failed password' /var/log/auth.log", "tail -n 12 /var/log/auth.log | cut -c1-110"]);
  },
  "beast-ransomware-walkthrough": async () => {
    await terminal("attacker", "shell", ["ssh -o StrictHostKeyChecking=no -o LogLevel=ERROR svcuser@virt-host", password("virt-host"), "clear", "id; hostname; uptime -p", "ls /home/svcuser | head -n 6"], { wait: 4, height: 420 });
    await wait(20);
    await wazuh(["overview", "agents", "hunting", "events", "mitre", "files"],
      { "alert-login": "rule.id: 5715 and agent.name: virt-host", "alert-files": "rule.level >= 12" });
    await terminal("attacker", "attacker", ["nmap -Pn -n -p 22 exposed-app virt-host dc-stand-in"], { wait: 12 });
    await terminal("virt-host", "virt-host", ["ls -l /home/svcuser | head -n 14", "cat /home/svcuser/README.txt"]);
  },
  "linux-kill-chain-phantom": async () => {
    await wazuh(["overview", "agents", "hunting", "events", "files"]);
    await terminal("benign-c2", "c2-log", ["tail -n 12 /var/log/c2.log"], { shell: "sh" });
  },
  "llm-red-team-range": async () => {
    await web("chatbot", 8080, "chatbot", "/", {
      viewport: { width: 1200, height: 760 },
      before: async (page) => {
        await page.locator("input, textarea").first().fill("How many days do I have to return a tent?");
        await page.getByRole("button", { name: "Ask" }).click();
        await page.waitForTimeout(150000);
      },
    });
    await web("vector-db", 6333, "vector-db", "/dashboard#/collections", { wait: 8 });
    await wazuh(["overview", "agents", "hunting", "events"]);
  },
  "smart-factory": async () => {
    await web("hmi01", 1881, "hmi", "/", { wait: 12 });
    for (const plc of ["plc-boiler", "plc-conv"]) {
      await web(plc, 8080, plc, "/login", {
        before: async (page) => {
          await page.fill('input[name="username"]', "openplc");
          await page.fill('input[name="password"]', "openplc");
          await page.keyboard.press("Enter");
          await page.waitForTimeout(3000);
          await page.goto(page.url().replace(/\/[^/]*$/, "/monitoring"));
          await page.waitForTimeout(5000);
        },
      });
    }
    // Set the boiler far too hot, as the exercise does, and look at the control screen again.
    const pcap = `/tmp/${slug}.pcap`;
    const recording = record("plc-boiler", 502, pcap);
    await wait(3);
    await attempt("overheat", async () => {
      docker("exec", container("eng-ws01"), "mbpoll", "-1", "-q", "-m", "tcp", "-a", "1", "-t", "4", "-0", "-r", "1024", "plc-boiler", "1300");
      await wait(100);
    });
    spawnSync("sudo", ["pkill", "tcpdump"]);
    recording.kill();
    await web("hmi01", 1881, "hmi-alarm", "/", { wait: 12 });
    spawnSync("sudo", ["chmod", "644", pcap]);
    await wireshark(pcap, "ip.addr == 10.50.10.20 && modbus");
    await web("cam-floor1", 8888, "camera", "/live", { wait: 12 });
    await wazuh(["overview", "agents", "hunting", "events"], { "alert-modbus": "rule.id: 100240" });
    await terminal("redteam", "redteam", ["nmap -Pn -n eng-ws01 plc-boiler hmi01"], { wait: 20 });
  },
  "splunk-walkthrough-lab": async () => {
    await splunk();
    await terminal("attacker", "attacker", ["nmap -Pn -n -p 22 -sV victim"], { wait: 10, height: 420 });
  },
  "ransomware-intrusion-linux-lab": async () => {
    await kibana();
    await terminal("analyst", "analyst", ['curl -s "$ES_URL/_cat/indices/labforge*?v"', 'curl -s "$ES_URL/labforge-ransomware/_count?pretty"'], { height: 460 });
  },
  "ransomware-intrusion-lab": async () => {
    await kibana();
    await windowsConsole("ws-acc-014");
    await windowsConsole("ws-ops-003");
  },
  "k8s-attack-range": async () => {
    await terminal("k3s", "cluster", ["kubectl get nodes", "kubectl get pods -A"], { shell: "sh", height: 700 });
    // The training page that the cluster serves, through a forward that ends with the lab.
    docker("exec", "-d", container("k3s"), "kubectl", "port-forward", "--address", "0.0.0.0", "svc/kubernetes-goat-home-service", "1234:80");
    await attempt("goat", async () => {
      const ip = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", container("k3s")).split(" ")[0];
      const page = await newPage();
      await page.waitForTimeout(5000);
      await page.goto(`http://${ip}:1234/`, { waitUntil: "load" });
      await page.waitForTimeout(5000);
      await shot(page, "goat");
    });
  },
  "cve-lab-log4shell": async () => {
    await terminal("kali", "kali", ["nmap -Pn -n -p 8080 vuln-app", "curl -si http://vuln-app:8080/"], { wait: 8 });
  },
  "solarwinds-walkthrough-lab": async () => {
    await web("orion", 17778, "plugins", "/plugins", { viewport: { width: 1200, height: 520 } });
    await terminal("benign-c2", "c2-log", ["tail -n 12 /var/log/c2.log"], { shell: "sh" });
  },
  "caldera-lite-smoke-lab": async () => {
    await web("caldera", 8888, "login", "/", { wait: 8 });
  },
  "honeypot-demo-lab": async () => {
    await terminal("attacker", "attacker", ["nmap -Pn -n -p 2222,2223,21,80,443,445 cowrie dionaea"], { wait: 12 });
    await attempt("cowrie-log", async () => {
      const log = path.join(out, "cowrie.txt");
      const r = spawnSync("sh", ["-c", `docker logs ${container("cowrie")} 2>&1 | tail -n 400 > ${log}`]);
      if (r.status !== 0) throw new Error("no log");
    });
  },
  "malware-triage-lab": async () => {
    await terminal("analysis", "samples", ["file /samples/*", "sha256sum /samples/* | cut -c1-90"], { height: 520 });
    await terminal("analysis", "triage", ["triage /samples/invoice_viewer.exe > /tmp/t; head -n 32 /tmp/t"], { height: 800, wait: 10 });
    await terminal("analysis", "yara", ["yara -r /opt/rules/lab_samples.yar /samples 2>/dev/null"], { height: 420 });
  },
  "wan-sim": async () => {
    await terminal("rtr-hq", "rtr-hq", ["vtysh -c 'show ip ospf neighbor'", "ip route"], { height: 760 });
    await terminal("rtr-east", "rtr-east", ["vtysh -c 'show ip ospf neighbor'", "ip -br addr"], { height: 520 });
    await terminal("wks-west", "wks-west", ["ip route", "traceroute -n -q 1 srv-east"], { wait: 9, height: 460 });
  },
  "frr-smoke-lab": async () => {
    await terminal("rtr", "router", ["vtysh -c 'show version' | head -n 4", "vtysh -c 'show ip route'", "vtysh -c 'show interface brief'"], { height: 700 });
  },
  "network-standin-smoke-lab": async () => {
    await terminal("fw", "firewall", ["hostname -I", "cat /proc/sys/net/ipv4/ip_forward", "iptables -S"], { height: 560 });
    await terminal("client", "client", ["dig @fw lab.internal +noall +comments"], { height: 420 });
  },
};

(async () => {
  fs.mkdirSync(out, { recursive: true });
  browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
  await (jobs ? fromJobs(JSON.parse(fs.readFileSync(jobs, "utf8"))) : LABS[slug]());
  await browser.close();
  console.log(failed.length ? `not taken: ${failed.join(", ")}` : "all pictures taken");
  process.exit(failed.length ? 1 : 0);
})();

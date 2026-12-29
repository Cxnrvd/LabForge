#!/usr/bin/env node
/**
 * Play a lab's own exercise against a running lab, and check every step. Works for Docker labs and
 * for virtual machines (commands there go over ssh, so to the Linux machines only).
 *
 * The steps are the template's walkthrough (`story`), then the extra ones in
 * scripts/e2e/steps/<slug>.json. A step runs its command inside the machine named by
 * `on_node` (or on this computer when that is empty and the command starts with
 * "docker compose"), then waits for its `verify` to pass. Exits 0 only if every check passed.
 *
 *   node scripts/e2e/play_steps.js --slug <template-id> --workspace <lab folder> [--out f.json]
 *   node scripts/e2e/play_steps.js --slug <template-id> --workspace <lab folder> --break
 *
 * --break applies the lab's `break` instead: stop one machine, or run one command.
 */

"use strict";

const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const zlib = require("node:zlib");

const REPO = path.resolve(__dirname, "..", "..");
const COMMAND_MS = 240 * 1000;
const VERIFY_MS = 120 * 1000;

// "minutes" in a step gives its command more time than usual.
const stepMs = (step) => (step.minutes ? step.minutes * 60 * 1000 : COMMAND_MS);
const sleep = (ms) => Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
const tail = (r) => `${r.stdout || ""}${r.stderr || ""}${r.error ? String(r.error) : ""}`.trim().slice(-600);

function docker(args, opts = {}) {
  return spawnSync("docker", args, { encoding: "utf8", timeout: COMMAND_MS, ...opts });
}

function loadSteps(slug) {
  const template = JSON.parse(
    fs.readFileSync(path.join(REPO, "packages", "schema", "templates", `${slug}.json`), "utf8"),
  );
  const extraFile = path.join(__dirname, "steps", `${slug}.json`);
  const extra = fs.existsSync(extraFile) ? JSON.parse(fs.readFileSync(extraFile, "utf8")) : {};
  const story = ((template.story && template.story.stages) || []).flatMap((s) => s.steps || []);
  return { steps: [...story, ...(extra.steps || [])], breakIt: extra.break || null };
}

// The script travels as base64, so no shell on the way (Windows included) can change it.
function bootScript(script) {
  const b64 = Buffer.from(script).toString("base64");
  return (
    `f=/tmp/.lab-step.$$; echo ${b64} | base64 -d > $f; ` +
    `if command -v bash >/dev/null 2>&1; then bash $f </dev/null; else sh $f </dev/null; fi; ` +
    `rc=$?; rm -f $f; exit $rc`
  );
}

function vagrant(workspace, args, timeout) {
  // Vagrant turns a command away, without running it, while another one has the machine. The app
  // looks at every machine's network once after a build, so this can happen to the first step.
  const end = Date.now() + VERIFY_MS;
  for (;;) {
    const r = spawnSync("vagrant", args, { cwd: workspace, encoding: "utf8", timeout, windowsHide: true });
    const turnedAway = r.status !== 0 && /because it is locked/.test(`${r.stdout || ""}${r.stderr || ""}`);
    if (!turnedAway || Date.now() > end) return r;
    sleep(3000);
  }
}

// Windows' own ssh refuses Vagrant's key, the one that comes with Git takes it.
function sshProgram() {
  if (process.platform !== "win32") return "ssh";
  const r = spawnSync("git", ["--exec-path"], { encoding: "utf8", windowsHide: true });
  const file = path.resolve((r.stdout || "").trim(), "..", "..", "..", "usr", "bin", "ssh.exe");
  return fs.existsSync(file) ? file : "ssh";
}

// Where a machine answers, as the app wrote it down once it had been inside.
function addressFromApp(workspace, host) {
  try {
    return JSON.parse(fs.readFileSync(path.join(workspace, ".labforge-ssh.json"), "utf8"))[host];
  } catch {
    return null; // not written yet
  }
}

// The same from what Vagrant printed during the build, and the key it made for that machine.
function addressFromBuild(workspace, host) {
  try {
    const log = fs.readFileSync(path.join(workspace, "build.log"), "utf8").split(/\r?\n/);
    const last = (what) => log.map((l) => l.trim()).filter((l) => l.startsWith(`${host}: SSH ${what}: `)).pop().split(": ").pop();
    const [, HostName, Port] = last("address").match(/^(.+):(\d+)$/);
    const machine = path.join(workspace, ".vagrant", "machines", host);
    const keys = fs.readdirSync(machine).map((p) => path.join(machine, p, "private_key")).filter((f) => fs.existsSync(f));
    return keys.length === 1 ? { HostName, Port, User: last("username"), IdentityFile: keys[0] } : null;
  } catch {
    return null; // no such line, or no key
  }
}

// Asking Vagrant is the last resort: it took over two minutes on a computer with a busy processor.
function addressFromVagrant(workspace, host) {
  const r = vagrant(workspace, ["ssh-config", host], VERIFY_MS);
  const at = {};
  for (const line of (r.stdout || "").split(/\r?\n/)) {
    const [, key, value] = line.match(/^\s*(HostName|Port|User|IdentityFile)\s+"?(.*?)"?\s*$/) || [];
    if (key && !at[key]) at[key] = value;
  }
  return r.status === 0 && at.HostName && at.Port && at.User && at.IdentityFile ? at : null;
}

// "vagrant ssh" can take a minute for every command on a busy Windows computer, so go to the machine
// directly, and use Vagrant for one that does not answer.
function directSsh(workspace) {
  const program = sshProgram();
  // Only Windows' own ssh knows NUL: the one of Git makes a file of that name.
  const nowhere = process.platform === "win32" && program === "ssh" ? "NUL" : "/dev/null";
  const known = new Map();
  const silent = new Set();
  const call = (at, command, timeout) => spawnSync(program, [
    "-i", at.IdentityFile, "-p", at.Port,
    "-o", "StrictHostKeyChecking=no", "-o", `UserKnownHostsFile=${nowhere}`,
    "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=5",
    `${at.User}@${at.HostName}`, command,
  ], { encoding: "utf8", timeout, windowsHide: true });
  return (host, command, timeout) => {
    if (silent.has(host)) return null;
    if (!known.has(host)) {
      const at = [addressFromApp, addressFromBuild, addressFromVagrant].reduce((found, ask) => {
        const next = found || ask(workspace, host);
        return found || (next && call(next, "true", 20000).status === 0 ? next : null);
      }, null);
      if (!at) {
        silent.add(host);
        process.stdout.write(`     ${host} is reached with "vagrant ssh", which is slower\n`);
        return null;
      }
      known.set(host, at);
    }
    return call(known.get(host), command, timeout);
  };
}

function makeVmLab(workspace) {
  const direct = directSsh(workspace);
  const inside = (host, script, timeout = COMMAND_MS) => {
    // Packed: the ssh of Git for Windows cuts very long commands short.
    const b64 = zlib.gzipSync(bootScript(script)).toString("base64");
    const command = `echo ${b64} | base64 -d | gzip -d | sudo sh`;
    return direct(host, command, timeout) || vagrant(workspace, ["ssh", host, "-c", command], timeout + 60 * 1000);
  };
  const run = (step) => {
    if (!step.on_node || !step.command) throw new Error(`"${step.title}" needs on_node and command`);
    return inside(step.on_node, step.command, stepMs(step));
  };
  const check = (v) =>
    inside(v.on_node, v.kind === "file" ? `test -e '${v.path}'` : v.command, 60000);
  const stop = (host) => vagrant(workspace, ["halt", "-f", host], 5 * 60 * 1000);
  return { inside, run, check, stop };
}

function makeLab(workspace) {
  if (!fs.existsSync(path.join(workspace, ".labforge-project"))) {
    if (fs.existsSync(path.join(workspace, "Vagrantfile"))) return makeVmLab(workspace);
  }
  const project = fs.readFileSync(path.join(workspace, ".labforge-project"), "utf8").trim();
  const container = (host) => {
    const r = docker([
      "ps", "-aq",
      "--filter", `label=com.docker.compose.project=${project}`,
      "--filter", `label=com.docker.compose.service=${host}`,
    ]);
    const id = (r.stdout || "").trim().split(/\s+/)[0];
    if (!id) throw new Error(`no container for machine ${host} in ${project}`);
    return id;
  };
  const inside = (host, script, timeout = COMMAND_MS) =>
    docker(["exec", "-u", "0", container(host), "sh", "-c", bootScript(script)], { timeout });
  const run = (step) => {
    if (step.argv) return docker(["exec", container(step.on_node), ...step.argv]);
    if (step.on_node) return inside(step.on_node, step.command, stepMs(step));
    const words = step.command.trim().split(/\s+/);
    if (words[0] !== "docker" || words[1] !== "compose") {
      throw new Error(`"${step.title}" has a command but no machine to run it on`);
    }
    return docker(["compose", "-p", project, ...words.slice(2)], { cwd: workspace });
  };
  const check = (v) => {
    if (v.argv) return docker(["exec", container(v.on_node), ...v.argv]);
    if (v.kind === "file") return inside(v.on_node, `test -e '${v.path}'`, 30000);
    return inside(v.on_node, v.command, 60000);
  };
  const stop = (host) => docker(["stop", "-t", "5", container(host)]);
  return { inside, run, check, stop };
}

function show(r) {
  process.stdout.write(`${r.ok ? "ok  " : "FAIL"} ${r.title} (${r.seconds || 0}s)\n`);
  if (!r.ok) process.stdout.write(`     ${r.error || r.check_output || ""}\n     output: ${r.output || ""}\n`);
}

function play(slug, workspace) {
  const lab = makeLab(workspace);
  return loadSteps(slug).steps.map((step) => {
    const out = { title: step.title, ok: true };
    const started = Date.now();
    try {
      if (step.command || step.argv) {
        const r = lab.run(step);
        out.exit = r.status;
        out.output = tail(r);
      }
      if (step.verify) {
        const end = Date.now() + VERIFY_MS;
        let r = lab.check(step.verify);
        while (r.status !== 0 && Date.now() < end) {
          sleep(3000);
          r = lab.check(step.verify);
        }
        out.ok = r.status === 0;
        if (!out.ok) out.check_output = tail(r);
      } else {
        out.checked = false;
      }
    } catch (err) {
      out.ok = false;
      out.error = String(err.message || err);
    }
    out.seconds = Math.round((Date.now() - started) / 1000);
    show(out);
    return out;
  });
}

function breakLab(slug, workspace) {
  const { breakIt } = loadSteps(slug);
  if (!breakIt) throw new Error(`steps/${slug}.json has no "break"`);
  const lab = makeLab(workspace);
  const r = breakIt.stop
    ? lab.stop(breakIt.stop)
    : lab.inside(breakIt.on_node, breakIt.command);
  const out = { title: `break: ${breakIt.stop || breakIt.command}`, ok: r.status === 0, output: tail(r) };
  show(out);
  return [out];
}

function main() {
  const args = {};
  for (let i = 2; i < process.argv.length; i++) {
    const a = process.argv[i];
    if (a === "--break") args.break = true;
    else args[a.replace(/^--/, "")] = process.argv[++i];
  }
  if (!args.slug || !args.workspace) {
    process.stderr.write("usage: play_steps.js --slug <id> --workspace <dir> [--break] [--out file]\n");
    process.exit(2);
  }
  const results = (args.break ? breakLab : play)(args.slug, args.workspace);
  if (args.out) fs.writeFileSync(args.out, JSON.stringify(results, null, 2));
  process.exit(results.every((r) => r.ok) ? 0 : 1);
}

module.exports = { loadSteps, makeVmLab, play, breakLab };
if (require.main === module) main();

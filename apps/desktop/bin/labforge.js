#!/usr/bin/env node
// `labforge` opens the desktop app. It starts Electron on this folder and returns at once.
const { spawn } = require("node:child_process");
const path = require("node:path");

const electron = require("electron");
const child = spawn(electron, [path.join(__dirname, "..")], { detached: true, stdio: "ignore", env: { ...process.env, LABFORGE_REPO: process.env.LABFORGE_REPO || path.resolve(__dirname, "..", "..", "..") } });
child.unref();

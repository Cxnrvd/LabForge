// Runs after `next build`, so the desktop app and the labforge command use this build as it is.
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const { stampBuild } = createRequire(import.meta.url)("../../desktop/src/web-build.js");
const webDir = resolve(dirname(fileURLToPath(import.meta.url)), "..");
stampBuild(webDir, process.env.LABFORGE_API_URL ?? "http://127.0.0.1:8000");

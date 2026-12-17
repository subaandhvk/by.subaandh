#!/usr/bin/env node
// npm run preview -- <id>     open HyperFrames Studio for a built reel on port 3002 (replaces any running preview)
// npm run preview -- --stop   stop it
// On the editing VM the link is $FT_PREVIEW_URL (your tailnet name); elsewhere http://localhost:3002.
import fs from "node:fs";
import path from "node:path";
import { cli, reelIdFromArgs, run, fail, log, color, rel } from "./lib/util.mjs";

const PORT = "3002";
const hf = (args) => run("npx", ["--no-install", "hyperframes", "preview", ...args], { allowFail: true, env: { HYPERFRAMES_TELEMETRY: "0" } });

cli(async () => {
  const argv = process.argv.slice(2);
  hf(["--kill-all"]); // one preview at a time: it owns the shared port
  if (argv.includes("--stop")) return log("preview stopped");
  const { id, dir } = reelIdFromArgs(argv);
  const build = path.join(dir, "build");
  if (!fs.existsSync(path.join(build, "index.html"))) fail(`${rel(build)} is not built yet. Run: npm run build -- ${id}`);
  const r = hf([rel(build), "--port", PORT, "--background", "--no-open"]);
  if (r.status !== 0) fail(`preview did not start:\n${(r.stderr || r.stdout || "").trim().split("\n").slice(-5).join("\n")}`);
  const url = process.env.FT_PREVIEW_URL || `http://localhost:${PORT}`;
  log(color.green(`✔ preview of ${id}: ${url}`));
});

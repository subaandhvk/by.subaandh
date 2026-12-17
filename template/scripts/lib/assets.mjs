// Reel media in the bucket: before a build, pull whatever the bucket has that this machine doesn't.
// Skipped when no bucket is configured (no live/cloud.json and no FT_BUCKET) or with --offline.
import fs from "node:fs";
import path from "node:path";
import { fail, run, pythonBin, step, ROOT } from "./util.mjs";

export function cloudConfigured() {
  if (process.env.FT_BUCKET) return true;
  const f = process.env.FT_CLOUD_CONFIG || path.join(ROOT, "live", "cloud.json");
  try { return !!JSON.parse(fs.readFileSync(f, "utf8")).bucket; } catch { return false; }
}

export function ensureAssets(id, argv = process.argv.slice(2)) {
  if (!cloudConfigured() || argv.includes("--offline")) return;
  step("Media: pull missing files from the bucket");
  const r = run(pythonBin(), [path.join("template", "assets", "cli.py"), "pull", id, "--auto"], { inherit: true, allowFail: true });
  if (r.status !== 0) fail(`Could not pull the media for ${id} (see above). To build with what is on this machine, add --offline.`);
}

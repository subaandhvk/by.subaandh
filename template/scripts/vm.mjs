#!/usr/bin/env node
// The on-demand editing VM (template/cloud/vm/). It stops itself when idle; start it when you want to edit.
//
//   npm run vm -- create      create or update it (template/cloud/vm/create.sh)
//   npm run vm -- start       start it (or: Google Cloud app → Compute Engine → ft-editor → Start)
//   npm run vm -- stop        stop it now
//   npm run vm -- status      running or stopped
//   npm run vm -- ssh         shell on it, through Google's IAP (no public SSH port)
//   npm run vm -- log         its boot log (installs, image build, dev container)
//   npm run vm -- preview     open its preview on this laptop at http://localhost:3002 (no Tailscale needed)
//   npm run vm -- save        push its work to GitHub now (also automatic at every stop): commits to their branch,
//                             uncommitted work to the branch vm-autosave
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { ROOT, fail, cli } from "./lib/util.mjs";

const NAME = "ft-editor";
const cloud = (() => { try { return JSON.parse(fs.readFileSync(path.join(ROOT, "live", "cloud.json"), "utf8")); } catch { return {}; } })();
const PROJECT = process.env.FT_PROJECT || cloud.project || "subaandh-editor";
const ZONE = process.env.FT_ZONE || cloud.zone || "europe-west1-b";
const G = ["--project", PROJECT, "--zone", ZONE];

function sh(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: "inherit", cwd: ROOT });
  if (r.error) fail(`Could not run ${cmd}: ${r.error.message}`);
  return r.status ?? 1;
}
const gcloud = (...a) => sh("gcloud", a);

cli(async () => {
  const [cmd, ...rest] = process.argv.slice(2);
  let status;
  switch (cmd) {
    case "create": status = sh(path.join(ROOT, "template", "cloud", "vm", "create.sh"), [PROJECT, ZONE, ...rest]); break;
    case "start": status = gcloud("compute", "instances", "start", NAME, ...G); break;
    case "stop": status = gcloud("compute", "instances", "stop", NAME, ...G); break;
    case "status": status = gcloud("compute", "instances", "describe", NAME, ...G, "--format=value(status,machineType.basename())"); break;
    case "ssh": status = gcloud("compute", "ssh", NAME, ...G, "--tunnel-through-iap", ...rest); break;
    case "log": status = gcloud("compute", "ssh", NAME, ...G, "--tunnel-through-iap", "--command",
      "sudo journalctl -u google-startup-scripts --no-pager -n 60 -o cat | grep -E 'ft-startup|startup-script' | tail -40"); break;
    case "preview":
      // SSH port forward through Google's IAP tunnel: the VM's 127.0.0.1:3002 → this machine's localhost:3002.
      console.log("Preview of the VM at http://localhost:3002 — keep this running; Ctrl-C to close.");
      status = gcloud("compute", "ssh", NAME, ...G, "--tunnel-through-iap", "--", "-N", "-L", "3002:127.0.0.1:3002");
      break;
    case "save": status = gcloud("compute", "ssh", NAME, ...G, "--tunnel-through-iap", "--command", "sudo -u ft /usr/local/sbin/ft-autosave"); break;
    default:
      console.log(fs.readFileSync(new URL(import.meta.url), "utf8").split("\n").slice(1, 12).map((l) => l.replace(/^\/\/ ?/, "")).join("\n"));
      status = cmd ? 1 : 0;
  }
  process.exit(status);
});

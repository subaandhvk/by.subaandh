#!/usr/bin/env node
// npm run pack                    → ../by-reels-template.zip (no node_modules, build/, takes/, vo/, broll/, live/)
// npm run pack -- --with-media <id>  → also includes reels/<id>/takes, vo, broll
import fs from "node:fs";
import path from "node:path";
import { cli, ROOT, run, fail, log, color, rel } from "./lib/util.mjs";

export const EXCLUDE = [
  "node_modules/*", "*/node_modules/*", ".venv/*", ".git/*", ".hyperframes/*", "*/.hyperframes/*", ".DS_Store", "*/.DS_Store",
  "reels/*/build/*", "reels/*/takes/*", "reels/*/vo/*", "reels/*/broll/*",
  "episodes/*/build/*", "episodes/*/camera/*", "episodes/*/broll/*",
  "live/*", // live/status.md holds private figures: it stays out of the zip (it is still tracked in git)
  "reels/*/numbers.json", // calculated tracker figures, private ones included
];

cli(async () => {
  const argv = process.argv.slice(2);
  const wi = argv.indexOf("--with-media");
  const withId = wi >= 0 ? argv[wi + 1] : null;
  if (wi >= 0 && (!withId || !fs.existsSync(path.join(ROOT, "reels", withId)))) fail("Usage: npm run pack -- --with-media <id>  (reels/<id> must exist)");
  const out = path.resolve(ROOT, "..", "by-reels-template.zip");
  fs.rmSync(out, { force: true });
  const name = path.basename(ROOT);
  // zip from the parent so the archive unpacks into one folder.
  run("zip", ["-rq", "-X", out, name, "-x", ...EXCLUDE.map((e) => `${name}/${e}`)], { cwd: path.dirname(ROOT) });
  if (withId) {
    const dirs = ["takes", "vo", "broll"].map((d) => `${name}/reels/${withId}/${d}`).filter((d) => fs.existsSync(path.join(path.dirname(ROOT), d)));
    if (dirs.length) run("zip", ["-rq", "-X", out, ...dirs, "-x", "*/.DS_Store"], { cwd: path.dirname(ROOT) });
  }
  const mb = (fs.statSync(out).size / 1e6).toFixed(1);
  log(color.green(`✔ ${out}`) + `  (${mb} MB${withId ? `, with media for ${withId}` : ""})`);
});

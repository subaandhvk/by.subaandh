#!/usr/bin/env node
// npm run stills -- <id>             → reels/<id>/build/stills/<NN>_<type>.png — one frame per beat, after its key animation
// npm run stills -- <id> --moments   → also one frame just after every pacing moment and face-led switch
//                                      (<NN>_<type>_m<K>.png), to check each change of picture
import fs from "node:fs";
import path from "node:path";
import { cli, reelIdFromArgs, run, readJSON, fail, log, color, rel } from "./lib/util.mjs";

cli(async () => {
  const { id, dir } = reelIdFromArgs();
  const B = path.join(dir, "build");
  if (!fs.existsSync(path.join(B, "timeline.json"))) fail(`Build first: npm run build -- ${id}`);
  const tl = readJSON(path.join(B, "timeline.json"));
  const withMoments = process.argv.includes("--moments");
  const shots = [];
  tl.beats.forEach((b, i) => {
    const nn = String(i).padStart(2, "0");
    const last = Math.max(b.sync_time, ...(b.item_times || []), ...b.segments.map((s) => s.sync_time));
    shots.push({ t: +Math.min(b.end - 0.05, last + 1.7).toFixed(2), name: `${nn}_${b.type}` });
    if (!withMoments) return;
    const changes = [...(b.moments || []).map((m) => m.t), ...(b.face_states || []).map((s) => s.start).filter((t) => t > b.start)];
    [...new Set(changes)].sort((a, c) => a - c).forEach((t, k) => {
      shots.push({ t: +Math.min(b.end - 0.05, t + 0.6).toFixed(2), name: `${nn}_${b.type}_m${k + 1}` });
    });
  });
  shots.sort((a, c) => a.t - c.t);
  for (let i = 1; i < shots.length; i++) if (shots[i].t <= shots[i - 1].t) shots[i].t = +(shots[i - 1].t + 0.05).toFixed(2);
  const outDir = path.join(B, "stills");
  fs.rmSync(outDir, { recursive: true, force: true });
  const r = run("npx", ["--no-install", "hyperframes", "snapshot", B, "--at", shots.map((s) => s.t).join(","), "--no-end", "-o", outDir], { allowFail: true, env: { HYPERFRAMES_TELEMETRY: "0" } });
  if (r.status !== 0) fail(`hyperframes snapshot failed:\n${r.stderr || r.stdout}`);
  const pngs = fs.readdirSync(outDir).filter((f) => /^frame-\d+.*\.png$/.test(f))
    .sort((a, c) => Number(a.match(/^frame-(\d+)/)[1]) - Number(c.match(/^frame-(\d+)/)[1]));   // numeric: frame-100 after frame-99
  pngs.forEach((f, i) => {
    if (shots[i]) fs.renameSync(path.join(outDir, f), path.join(outDir, `${shots[i].name}.png`));
  });
  log(color.green(`✔ ${pngs.length} stills → ${rel(outDir)}`));
});

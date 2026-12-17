#!/usr/bin/env node
// npm run render -- <id> [--quality draft|looks|delivery] [--suffix _no_caption]
//   HyperFrames renders build/index.html (silent) → mix the processed lines (adelay + amix + limiter)
//   → master to ~−14.5 LUFS → mux AAC 192k → build/<id>_final.mp4 (or build/<id>_final<suffix>.mp4), report integrated LUFS.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { cli, reelIdFromArgs, step, log, color, run, ffmpeg, readJSON, rel, fail, probe } from "./lib/util.mjs";
import { measureLUFS } from "./lib/media.mjs";
import { cloudConfigured } from "./lib/assets.mjs";

const TARGET_LUFS = -14.5;

export async function render(id, dir, { quality, suffix = "" } = {}) {
  if (suffix && !/^[A-Za-z0-9_-]+$/.test(suffix)) fail(`--suffix: letters, digits, _ and - only (got "${suffix}")`);
  const B = path.join(dir, "build");
  const tlFile = path.join(B, "timeline.json");
  if (!fs.existsSync(tlFile) || !fs.existsSync(path.join(B, "index.html"))) fail(`reels/${id}/build/ is not built yet. Run: npm run build -- ${id}`);
  const tl = readJSON(tlFile);
  for (const a of [...tl.audio, ...(tl.sfx || [])]) if (!fs.existsSync(path.join(B, a.src))) fail(`missing ${rel(path.join(B, a.src))} — rebuild`);

  step("Render video (HyperFrames)");
  const silent = path.join(B, `${id}_video.mp4`);
  const hfArgs = ["hyperframes", "render", B, "-o", silent, "--fps", "30"];
  if (quality) hfArgs.push("--quality", quality);
  const r = run("npx", ["--no-install", ...hfArgs], { inherit: true, allowFail: true, env: { HYPERFRAMES_TELEMETRY: "0", HYPERFRAMES_SKIP_SKILLS: "1" } });
  if (r.status !== 0 || !fs.existsSync(silent)) fail("hyperframes render failed (see above).");

  step("Mix voice lines (adelay + amix + limiter)");
  const D = tl.duration.toFixed(3);
  const mix = path.join(B, "cache", `${id}_mix.wav`);
  fs.mkdirSync(path.dirname(mix), { recursive: true });
  // The voice lines, then any sound effects ("ticks", at their gain).
  const all = [...tl.audio, ...(tl.sfx || [])];
  const inputs = all.flatMap((a) => ["-i", path.join(B, a.src)]);
  const delays = all.map((a, i) => `[${i}:a]aformat=sample_rates=48000:channel_layouts=stereo,${a.gain != null ? `volume=${a.gain},` : ""}adelay=${Math.round(a.start * 1000)}:all=1[d${i}]`);
  const mixIn = all.map((_, i) => `[d${i}]`).join("");
  const graph = all.length
    ? `${delays.join(";")};${mixIn}amix=inputs=${all.length}:normalize=0:dropout_transition=0,apad,atrim=0:${D},alimiter=limit=0.89:level=false[m]`
    : `anullsrc=r=48000:cl=stereo,atrim=0:${D}[m]`;
  ffmpeg([...inputs, "-filter_complex", graph, "-map", "[m]", "-c:a", "pcm_s16le", "-ar", "48000", mix]);

  step(`Master to ${TARGET_LUFS} LUFS + mux AAC 192k`);
  const pre = measureLUFS(mix);
  const gain = pre && Number.isFinite(pre.I) ? TARGET_LUFS - pre.I : 0;
  const final = path.join(B, `${id}_final${suffix}.mp4`);
  ffmpeg(["-i", silent, "-i", mix, "-filter_complex", `[1:a]volume=${gain.toFixed(2)}dB,alimiter=limit=0.89:level=false:attack=3:release=50[a]`,
    "-map", "0:v:0", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", "-movflags", "+faststart", final]);
  const post = measureLUFS(final);
  const info = probe(final);
  fs.rmSync(silent, { force: true });

  log(`  duration   ${info.duration.toFixed(2)}s (${info.video.width}×${info.video.height})`);
  log(`  loudness   ${post ? `${post.I.toFixed(1)} LUFS integrated · ${post.TP.toFixed(1)} dBTP · LRA ${post.LRA.toFixed(1)}` : "n/a"}  (target ≈ ${TARGET_LUFS})`);
  log(color.green(`\n✔ ${rel(final)}`));
  if (cloudConfigured()) log(color.dim(`  To store it with the reel's media and get a phone link: npm run assets -- push ${id} && npm run assets -- link ${id}`));
  return { final, lufs: post };
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  cli(async () => {
    const { id, dir } = reelIdFromArgs();
    const qi = process.argv.indexOf("--quality"), si = process.argv.indexOf("--suffix");
    await render(id, dir, { quality: qi > 0 ? process.argv[qi + 1] : undefined, suffix: si > 0 ? process.argv[si + 1] : "" });
  });
}

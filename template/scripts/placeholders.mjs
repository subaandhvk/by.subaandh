#!/usr/bin/env node
// npm run placeholders -- <id>
// Fills ONLY missing media so you can preview a layout before recording:
//   takes/<take>_placeholder.mp4  solid colour + spoken line (TTS)
//   vo/vo_placeholder.wav         every vo_line read once (TTS)
//   broll/<file>                  solid colour test clip, 8 s
// TTS: macOS `say` → HyperFrames Kokoro (`npx hyperframes tts`) → sine tone with a word-timing sidecar.
// Never generates data CSVs: numbers must come from your records.
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { cli, reelIdFromArgs, step, log, warn, color, ffmpeg, probe, run, TEMPLATE, listMedia, rel, VIDEO_EXT } from "./lib/util.mjs";
import { loadReel, takeFiles } from "./lib/reel.mjs";
import { ensureNumbers } from "./lib/numbers.mjs";
import { ensureAssets } from "./lib/assets.mjs";

const FONT = path.join(TEMPLATE, "fonts", "poppins-latin-700-normal.woff");
const COLOURS = ["0x2B3A35", "0x3A2E2A", "0x2A3240", "0x3B3622", "0x33283A", "0x22383A", "0x3A2632"];
const hash = (s) => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);
const dt = (s) => String(s).replace(/\\/g, "\\\\").replace(/'/g, "\u2019").replace(/:/g, "\\:").replace(/%/g, "\\%").replace(/,/g, "\\,");

function has(cmd) { return spawnSync("sh", ["-c", `command -v ${cmd}`]).status === 0; }

/** Speak `text` into a 48 kHz mono WAV. Returns "say" | "kokoro" | "sine". */
function tts(text, outWav, tmpDir) {
  text = text.replace(/~~/g, ""); // a ~~struck~~ word is still said (the build matches it, then cuts it)
  if (has("say")) {
    const aiff = path.join(tmpDir, `tts_${hash(text)}.aiff`);
    const r = spawnSync("say", ["-r", "175", "-o", aiff, text]);
    if (r.status === 0 && fs.existsSync(aiff)) {
      ffmpeg(["-i", aiff, "-af", "adelay=300:all=1,apad=pad_dur=0.35", "-ar", "48000", "-ac", "1", outWav]);
      return "say";
    }
  }
  const k = spawnSync("npx", ["--no-install", "hyperframes", "tts", text, "-o", outWav], { encoding: "utf8", env: { ...process.env, HYPERFRAMES_TELEMETRY: "0" } });
  if (k.status === 0 && fs.existsSync(outWav)) return "kokoro";
  // Sine fallback + sidecar timings so the transcript step still has words.
  const words = text.split(/\s+/).filter(Boolean);
  const per = 0.36, lead = 0.3, dur = lead + words.length * per + 0.35;
  ffmpeg(["-f", "lavfi", "-i", `sine=frequency=220:sample_rate=48000:duration=${dur.toFixed(2)}`, "-af", "volume=0.25", "-ac", "1", outWav]);
  fs.writeFileSync(outWav.replace(/\.[^.]+$/, ".words.json"), JSON.stringify({ words: words.map((w, i) => ({ word: w, start: +(lead + i * per).toFixed(3), end: +(lead + i * per + per * 0.85).toFixed(3) })) }, null, 1));
  return "sine";
}

function solidClip(out, label, sub, seconds, audioWav) {
  const col = COLOURS[hash(label) % COLOURS.length];
  const vf = [
    `drawtext=fontfile='${FONT}':text='${dt(label)}':fontcolor=white@0.85:fontsize=64:x=(w-tw)/2:y=h*0.42`,
    sub ? `drawtext=fontfile='${FONT}':text='${dt(sub.slice(0, 38))}':fontcolor=white@0.55:fontsize=38:x=(w-tw)/2:y=h*0.42+100` : null,
    `drawtext=fontfile='${FONT}':text='PLACEHOLDER':fontcolor=white@0.35:fontsize=30:x=(w-tw)/2:y=h*0.42-80`,
  ].filter(Boolean).join(",");
  const args = ["-f", "lavfi", "-i", `color=c=${col}:s=1080x1920:r=30:d=${seconds.toFixed(2)}`];
  if (audioWav) args.push("-i", audioWav);
  args.push("-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p");
  if (audioWav) args.push("-c:a", "aac", "-b:a", "160k", "-shortest");
  args.push(out);
  ffmpeg(args);
}

cli(async () => {
  const { id, dir } = reelIdFromArgs();
  ensureAssets(id); // real media in the bucket must never be replaced by placeholders
  ensureNumbers(id, dir);
  const { beats } = await loadReel(dir, { checkMedia: false });
  const tmp = path.join(dir, "build", "cache", "placeholders");
  fs.mkdirSync(tmp, { recursive: true });
  for (const d of ["takes", "vo", "broll"]) fs.mkdirSync(path.join(dir, d), { recursive: true });
  let made = 0, engine = null;

  step("Face takes");
  for (const b of beats.filter((b) => b.comp.x.audio === "take")) {
    const take = b.segments[0].take;
    if (takeFiles(dir, take).length) { log(`  ✓ ${take} (recorded)`); continue; }
    const wav = path.join(tmp, `take_${take}.wav`);
    engine = tts(b.raw.vo_line, wav, tmp);
    const out = path.join(dir, "takes", `${take}_placeholder.mp4`);
    solidClip(out, `FACE · ${take}`, b.raw.vo_line, probe(wav).duration, wav);
    const side = wav.replace(/\.wav$/, ".words.json");
    if (fs.existsSync(side)) fs.renameSync(side, out.replace(/\.mp4$/, ".words.json"));
    log(`  + ${rel(out)}`); made++;
  }

  // Speak lines into one WAV (with the sine fallback's word timings merged into one sidecar). Returns its path.
  const speakLines = (lines, out, tag) => {
    const parts = lines.map((l, i) => { const w = path.join(tmp, `${tag}_${i}.wav`); engine = tts(l, w, tmp); return w; });
    const list = path.join(tmp, `${tag}_concat.txt`);
    fs.writeFileSync(list, parts.map((p) => `file '${p}'`).join("\n"));
    ffmpeg(["-f", "concat", "-safe", "0", "-i", list, "-ar", "48000", "-ac", "1", out]);
    if (parts.every((p) => fs.existsSync(p.replace(/\.wav$/, ".words.json")))) {
      let off = 0; const words = [];
      for (const p of parts) {
        for (const w of JSON.parse(fs.readFileSync(p.replace(/\.wav$/, ".words.json"))).words) words.push({ ...w, start: +(w.start + off).toFixed(3), end: +(w.end + off).toFixed(3) });
        off += probe(p).duration;
      }
      fs.writeFileSync(out.replace(/\.[^.]+$/, ".words.json"), JSON.stringify({ words }, null, 1));
    }
    return out;
  };
  const lineSegs = beats.filter((b) => b.comp.x.audio === "vo").flatMap((b) => b.segments.filter((s) => !s.take));
  const faceLines = lineSegs.filter((s) => s.face).map((s) => s.vo_line);
  const voLines = lineSegs.filter((s) => !s.face).map((s) => s.vo_line);

  step("Voice-over");
  if (voLines.length && !listMedia(path.join(dir, "vo")).length) {
    const out = speakLines(voLines, path.join(dir, "vo", "vo_placeholder.wav"), "vo");
    log(`  + ${rel(out)} (${voLines.length} lines)`); made++;
  } else log(voLines.length ? "  ✓ vo/ has recordings" : "  (no VO lines)");

  if (faceLines.length) {
    step("Script on camera (face-led)");
    const takeNames = beats.filter((b) => b.comp.x.audio === "take").map((b) => b.segments[0].take);
    const camera = listMedia(path.join(dir, "takes"), VIDEO_EXT).filter((f) => !takeNames.some((t) => path.basename(f).startsWith(t)));
    if (camera.length) log(`  ✓ takes/ has ${camera.length} script recording(s)`);
    else {
      const wav = speakLines(faceLines, path.join(tmp, "script.wav"), "script");
      const out = path.join(dir, "takes", "script_placeholder.mp4");
      solidClip(out, "FACE · script", `${faceLines.length} lines on camera`, probe(wav).duration, wav);
      const side = wav.replace(/\.wav$/, ".words.json");
      if (fs.existsSync(side)) fs.renameSync(side, out.replace(/\.mp4$/, ".words.json"));
      log(`  + ${rel(out)} (${faceLines.length} lines)`); made++;
    }
  }

  step("B-roll");
  const seen = new Set();
  for (const b of beats) for (const s of b.segments) for (const f of s.broll) {
    if (seen.has(f)) continue; seen.add(f);
    const out = path.join(dir, "broll", f);
    if (fs.existsSync(out)) { log(`  ✓ ${f}`); continue; }
    solidClip(out, f.replace(/\.[^.]+$/, ""), s.broll_note || "", 8);
    log(`  + ${rel(out)}`); made++;
  }

  step("Data");
  for (const b of beats) if (b.raw.data && !fs.existsSync(path.join(dir, b.raw.data))) warn(`${b.raw.data} is missing — placeholders never invent numbers; add the CSV from your records.`);

  log(color.green(`\n✔ ${made} placeholder file(s) created${engine ? ` (voice: ${engine})` : ""}. Replace them with real recordings, same names or new ones.`));
});

#!/usr/bin/env node
// npm run build -- <id> [--no-captions]   (--no-captions: this build without spoken-word captions; reel.json unchanged)
//   1. whisperx word timestamps on takes/ + vo/ → match lines → best take → drop fillers → build/transcript.json
//   2. voice chain per line → build/media/a_<key>.wav
//   3. video: HLG→SDR, 9:16 crop, warm grade, sharpen, circle crop, blur → build/media/*.mp4
//   4. build/timeline.json from real audio lengths (+ build/index.html, the HyperFrames composition)
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { cli, reelIdFromArgs, step, log, warn, color, run, writeJSON, readJSON, pythonBin, listMedia, rel, fail, round, VIDEO_EXT, TEMPLATE } from "./lib/util.mjs";
import { loadReel, takeFiles } from "./lib/reel.mjs";
import { processVoice, processTake, processBroll } from "./lib/media.mjs";
import { buildTimeline } from "./lib/timeline.mjs";
import { orbitRing } from "./lib/pacing.mjs";
import { compose } from "./lib/compose.mjs";
import { ensureNumbers } from "./lib/numbers.mjs";
import { ensureAssets } from "./lib/assets.mjs";

export async function build(id, dir, { noCaptions = false } = {}) {
  const B = path.join(dir, "build");
  const M = path.join(B, "media");
  fs.mkdirSync(M, { recursive: true });

  ensureAssets(id);
  ensureNumbers(id, dir);
  step(`Validate reels/${id}/reel.json`);
  const loaded = await loadReel(dir, { checkMedia: true });
  const { reel, beats, registry } = loaded;
  reel.id = reel.id || id;
  if (noCaptions) { reel.captions = false; log("  --no-captions: no spoken-word captions in this build"); }
  log(`  ${beats.length} beats · ${loaded.money ? "money reel" : "non-money reel"}${loaded.numbers ? ` · tracker numbers as of ${loaded.numbers.as_of}` : ""} · OK`);

  // ---------------------------------------------------------------- 1. transcript
  step("Transcribe + match lines (whisperx)");
  const voFiles = listMedia(path.join(dir, "vo"));
  const cameraFiles = listMedia(path.join(dir, "takes"), VIDEO_EXT);   // face-led: the script recorded on camera
  const lines = [];
  for (const b of beats) {
    if (b.comp.x.audio === "none" || b.silent) continue;
    for (const s of b.segments) {
      if (s.take) lines.push({ key: s.key, text: b.raw.vo_line, kind: "take", files: takeFiles(dir, s.take) });
      else if (s.face) lines.push({ key: s.key, text: s.vo_line, kind: "face", files: s.face_take ? takeFiles(dir, s.face_take) : cameraFiles });
      else lines.push({ key: s.key, text: s.vo_line, kind: "vo", files: voFiles });
    }
  }
  const jobs = { out: path.join(B, "transcript.json"), cache: path.join(B, "cache", "whisper"), model: process.env.REEL_WHISPER_MODEL || "small.en", pauses: reel.pauses || null, lines };
  writeJSON(path.join(B, "jobs.json"), jobs);
  const py = run(pythonBin(), [path.join("template", "scripts", "transcribe.py"), path.join(B, "jobs.json")], { inherit: true, allowFail: true });
  if (py.status !== 0) fail("Transcription / line matching failed (see above).");
  const transcript = readJSON(jobs.out);

  // ---------------------------------------------------------------- 2. voice
  step("Voice: highpass → denoise → EQ → compressor → loudnorm −15 LUFS → fades");
  const audioDur = {};
  for (const l of lines) {
    const t = transcript.lines[l.key];
    const out = path.join(M, `a_${l.key}.wav`);
    audioDur[l.key] = round(processVoice(t.file, t.segments, out));
    log(`  ${l.key.padEnd(6)} ${audioDur[l.key].toFixed(2)}s  ← ${path.basename(t.file)}`);
  }

  // ---------------------------------------------------------------- 4 (timing first, video needs the lengths)
  const timeline = buildTimeline({ reel, beats, lines: transcript.lines, audioDur });

  // ---------------------------------------------------------------- face position + head rings
  // Only when something is placed around the face: a head ring ("orbit") or a list with floating tiles.
  const needsFace = timeline.beats.some((b) => b.orbit || b.type === "split" || (b.zoom_moves || []).length || (b.marks || []).length || (b.props?.items || []).some((it) => it.tile));
  if (needsFace) {
    step("Face position (OpenCV) for head rings and tiles");
    const srcOf = (b) => (b.take ? transcript.lines[b.take.key]?.file : b.faces[0] ? transcript.lines[b.faces[0].key]?.file : null);
    const files = [...new Set(timeline.beats.filter((b) => !b.voice_only).map(srcOf).filter(Boolean))];
    // Voice only: no face on screen, so everything is placed around the middle of the screen (where the pie sits).
    const VOICE_ONLY_FACE = { cx: 0.5, cy: 0.365, w: 0.4, h: 0.22 };
    const r = !files.length ? { status: 0, stdout: "{}" } : run(pythonBin(), [path.join("template", "scripts", "face_box.py"), path.join(B, "cache", "face_box.json"), ...files], { allowFail: true });
    const boxes = r.status === 0 ? JSON.parse(r.stdout.trim().split("\n").pop()) : {};
    if (r.status !== 0) warn(`face position not found (${(r.stderr || "").trim().split("\n").pop()}): rings and tiles use a centred default`);
    for (const b of timeline.beats) {
      const f = srcOf(b);
      b.face_box = b.voice_only ? VOICE_ONLY_FACE : (f && boxes[f]) || null;
      if (f && !boxes[f] && !b.voice_only) warn(`no face found in ${path.basename(f)}: rings and tiles there use a centred default`);
      if (!b.orbit) continue;
      b.orbit.items = b.orbit.items.map((it) => {
        if (!/\.png$/i.test(it)) return { icon: it, w: 54, h: 54 };
        // Logos: the same visual weight whatever their shape (area ≈ 4,200 px², at most 150 × 64 px).
        const buf = fs.readFileSync(path.join(dir, "broll", it));
        const iw = buf.readUInt32BE(16), ih = buf.readUInt32BE(20);
        let w = Math.sqrt(4200 * iw / ih), h = w * ih / iw;
        const k = Math.min(1, 150 / w, 64 / h);
        w *= k; h *= k;
        fs.copyFileSync(path.join(dir, "broll", it), path.join(M, it));
        return { src: `media/${it}`, w: Math.round(w), h: Math.round(h) };
      });
      // Sized so the widest chip (see compose.mjs: logo + 44 px, icon disc 96 px) stays whole at the beat's biggest punch-in.
      const half = Math.max(...b.orbit.items.map((it) => (it.src ? it.w + 44 : 96))) / 2;
      // The biggest punch-in while the ring is up: the one in force at `from`, and any that start before `until`.
      const zs = b.zooms || [];
      const atFrom = zs.filter((z) => z.t <= b.orbit.from).pop();
      const zoom = Math.max(1, atFrom ? atFrom.scale : 1, ...zs.filter((z) => z.t > b.orbit.from && z.t < b.orbit.until + 0.4).map((z) => z.scale));
      // Voice only: no head to circle or hide behind, so a wide, tilted ring around the middle of the screen.
      b.orbit.ring = b.voice_only ? { cx: 540, cy: 760, rx: Math.min(400, 540 - 24 - half), ry: 150, head: 1 } : orbitRing(b.face_box, { half, zoom });
      log(`  beat ${b.index}: ring of ${b.orbit.items.length} around the face at (${b.orbit.ring.cx}, ${b.orbit.ring.cy}) px, ${b.orbit.from.toFixed(2)}–${b.orbit.until.toFixed(2)}s`);
    }
  }

  // ---------------------------------------------------------------- 3. video
  step("Video: HLG→SDR · 9:16 · warm grade · sharpen · circle crop · blur");
  // "punch" and beat "zoom" moves: face clips larger, to stay sharp at the biggest size.
  const maxZoom = Math.max(timeline.punch ? Math.max(...timeline.punch) : 1, ...timeline.beats.flatMap((b) => (b.zoom_moves || []).map((z) => z.to)));
  for (const b of timeline.beats) {
    // Voice only: no face video to make (the voice comes from the takes as usual); its b-roll is still made below.
    for (const f of b.voice_only ? [] : b.faces) {
      // Face-led: the same reading as the line's audio, so lips match; held on its last frame for the tail.
      const tr = transcript.lines[f.key];
      const r = processTake(tr.file, tr.segments, path.join(B, f.out), { blur: false, preroll: 0, tail: f.duration - audioDur[f.key], maxZoom, skin: reel.skin });
      log(`  ${f.out}  face ← ${path.basename(tr.file)}${r.held ? "  (speech after the line: last frame held)" : ""}`);
    }
    if (b.take && !b.voice_only) {
      const t = transcript.lines[b.take.key];
      const r = processTake(t.file, t.segments, path.join(B, b.take.out), { circle: b.take.circle, blur: b.blur, preroll: b.take.preroll, tail: b.duration - audioDur[b.take.key], maxZoom, skin: reel.skin });
      log(`  ${b.take.out}  ${b.take.circle ? "circle " : ""}${r.hdr ? "HLG→SDR " : ""}${b.blur ? "blur " : ""}${r.held ? " (speech after the line: last frame held)" : ""}`);
    }
    for (const c of b.broll) {
      const r = processBroll(path.join(dir, "broll", c.file), c.duration, path.join(B, c.out), { blur: c.blur, in: c.in, until: c.until, x: c.x, y: c.y, zoom: c.zoom, grade: c.grade });
      log(`  ${c.out}  ${c.duration.toFixed(2)}s ← broll/${c.file}${c.in != null ? ` @${c.in}s` : ""} ${r.hdr ? "HLG→SDR " : ""}${c.blur ? "blur" : ""}`);
    }
  }

  // Sound effects ("ticks") and the loop frame ("loop_end": the hook take's first frame, as it plays at 0 s).
  for (const src of new Set(timeline.sfx.map((x) => x.src))) fs.copyFileSync(path.join(TEMPLATE, "sfx", path.basename(src)), path.join(B, src));
  const loop = timeline.beats[timeline.beats.length - 1].loop;
  if (loop && loop.frame) run("ffmpeg", ["-v", "error", "-y", "-i", path.join(B, loop.from || timeline.beats[0].take.out), "-frames:v", "1", "-q:v", "2", path.join(B, loop.frame)]);

  // ---------------------------------------------------------------- timeline + composition
  step("Timeline + composition");
  writeJSON(path.join(B, "timeline.json"), timeline);
  compose(B, timeline, registry);
  for (const b of timeline.beats) {
    const face = b.face_states ? ` · face ${b.face_states.filter((s) => s.face).length}/${b.face_states.length}` : "";
    log(`  ${String(b.index).padStart(2)} ${b.type.padEnd(15)} ${b.start.toFixed(2).padStart(6)}s +${b.duration.toFixed(2)}s  sync@${b.sync_time.toFixed(2)}  ${b.transition_in}` +
      (b.moments.length ? `  +${b.moments.length} ${b.moments[0].kind}` : "") + face);
    const reused = b.shots.filter((s) => s.reused);
    if (reused.length) log(color.dim(`      ${reused.length} b-roll shot(s) reuse a clip, reframed: record more clips for this line for more variety`));
  }
  if (timeline.pace) log(`  pace: a change at least every ${timeline.pace + 0.5}s` + (timeline.face_led ? ` · face on screen ${Math.round(timeline.face_share * 100)} %` : ""));
  log(`  total ${timeline.duration.toFixed(2)}s${timeline.target_duration_s != null ? ` (target ${timeline.target_duration_s}s)` : ""}`);
  if (timeline.over_target) warn(`Reel is ${timeline.duration.toFixed(1)}s — more than 3 s over target_duration_s (${timeline.target_duration_s}s). Tighten lines or cut a beat.`);
  log(color.green(`\n✔ build ready: ${rel(path.join(B, "index.html"))}`));
  return timeline;
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  cli(async () => {
    const { id, dir } = reelIdFromArgs();
    await build(id, dir, { noCaptions: process.argv.includes("--no-captions") });
  });
}

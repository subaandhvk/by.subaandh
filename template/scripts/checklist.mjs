#!/usr/bin/env node
// npm run checklist -- <id>  →  reels/<id>/RECORD.md (face takes, VO script, b-roll shot list; tick boxes throughout)
import fs from "node:fs";
import path from "node:path";
import { cli, reelIdFromArgs, log, color, rel } from "./lib/util.mjs";
import { loadReel, loadCategories, MONEY_SMALL_PRINT } from "./lib/reel.mjs";
import { ensureNumbers } from "./lib/numbers.mjs";
import { paceSettings } from "./lib/pacing.mjs";

// Rough spoken length of a line before it is recorded: about 2.6 words a second, plus the 0.25 s tail.
const estSeconds = (line) => Math.max(1.5, String(line || "").split(/\s+/).filter(Boolean).length / 2.6) + 0.25;

cli(async () => {
  const { id, dir } = reelIdFromArgs();
  ensureNumbers(id, dir);
  const { reel, beats, money, category, numbers } = await loadReel(dir, { checkMedia: false });
  // Face-take setup comes from the reel's category; reels without one get the lifestyle setup.
  const SETUP = (category || loadCategories().lifestyle).face_setup;
  const L = [];
  L.push(`# Record — ${reel.title || id}`, "");
  L.push(`Reel \`${id}\`${category ? ` · ${category.label.toLowerCase()}` : ""} · ${beats.length} beats${reel.target_duration_s ? ` · target ${reel.target_duration_s}s` : ""}${money ? ` · money reel (ends with “${MONEY_SMALL_PRINT}”)` : ""}`, "");
  if (numbers) L.push(`Numbers from the tracker as of **${numbers.as_of}**. They are recalculated on every build: if a figure changes, re-record the lines that say it.`, "");
  L.push("When done: `npm run all -- " + id + "`", "");

  // 1. Face takes
  const faces = beats.filter((b) => b.raw.take);
  L.push("## 1. Face takes", "");
  if (!faces.length) L.push("_No face takes in this reel._", "");
  else {
    L.push("### Setup", "", ...SETUP.map((s) => `- [ ] ${s}`), "");
    L.push(`Record **3–4 takes of each line**. Save as \`takes/<take>.mov\`, \`takes/<take>_2.mov\`, … — any file starting with the take name counts; the build picks the best one.`, "");
    for (const b of faces) {
      const take = b.segments[0].take;
      const ext = (String(b.raw.take).match(/\.[a-z0-9]{2,4}$/i) || [".mov"])[0];
      L.push(`### \`${take}\` — ${b.type}`, "", `> ${b.raw.vo_line}`, "");
      if (b.raw.sync_word) L.push(`Land on **“${b.raw.sync_word}”**.`, "");
      L.push(...[1, 2, 3, 4].map((n) => `- [ ] take ${n}${n === 4 ? " (optional)" : ""} → \`takes/${take}${n === 1 ? "" : "_" + n}${ext}\``), "");
    }
  }

  // 2. VO script — or, in a face-led reel, the same lines said on camera
  const vo = [], script = [];
  for (const b of beats) {
    if (b.comp.x.audio !== "vo") continue;
    for (const s of b.segments) if (!s.take) (s.face ? script : vo).push({ line: s.vo_line, sync: s.sync_word, type: b.type });
  }
  if (script.length) {
    L.push("## 2. Script on camera (face-led)", "");
    L.push("Say **every line below on camera**, same setup as the face takes. Record the whole script in order, **2–3 times**, " +
      "as one continuous take each time (pause and restart a line if you stumble: the edit keeps the best reading of each line). " +
      "Save into `takes/` with any name that doesn't start with a face-take name, e.g. `takes/script_1.mov`.", "");
    L.push(`Your face shows about ${Math.round((reel.face_share ?? 0.3) * 100)} % of the time (\`face_share\`); the graphics take over whenever a number or item lands.`, "");
    script.forEach((v, i) => {
      L.push(`${i + 1}. ${v.line}${v.sync ? `  — _stress **${v.sync}**_` : ""}`);
    });
    L.push("", "- [ ] pass 1   - [ ] pass 2   - [ ] pass 3 (optional)", "");
  }
  if (!(script.length && !vo.length)) L.push("## 0. Voice-over script", "");
  if (!vo.length) { if (!script.length) L.push("_No voice-over in this reel._", ""); }
  else {
    L.push("Read it **in one sitting**, same mic, same distance. Read **each line twice** (pause ~1 s between reads). Save to `vo/` (one file is fine, e.g. `vo/vo_1.wav`).", "");
    vo.forEach((v, i) => {
      L.push(`${i + 1}. ${v.line}${v.sync ? `  — _stress **${v.sync}**_` : ""}`);
      L.push(`   - [ ] read 1   - [ ] read 2`);
    });
    L.push("");
  }

  // B-roll needed for the pace: one clip per pace interval of each line.
  const pace = paceSettings(reel);
  const perLine = [];
  if (pace) for (const b of beats) for (const s of b.segments) {
    if (!s.broll.length) continue;
    const est = estSeconds(s.vo_line);
    const need = Math.ceil(est / pace.target);
    perLine.push({ line: s.vo_line, est, need, have: s.broll.length });
  }

  // 3. B-roll
  const rows = [];
  // Clips drawn from graphics.json (npm run graphics) are not filmed.
  const gfx = path.join(dir, "graphics.json");
  const drawn = new Set(fs.existsSync(gfx) ? Object.keys(JSON.parse(fs.readFileSync(gfx, "utf8")).clips || {}).map((n) => `${n}.mp4`) : []);
  let graphics = 0;
  for (const b of beats) for (const s of b.segments) for (const f of s.broll) {
    if (drawn.has(path.basename(f))) graphics++;
    else rows.push({ note: s.broll_note || "—", file: f, type: b.type });
  }
  L.push("## 3. B-roll", "");
  if (graphics) L.push(`${graphics} graphic clip(s) are drawn, not filmed: \`npm run graphics -- ${id}\`.`, "");
  if (!rows.length) L.push(graphics ? "_Nothing to film._" : "_No b-roll in this reel._", "");
  else {
    L.push("Vertical, 4K 30 fps, HDR off, steady. **5–8 s each.** Save into `broll/` with exactly these names.", "");
    L.push("| ✓ | Shot (broll_note) | File | Beat |", "|---|---|---|---|");
    const seen = new Set();
    for (const r of rows) { if (seen.has(r.file)) continue; seen.add(r.file); L.push(`| [ ] | ${r.note} | \`broll/${r.file}\` | ${r.type} |`); }
    L.push("");
    const short = perLine.filter((p) => p.have < p.need);
    if (short.length) {
      L.push(`**Pace:** the picture changes every ≈ ${pace.target} s. These lines have fewer clips than changes, so a clip gets reused, ` +
        "reframed tighter. Film the extra clips (any angle on the same subject) and add their names to `reel.json` for more variety:", "");
      L.push("| Line | ≈ length | clips listed | clips for the pace |", "|---|---|---|---|");
      for (const p of short) L.push(`| ${p.line.slice(0, 60)}${p.line.length > 60 ? "…" : ""} | ${p.est.toFixed(1)} s | ${p.have} | ${p.need} |`);
      L.push("");
    }
  }

  // Data
  const data = beats.filter((b) => b.raw.data);
  if (data.length) {
    L.push("## 4. Data", "", "Numbers come from your records only — no estimates, no gaps.", "");
    for (const b of data) L.push(`- [ ] \`${b.raw.data}\` (${Object.keys(b.comp.x.data.columns).join(", ")}) for ${b.type}`);
    L.push("");
  }

  // Number the sections in order (some are optional).
  let k = 0;
  for (let i = 0; i < L.length; i++) if (/^## \d+\. /.test(L[i])) L[i] = L[i].replace(/^## \d+\./, `## ${++k}.`);
  const out = path.join(dir, "RECORD.md");
  fs.writeFileSync(out, L.join("\n"));
  log(color.green(`✔ ${rel(out)}`) + `  (${faces.length} face lines · ${vo.length} VO lines · ${new Set(rows.map((r) => r.file)).size} b-roll shots)`);
});

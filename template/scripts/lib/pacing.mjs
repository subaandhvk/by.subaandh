// Pacing: no picture stays on screen longer than the reel's pace. Pure functions, no I/O, no randomness.
//
// A beat already changes at some instants ("native" changes): its start, each new segment (a slice, a place, an
// exercise), each sync word where a number or item lands. Wherever two changes are further apart than `max`, a
// "moment" is added at a word start, preferably the start of a phrase, aiming for `target` seconds and never
// closer than `min` to its neighbours. What a moment does depends on the beat:
//   shot     b-roll beats: a new shot (the next clip, or the same clip reframed tighter)
//   punch    face beats (face_hook, face_circle): a punch-in / punch-out on the face
//   reframe  graphics-only beats: a slow, small reframe of the whole graphic
//   face     face-led reels: the picture switches between the face and the content (states, see faceStates)

export const DEFAULT_PACE = 2.5;

/** reel.json "pace": a number of seconds (1.5–6), false to turn pacing off, or absent for the default. */
export function paceSettings(reel) {
  const p = reel.pace;
  if (p === false) return null;
  const target = typeof p === "number" ? p : DEFAULT_PACE;
  return { target, max: target + 0.5, min: Math.max(1.0, target * 0.5) };
}

/** Start times of 2–4 word phrases (the same breaks as the captions use). */
export function phraseStarts(words) {
  const out = [];
  let n = 0;
  words.forEach((w, i) => {
    const prev = words[i - 1];
    const brk = !prev || n >= 4 || (n >= 2 && (/[.,!?;:…]$/.test(prev.text) || w.start - prev.end > 0.45));
    if (brk) { out.push(w.start); n = 0; }
    n++;
  });
  return out;
}

/**
 * Times to add inside [start, end) so no gap between changes exceeds pace.max.
 * native: instants that already change the picture. words: [{start}] (absolute). Returns sorted added times.
 */
export function addMoments({ start, end, native, words, phrases }, pace) {
  if (!pace) return [];
  const bounds = [...new Set([start, ...native.filter((t) => t > start + 0.3 && t < end - 0.3)].map((t) => +t.toFixed(3)))].sort((a, b) => a - b);
  // Drop native changes too close to the previous one: they read as one change.
  const nat = bounds.filter((t, i) => i === 0 || t - bounds[i - 1] >= 0.5);
  nat.push(end);
  const cands = words.map((w) => w.start).filter((t) => t > start && t < end);
  const phraseSet = new Set((phrases || []).map((t) => +t.toFixed(3)));
  const added = [];
  for (let i = 0; i < nat.length - 1; i++) {
    let t = nat[i];
    const b = nat[i + 1];
    while (b - t > pace.max) {
      const lo = t + pace.min, hi = Math.min(t + pace.max, b - pace.min);
      let best = null, bestScore = Infinity;
      for (const c of cands) {
        if (c < lo || c > hi) continue;
        const score = Math.abs(c - (t + pace.target)) + (phraseSet.has(+c.toFixed(3)) ? 0 : 0.4);
        if (score < bestScore) { best = c; bestScore = score; }
      }
      if (best == null) best = Math.min(t + pace.target, b - pace.min);   // no word start fits: cut on time
      if (best <= t + 0.05) break;
      added.push(+best.toFixed(3));
      t = best;
    }
  }
  return added;
}

/** What an added moment does in a beat, from the component's media. */
export function momentKind(x, hasBroll, faceLed) {
  if (faceLed) return "face";
  if (x.media === "take" || x.media === "take_circle") return "punch";
  if (hasBroll) return "shot";
  return "reframe";
}

/**
 * B-roll shots for one line: its clips spread over the time between moments.
 * More shots than clips → a clip is reused, reframed tighter, continuing where it left off (never repeating footage).
 * More clips than shots → the clips share the line evenly, as before.
 * Returns {shots: [{clip, start, duration, media_start, scale}], files: [{clip, duration}]}.
 */
export function brollShots(s0, s1, nClips, cuts) {
  let bounds = [s0, ...cuts.filter((t) => t > s0 + 0.3 && t < s1 - 0.3), s1];
  let m = bounds.length - 1;
  if (nClips > m) {
    bounds = Array.from({ length: nClips + 1 }, (_, k) => s0 + (k * (s1 - s0)) / nClips);
    m = nClips;
  }
  const used = new Array(nClips).fill(0), offset = new Array(nClips).fill(0);
  const shots = [];
  for (let k = 0; k < m; k++) {
    const clip = Math.floor((k * nClips) / m);
    const dur = bounds[k + 1] - bounds[k];
    shots.push({ clip, start: +bounds[k].toFixed(3), duration: +dur.toFixed(3), media_start: +offset[clip].toFixed(3),
      scale: used[clip] % 2 ? 1.15 : 1.0, reused: used[clip] > 0 });
    used[clip]++;
    offset[clip] += dur;
  }
  return { shots, files: offset.map((d, clip) => ({ clip, duration: +d.toFixed(3) })).filter((f) => f.duration > 0) };
}

/**
 * Face-led beats: each picture state is either the face or the content (graphic / b-roll).
 * A state that starts on a sync word (a number or an item landing) is always content, and so is a sliver shorter
 * than 0.5 s right before one; the others go to the face
 * while the reel's face time is below `share`. `acc` carries {face, total} across beats. Returns [{start, end, face}].
 * `force` (the beat's "face" in reel.json): true = the face for the whole beat, false = the content for the whole beat.
 */
export function faceStates(start, end, cuts, syncs, share, acc, force = null) {
  const bounds = [...new Set([start, ...cuts, ...syncs].filter((t) => t >= start && t < end - 0.3).map((t) => +t.toFixed(3)))].sort((a, b) => a - b);
  const syncSet = new Set(syncs.map((t) => +t.toFixed(3)));
  const states = [];
  bounds.forEach((a, i) => {
    const b = i + 1 < bounds.length ? bounds[i + 1] : end;
    const d = b - a;
    // Content from a sync word on; also for a sliver (< 0.5 s) right before one, e.g. a line whose first word is the
    // sync word: the face would only flash.
    const mustShow = syncSet.has(a) || (d < 0.5 && syncSet.has(+b.toFixed(3)));
    const face = force != null ? force : !mustShow && acc.face / Math.max(acc.total, 1e-6) < share;
    if (face) acc.face += d;
    acc.total += d;
    states.push({ start: a, end: +b.toFixed(3), face });
  });
  return states;
}

// ---------------------------------------------------------------- keyword cards (face-led face states)
const NUMERIC = /[0-9€$£%]/;
const kwNorm = (s) => String(s).toLowerCase().replace(/[^\p{L}\p{N}%€$£]+/gu, "");
const kwClean = (s) => String(s).trim().replace(/^[^\p{L}\p{N}€$£]+/u, "").replace(/[^\p{L}\p{N}%]+$/u, "");

/**
 * The word to show big while the face is on screen in [start, end): a listed keyword or phrase first, then a figure
 * (€, %, digits, exactly as written in the script), then a proper name mid-sentence. At most one per face state.
 * words: the line's words with absolute times and their script text. Returns {t, end, text, kind} or null.
 */
export function pickKeyword(words, start, end, explicit = [], minShow = 0.8, maxShow = 1.6) {
  const inWin = (w) => w.start >= start && w.start <= end - minShow;
  const mk = (t, text, kind) => ({ t: +t.toFixed(3), end: +Math.min(t + maxShow, end - 0.1).toFixed(3), text, kind });
  for (const k of explicit) {
    const toks = String(k).split(/\s+/).map(kwNorm).filter(Boolean);
    if (!toks.length) continue;
    for (let i = 0; i < words.length; i++) {
      if (!inWin(words[i])) continue;
      if (toks.every((t, j) => words[i + j] && kwNorm(words[i + j].text) === t)) {
        const text = words.slice(i, i + toks.length).map((w) => kwClean(w.text)).join(" ");
        return mk(words[i].start, text, NUMERIC.test(text) ? "number" : "word");
      }
    }
  }
  const num = words.find((w) => inWin(w) && NUMERIC.test(w.text) && kwClean(w.text));
  if (num) return mk(num.start, kwClean(num.text), "number");
  for (let i = 0; i < words.length; i++) {
    const w = words[i], prev = words[i - 1];
    if (!inWin(w)) continue;
    const c = kwClean(w.text);
    const startsSentence = !prev || /[.!?…]$/.test(String(prev.text).trim());
    if (!startsSentence && /^\p{Lu}/u.test(c) && c.length >= 3 && c !== "I") return mk(w.start, c, "word");
  }
  return null;
}

/**
 * Face sizes over the reel: one list per beat of { t, scale, on } ("take" = a face_hook / face_circle take, "face" =
 * a face-led line's face clips), in the order reelkit.js applies them. `levels` is reel.json "punch" (cycled through
 * the whole reel, each change the next size); without it a take alternates 1.12 / 1 per punch and a face clip 1 / 1.12
 * per face state, per beat. Computed here, not in the browser, so overlays (head rings) can follow the same zoom.
 */
export function zoomPlan(beats, levels) {
  let k = 0;
  const next = () => levels[(k = k + 1) % levels.length];
  return beats.map((b) => {
    const out = [];
    const punches = (b.moments || []).filter((m) => m.kind === "punch");
    if (punches.length && b.take) {
      out.push({ t: Math.max(0, b.start - (b.overlap_in || 0)), scale: 1, on: "take", origin: b.take.circle ? "50% 45%" : "50% 38%" });
      punches.forEach((m, j) => out.push({ t: m.t, scale: levels ? next() : j % 2 === 0 ? 1.12 : 1, on: "take" }));
    }
    let n = 0;
    for (const st of b.face_states || []) {
      if (st.face || b.punch_under) out.push({ t: st.start, scale: levels ? next() : n++ % 2 ? 1.12 : 1, on: "face", origin: "50% 38%" });
    }
    return out;
  });
}

/**
 * A ring around the head, in frame pixels (1080×1920), from the face box (fractions of the frame, face_box.py):
 * a flat halo at the top of the forehead, wider than the head so items pass beside the temples. Its front arc
 * crosses the forehead (never the eyes, the mouth or the captions, even punched in); on its back arc items are
 * hidden while they are within `head` px of the centre line (behind the head).
 */
export function orbitRing(face, { half = 48, zoom = 1, W = 1080, H = 1920 } = {}) {
  const f = face || { cx: 0.5, cy: 0.47, w: 0.5, h: 0.28 };
  const cx = f.cx * W, fw = f.w * W, fh = f.h * H;
  const top = f.cy * H - fh / 2;                       // top of the face box: about the eyebrows / lower forehead
  // Every chip whole on screen, at the beat's biggest punch-in: the ring layer scales about the frame's centre line,
  // so a chip of half-width `half` at cx ± rx must stay 24 px inside the edges after scaling by `zoom`.
  const edge = Math.min(cx, W - cx) - W / 2 + (W / 2 - 24) / zoom - half;
  const rx = Math.min(edge, Math.max(0.8 * fw, 0.55 * fw));
  return { cx: Math.round(cx), cy: Math.round(top - 0.1 * fh), rx: Math.round(rx), ry: Math.round(0.11 * fh), head: Math.round(0.45 * fw) };
}

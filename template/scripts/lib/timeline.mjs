// Build timeline.json from the real (processed) audio lengths. Pure function: no I/O.
import { TAIL_S, round, warn } from "./util.mjs";
import { transitionBetween } from "./reel.mjs";
import { paceSettings, addMoments, phraseStarts, momentKind, brollShots, faceStates, pickKeyword, zoomPlan } from "./pacing.mjs";

export const SYNC_FALLBACK_S = 0.2;
// "sfx": the calm set's default gains (files peak about −12 dBFS; the voice sits well above) and the swell's rise.
export const SFX_GAIN = { hit: 0.55, swell: 0.45, unlock: 0.5, tick: 0.8 };
export const SWELL_PEAK_S = 1.2;
/** line_chart: seconds between the falling-month dots as they light up (the same in its animate.js). */
export const DOWN_STAGGER_S = 0.4;
export const CIRCLE_OVERLAP_S = 0.45;
const PUNCT_END = /[.,!?;:…]$/;

const ONES = { zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19 };
const TENS = { twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
/** "twenty-five" → "25", "sixty" → "60"; anything else unchanged. Lets "25%" (whisper) match "twenty-five" (script). */
function numberize(t) {
  if (t in ONES) return String(ONES[t]);
  if (t in TENS) return String(TENS[t]);
  for (const [w, v] of Object.entries(TENS)) if (t.startsWith(w) && t.slice(w.length) in ONES) return String(v + ONES[t.slice(w.length)]);
  return t;
}
const norm = (s) => numberize(String(s).toLowerCase().replace(/(\p{L})\.(?=\p{L})/gu, "$1").replace(/[’']/g, "'").replace(/,/g, "").replace(/[^\p{L}\p{N}%€$£'.]+/gu, "").replace(/^[.']+|[.']+$/g, "")).replace(/%$/, "");

/** A caption word that holds several script words ("I lent," where whisper heard "island,"; transcribe.py
 * display_tokens): one entry per script word, with the same times, so a sync word, a mark or a built text word can
 * name any of them. Other words are left as they are. */
export function spread(words) {
  return words.flatMap((w) => {
    const parts = String(w.text ?? "").split(/\s+/).filter(Boolean);
    return parts.length > 1 ? parts.map((t) => ({ ...w, text: t, said: t })) : [w];
  });
}

/** Time of `syncWord` (may be several words) in `words` (absolute times), searching from `after`. */
export function findSync(words, syncWord, after = -Infinity) {
  words = spread(words);
  const target = String(syncWord).split(/\s+/).map(norm).filter(Boolean);
  if (!target.length) return null;
  for (let i = 0; i < words.length; i++) {
    if (words[i].start < after) continue;
    let ok = true;
    for (let k = 0; k < target.length; k++) {
      const w = words[i + k];
      if (!w) { ok = false; break; }
      const a = norm(w.text), b = norm(w.said ?? w.text);
      const t = target[k];
      // "twenty" (script, first word of "twenty five") must match "25" (whisper): same tens digit.
      const tens = (x) => /^[2-9]0$/.test(t) && /^\d\d$/.test(x) && x[0] === t[0];
      if (!(a === t || b === t || a.startsWith(t) || b.startsWith(t) || tens(a) || tens(b) || (t.length > 3 && (t.startsWith(a) || t.startsWith(b)) && a.length > 2))) { ok = false; break; }
    }
    if (ok) return words[i].start;
  }
  return null;
}

/** The said word(s) matching `syncWord` from `after` on: { start, end } (end of the last matched word), or null. */
export function findWord(words, syncWord, after = -Infinity) {
  words = spread(words);
  const start = findSync(words, syncWord, after);
  if (start == null) return null;
  const i = words.findIndex((w) => w.start === start && w.start >= after);
  const n = String(syncWord).split(/\s+/).filter(Boolean).length;
  const last = words[Math.min(words.length - 1, i + n - 1)];
  return { start, end: last.end, next: words[i + n] ? words[i + n].start : null };
}

/** "3%" → 3 (a share as said), anything else → null. */
export const pieValue = (v) => { const m = /^(\d+(?:\.\d+)?)%$/.exec(String(v || "").trim()); return m ? parseFloat(m[1]) : null; };

/**
 * A pie moment after a sentence (or a word): the face dims and the glass pie shows its new slice for moment_s seconds,
 * starting 0.1 s after `word` ends. The line is lengthened so the next one starts `overlap` s before the moment ends
 * (0 when the next line is in another beat), with at least gap_s of room. Returns { moment, extra }.
 */
export function pieMoment(word, lineEnd, { moment_s = 1.5, gap_s = 0.8 } = {}, overlap = 0.35) {
  const start = round(word.end + 0.1);
  const extra = Math.max(gap_s, start + moment_s - overlap - lineEnd);
  return { moment: { start, duration: moment_s }, extra: round(extra) };
}

/**
 * When each word of an on-screen text appears, for text that builds with the voice ("build": true).
 * A text word shows when the same word is said (searched in order); a word that is not said shows with the next
 * one that is, or 0.15 s after the previous one at the end of the text. Never before `start`. Returns seconds.
 */
export function buildTimes(text, words, start) {
  words = spread(words);
  const toks = String(text || "").split(/\s+/).filter(Boolean);
  const same = (a, b) => a && b && (a === b || (Math.min(a.length, b.length) > 3 && (a.startsWith(b) || b.startsWith(a))));
  let j = 0;
  const t = toks.map((tok) => {
    const n = norm(tok);
    for (let k = j; k < words.length; k++) {
      if (same(n, norm(words[k].text)) || same(n, norm(words[k].said ?? words[k].text))) { j = k + 1; return Math.max(start, words[k].start); }
    }
    return null;
  });
  for (let i = t.length - 1; i >= 0; i--) if (t[i] == null && t[i + 1] != null) t[i] = t[i + 1];
  for (let i = 0; i < t.length; i++) if (t[i] == null) t[i] = i === 0 ? start : t[i - 1] + 0.15;
  // The first word is on screen from the beat's first frame (as the hook's), when it is said within 1.2 s anyway:
  // otherwise the screen stays empty through the pause before the line.
  if (t.length && t[0] - start <= 1.2) t[0] = start;
  return t.map((x) => round(x));
}

/** 2–4 words per chunk, breaking on punctuation and pauses. */
export function chunkWords(words, segEnd) {
  const chunks = [];
  let cur = [];
  words.forEach((w, i) => {
    cur.push(w);
    const next = words[i + 1];
    const pause = next ? next.start - w.end : 0;
    const brk = cur.length >= 4 || (cur.length >= 2 && (PUNCT_END.test(w.text) || pause > 0.45));
    if (brk || !next) { chunks.push(cur); cur = []; }
  });
  // Never leave a lonely 1-word chunk if the previous chunk has room.
  for (let i = chunks.length - 1; i > 0; i--) {
    if (chunks[i].length === 1 && chunks[i - 1].length < 4) { chunks[i - 1].push(...chunks[i]); chunks.splice(i, 1); }
  }
  return chunks.map((ws, i) => {
    const next = chunks[i + 1];
    const end = next ? next[0].start : Math.min(segEnd, ws[ws.length - 1].end + 0.6);
    return { start: round(ws[0].start), end: round(end), words: ws.map((w) => ({ text: w.text, start: round(w.start), end: round(w.end) })) };
  });
}

/**
 * @param beats     from loadReel
 * @param lines     transcript.json "lines" (key → {words, duration…})
 * @param audioDur  key → processed WAV duration
 */
export function buildTimeline({ reel, beats, lines, audioDur }) {
  let t = 0;
  const out = [];
  const audio = [];
  const pace = paceSettings(reel);
  const faceShare = typeof reel.face_share === "number" ? reel.face_share : 0.3;
  const faceAcc = { face: 0, total: 0 };   // face time across the reel, for face-led reels
  beats.forEach((b, i) => {
    const x = b.comp.x;
    const transition_in = i === 0 ? "cut" : transitionBetween(beats[i - 1], b);
    const start = t;
    const segs = [];
    const silent = x.audio === "none" || !!b.silent;
    if (silent) {
      const d = b.raw.duration_s ?? x.fixed_duration_s ?? 2;
      segs.push({ key: b.segments[0]?.key, start, duration: d, words: [], sync_time: round(start + SYNC_FALLBACK_S), synced: false, broll: b.segments[0]?.broll || [], clips: b.segments[0]?.clips || [], blur: b.segments[0]?.blur });
      t += d;
    } else {
      for (const s of b.segments) {
        const line = lines[s.key];
        const dur = audioDur[s.key];
        if (!line || dur == null) throw new Error(`no processed audio for ${s.key}`);
        const segStart = t;
        const words = line.words.map((w) => ({ ...w, start: round(segStart + w.start), end: round(segStart + w.end) }));
        let sync = s.sync_word ? findSync(words, s.sync_word) : null;
        if (s.sync_word && sync == null) warn(`beats[${i}] ${b.type}: sync_word "${s.sync_word}" not heard in "${line.text}" — using line start + ${SYNC_FALLBACK_S}s`);
        const synced = sync != null;
        if (sync == null) sync = segStart + SYNC_FALLBACK_S;
        let duration = round(dur + TAIL_S);
        // The running pie: a list item with a share (list "pie") or a face_hook mark with "pie" adds a slice. Before
        // "stay_from" the slice comes in a pie moment after the sentence (and the line gets room for it); from
        // "stay_from" on the pie stays and each slice sweeps in on its figure, with line_gap_s more room per line.
        let pie = null;
        const lastSeg = s === b.segments[b.segments.length - 1];
        const si = b.segments.indexOf(s);
        const cfg = typeof b.props.pie === "object" && b.props.pie ? b.props.pie : {};
        const item = b.type === "list" && b.props.pie ? (b.props.items || [])[si] : null;
        const mark = Array.isArray(b.props.marks) ? b.props.marks.find((m) => m.pie) : null;
        if (item && pieValue(item.value) != null) {
          if (si >= (cfg.stay_from ?? Infinity)) {
            const fig = findWord(words, item.sync_word || item.value);
            pie = { value: item.value, label: item.label, slice_at: round(fig ? fig.start : sync), stay: true };
            duration = round(duration + (cfg.line_gap_s ?? 0.4));
          } else if (words.length) {
            // The next line starts just before the moment ends, or right after it when the pie stays from that line.
            const overlap = lastSeg || si === (cfg.stay_from ?? -1) - 1 ? 0 : 0.35;
            const m = pieMoment(words[words.length - 1], segStart + duration, reel.pie || {}, overlap);
            pie = { value: item.value, label: item.label, moment: m.moment, slice_at: round(m.moment.start + 0.35) };
            duration = round(duration + m.extra);
          }
        } else if (mark) {
          const w = findWord(words, mark.pie.after || mark.word);
          if (!w) warn(`beats[${i}] ${b.type}: pie word "${mark.pie.after || mark.word}" not heard — no pie moment`);
          else {
            const m = pieMoment(w, segStart + duration, reel.pie || {}, lastSeg ? 0 : 0.35);
            pie = { value: mark.pie.value, label: mark.pie.label, moment: m.moment, slice_at: round(m.moment.start + 0.35) };
            duration = round(duration + m.extra);
          }
        }
        // "hold_s" on a beat: room after its (last) line, on the take's own footage, so the graphics can land.
        if (lastSeg && b.raw.hold_s) duration = round(duration + b.raw.hold_s);
        segs.push({ key: s.key, start: round(segStart), duration, audio_duration: round(dur), words, sync_time: round(sync), synced, broll: s.broll, clips: s.clips || [], blur: s.blur, vo_line: s.vo_line, file: line.file, face: !!s.face, pie });
        audio.push({ key: s.key, src: `media/a_${s.key}.wav`, start: round(segStart), duration: round(dur) });
        t += duration;
      }
    }
    const duration = round(t - start);
    const overlap_in = transition_in === "circle" && i > 0 ? CIRCLE_OVERLAP_S : 0;

    // Per-item sync (checklist): each item's sync word, searched in order.
    let item_times;
    if (x.item_sync) {
      const words = segs.flatMap((s) => s.words);
      let after = start;
      item_times = (b.props[x.item_sync] || []).map((it, k) => {
        let tt = it.sync_word ? findSync(words, it.sync_word, after) : null;
        if (it.sync_word && tt == null) warn(`beats[${i}] ${b.type}: item ${k} sync_word "${it.sync_word}" not heard — staggering instead`);
        if (tt == null) tt = k === 0 ? segs[0].sync_time : after + 0.6;
        after = tt;
        return round(tt);
      });
    }
    // Other spoken words a component listens for (x-reel "word_props" on props, "item_words" on each item; checklist:
    // fix_word, footer_word, note_word), searched from the beat's start or from the item's own time. Not heard → null.
    let word_times, item_word_times;
    if (x.word_props || x.item_words) {
      const words = segs.flatMap((s) => s.words);
      const look = (w, after, what) => {
        if (!w || silent) return null;
        const tt = findSync(words, w, after);
        if (tt == null) warn(`beats[${i}] ${b.type}: ${what} "${w}" not heard — shown with the beat`);
        return tt == null ? null : round(tt);
      };
      word_times = Object.fromEntries((x.word_props || []).map((k) => [k, look(b.props[k], start, k)]));
      item_word_times = (b.props[x.item_sync] || []).map((it, k) => Object.fromEntries((x.item_words || [])
        .map((key) => [key, look(it[key], item_times ? item_times[k] : start, `item ${k} ${key}`)])));
    }

    // Pacing: moments wherever the picture would otherwise stay longer than the reel's pace (pacing.mjs).
    const syncs = [...segs.filter((s) => s.synced).map((s) => s.sync_time), ...(item_times || [])];
    const faceLed = segs.some((s) => s.face);
    const hasBroll = segs.some((s) => s.broll.length);
    // Fixed-length components (end_card) keep still; silent beats still change on time (no words to land on).
    const added = x.audio === "none" ? [] : addMoments({
      start, end: t, native: [...segs.map((s) => s.start), ...syncs],
      words: segs.flatMap((s) => s.words), phrases: segs.flatMap((s) => phraseStarts(s.words)),
    }, pace);
    const kind = momentKind(x, hasBroll, faceLed);
    const moments = added.map((tt) => ({ t: tt, kind }));
    // "face" on a beat: true = face for the whole line, false = graphic for the whole line, "under" = face for the
    // whole line with the component drawn over it (all graphic states, the face layer under the beat).
    const faceOpt = faceLed ? b.raw.face : undefined;
    const under = faceOpt === "under";
    const face_states = faceLed ? faceStates(start, t, [...added, ...segs.map((s) => s.start)], syncs, faceShare, faceAcc,
      faceOpt === true ? true : faceOpt === false || under ? false : null) : null;
    if (under) faceAcc.face += t - start;   // the face is on screen for the whole beat
    // Keyword cards: one word or figure, big, while the face is on screen (face-led only; "keyword_cards": false = off).
    const explicit = [...(b.raw.keywords || []), ...(reel.keywords || [])];
    // Boxed captions already show every word on the chest, where the cards would sit: no cards with them.
    const keywords = face_states && reel.keyword_cards !== false && reel.captions !== "box"
      ? face_states.filter((st) => st.face).map((st) => pickKeyword(segs.flatMap((s) => s.words), st.start, st.end, explicit)).filter(Boolean)
      : [];

    // B-roll: each line's clips over its shots (cuts at the moments); a clip used twice is reframed tighter.
    const broll = [], shots = [];
    segs.forEach((s, si) => {
      const n = s.broll.length;
      if (!n) return;
      const s0 = si === 0 ? s.start - overlap_in : s.start;
      const s1 = s.start + s.duration;
      const r = brollShots(s0, s1, n, pace ? added.filter((tt) => tt > s0 && tt < s1) : []);
      for (const f of r.files) broll.push({ file: s.broll[f.clip], ...(s.clips?.[f.clip] || {}), seg: si, clip: f.clip, blur: !!s.blur, duration: f.duration, out: `media/broll_${i}_${si}_${f.clip}.mp4` });
      for (const sh of r.shots) shots.push({ ...sh, seg: si, file: s.broll[sh.clip], out: `media/broll_${i}_${si}_${sh.clip}.mp4` });
    });

    // "orbit": items circling the head from one spoken word until another (or the end of the beat). The ring's
    // geometry needs the face position, which build.mjs adds (face_box.py), with the image sizes.
    let orbit;
    if (b.raw.orbit && !silent) {
      const o = b.raw.orbit, words = segs.flatMap((s) => s.words);
      let from = o.from ? findSync(words, o.from) : null;
      if (o.from && from == null) warn(`beats[${i}] ${b.type}: orbit "from" word "${o.from}" not heard — starting with the line`);
      from = from ?? start + 0.2;
      let until = o.until ? findSync(words, o.until, from + 0.01) : null;
      if (o.until && until == null) warn(`beats[${i}] ${b.type}: orbit "until" word "${o.until}" not heard after "${o.from}" — running to the end of the beat`);
      until = Math.min(until ?? t - 0.25, t - 0.25);
      orbit = { items: o.items, from: round(from), until: round(Math.max(until, from + 0.8)), seconds_per_turn: o.seconds_per_turn || 7 };
    }

    // face_hook "marks": graphics on spoken words, searched in order; a mark with "pie" adds a pie page after its word.
    let marks;
    if (Array.isArray(b.props.marks) && !silent) {
      const words = segs.flatMap((s) => s.words);
      let after = start;
      marks = b.props.marks.map((m, k) => {
        const w = findWord(words, m.word, after);
        if (!w) warn(`beats[${i}] ${b.type}: mark ${k} word "${m.word}" not heard — placed after the previous one`);
        const at = w ? w.start : after + 0.4;
        after = at;
        const until = m.until ? findWord(words, m.until, at + 0.01) : null;
        if (m.until && !until) warn(`beats[${i}] ${b.type}: mark ${k} "until" word "${m.until}" not heard — kept to the end`);
        const lab = m.label_word ? findWord(words, m.label_word, at) : null;
        if (m.label_word && !lab) warn(`beats[${i}] ${b.type}: mark ${k} "label_word" "${m.label_word}" not heard — label shown with the tile`);
        const page = m.pie && segs[0].pie ? segs[0].pie.moment : null;
        return { ...m, t: round(at), until_t: until ? round(until.start) : null, label_t: lab ? round(lab.start) : null, page };
      });
    }
    // "zoom" on a beat: the face eases to a size on a word (reelkit.js zoomMoves, on the face layer; back to 1.0 at
    // the beat's start). Sounds on words ("sfx"): their times here, the files in the reel-wide list below.
    const allWords = segs.flatMap((s) => s.words);
    const zoom_moves = Array.isArray(b.raw.zoom) && !silent ? b.raw.zoom.map((z, k) => {
      const tt = findSync(allWords, z.word, start);
      if (tt == null) { warn(`beats[${i}] ${b.type}: zoom ${k} word "${z.word}" not heard — no zoom`); return null; }
      return { t: round(tt), to: z.to, dur: z.over_s ?? 0.35 };
    }).filter(Boolean) : [];
    const sounds = reel.sfx && Array.isArray(b.raw.sfx) && !silent ? b.raw.sfx.map((sd, k) => {
      const tt = findSync(allWords, sd.word, start);
      if (tt == null) { warn(`beats[${i}] ${b.type}: sfx ${k} word "${sd.word}" not heard — no sound`); return null; }
      const lead = sd.lead ?? (sd.sound === "swell" ? SWELL_PEAK_S : 0);
      return { src: `media/${sd.sound}.wav`, start: round(Math.max(0, tt - lead)), gain: sd.gain ?? SFX_GAIN[sd.sound] };
    }).filter(Boolean) : [];
    out.push({
      index: i, type: b.type, props: b.props, data: b.data, blur: b.blur, orbit, marks, zoom_moves, sounds,
      voice_only: !!reel.voice_only && b.raw.voice_only !== false,
      start: round(start), duration, end: round(t), sync_time: segs[0].sync_time, transition_in, overlap_in,
      item_times, word_times, item_word_times, has_broll: shots.length > 0, moments, face_states, keywords,
      // Text that builds with the voice: one time per word of props.text.
      build_times: b.props.build && (b.props.text || b.props.first_frame_text) && !silent
        ? buildTimes(b.props.text || b.props.first_frame_text, segs.flatMap((s) => s.words), start) : undefined,
      // "face": "under": the face is the picture for the whole beat, so its framing changes at every state.
      punch_under: under,
      // "face_under": in graphic states the face keeps playing, darkened, under the graphic instead of being hidden.
      face_under: !!(face_states && (reel.face_under || under) && !shots.length),
      take: x.audio === "take" ? { key: b.segments[0].key, out: `media/take_${i}.mp4`, circle: x.media === "take_circle", start: round(start - overlap_in), duration: round(duration + overlap_in), preroll: overlap_in } : null,
      faces: segs.filter((s) => s.face).map((s) => ({ key: s.key, out: `media/face_${s.key}.mp4`, start: s.start, duration: s.duration })),
      broll, shots,
      silent: !!b.silent,
      segments: segs.map(({ words, ...s }) => ({ ...s, words })),
      // A component may place its captions elsewhere (split: on the seam between graphic and face).
      caption_y: x.caption_y,
      captions: x.captions && reel.captions !== false ? segs.flatMap((s) => (s.words.length ? chunkWords(s.words, s.start + s.duration) : [])) : [],
    });
  });

  // Face sizes (punch-ins) for the whole reel, so the runtime and the head rings use the same ones.
  zoomPlan(out, reel.punch || null).forEach((z, k) => { out[k].zooms = z; });
  // "punch": false (every size 1.0): no zoom anywhere, so graphics-only beats don't ease closer at their moments either.
  if (reel.punch && reel.punch.every((z) => z === 1)) for (const b of out) b.moments = (b.moments || []).filter((m) => m.kind !== "reframe");
  // Two size changes under half a second apart read as a flicker: the later size takes the earlier time.
  for (const b of out) {
    const zs = [];
    for (const z of b.zooms || []) {
      const last = zs[zs.length - 1];
      if (last && last.on === z.on && z.t - last.t < 0.5) zs[zs.length - 1] = { ...z, t: last.t };
      else zs.push(z);
    }
    b.zooms = zs;
  }

  // The running pie: every slice of the reel in time order, and when the pie is on screen ("shows": the face dims
  // under it). Slices are drawn as their share of the sum, so the ring closes on the last one even when the figures
  // (rounded as said) add up to 99 or 101; labels stay as said.
  const slices = [], shows = [];
  for (const b of out) {
    const cfg = typeof b.props.pie === "object" && b.props.pie ? b.props.pie : {};
    let stay = null;
    b.segments.forEach((s, si) => {
      if (!s.pie) return;
      slices.push({ at: s.pie.slice_at, value: s.pie.value, label: s.pie.label, beat: b.index, item: b.type === "list" ? si : null });
      if (s.pie.moment) shows.push({ start: s.pie.moment.start, end: round(s.pie.moment.start + s.pie.moment.duration), kind: "moment" });
      if (s.pie.stay) {
        if (!stay) {
          // The pie stays from the moment before (it simply doesn't leave), or comes in just before the first figure.
          const prev = shows[shows.length - 1];
          const from = prev && prev.kind === "moment" && prev.end >= s.start - 0.05 ? shows.pop().start : round(s.pie.slice_at - 0.4);
          stay = { start: from, end: null, kind: "stay", beat: b.index };
          shows.push(stay);
        }
        stay.last = s.pie.slice_at;
      }
    });
    if (stay) {
      const words = b.segments.flatMap((s) => s.words);
      const u = cfg.until ? findWord(words, cfg.until, stay.last + 0.01) : null;
      if (cfg.until && !u) warn(`list pie "until" word "${cfg.until}" not heard after the last figure — the pie stays to the end of the beat`);
      stay.end = round(u ? u.start : b.end - 0.3);
      delete stay.last;
      // No punch-ins while the pie stays (calm): the face keeps the framing it has when the pie comes in.
      b.zooms = (b.zooms || []).filter((z) => z.t < stay.start || z.t >= stay.end);
    }
  }
  slices.sort((a, b) => a.at - b.at);
  shows.sort((a, b) => a.start - b.start);
  const pieTotal = slices.reduce((a, p) => a + pieValue(p.value), 0);
  if (slices.length && Math.abs(pieTotal - 100) > 2) warn(`pie: the slices add up to ${pieTotal}% — the ring is drawn as shares of that sum`);
  for (const b of out) b.pie_shows = shows.filter((sh) => sh.start < b.end && sh.end > b.start - (b.overlap_in || 0)).map(({ start, end, kind }) => ({ start, end, kind }));

  // "voice_only": no face on screen, so no face states, keyword cards or punch-ins (the graphics carry the picture).
  // A beat with "voice_only": false keeps its face (e.g. the hook); in a voice-only reel it fades out as the pie rises.
  for (const b of out) if (b.voice_only) { b.face_states = null; b.keywords = []; b.zooms = []; b.punch_under = false; b.face_under = false; }

  // "ticks": a soft tick on every card line as it lands and on every ✗ → ✓ (the times checklist's animate.js uses).
  const sfx = [];
  if (reel.ticks) for (const b of out) {
    if (b.type !== "checklist" || !b.props.card || b.silent) continue;
    if (!b.props.shown) (b.item_times || []).forEach((tt) => sfx.push({ src: "media/tick.wav", start: tt, gain: 0.8 }));
    const fix = b.word_times && b.word_times.fix_word;
    if (fix != null) b.props.items.filter((it) => !it.ok).forEach((_, j) => sfx.push({ src: "media/tick.wav", start: round(fix + 0.18 + j * 0.28), gain: 0.8 }));
  }
  // A line chart's falling months light up one after another from "down_word", a tick on each.
  if (reel.ticks) for (const b of out) {
    const dw = b.type === "line_chart" && b.word_times ? b.word_times.down_word : null;
    if (dw != null) (b.props.down_count ? Array.from({ length: b.props.down_count }) : []).forEach((_, j) => sfx.push({ src: "media/tick.wav", start: round(dw + j * DOWN_STAGGER_S), gain: 0.8 }));
  }
  // "sfx": a soft hit on frame 0 (under the first headline), then every beat's own sounds.
  if (reel.sfx) {
    sfx.push({ src: "media/hit.wav", start: 0, gain: SFX_GAIN.hit });
    for (const b of out) sfx.push(...(b.sounds || []));
  }
  sfx.sort((a, b) => a.start - b.start);
  // "loop_end": the last 0.55 s of the end card fade into the hook's first frame (a still of the take + the hook text),
  // or, for a chart opener, into a copy of the chart as it stands on frame 0 (no still).
  if (reel.loop_end) {
    const first = out[0], last = out[out.length - 1];
    if (last.type === "end_card" && first.type === "face_hook" && first.take && !first.voice_only) last.loop = { at: round(last.end - 0.55), frame: "media/loop_frame.jpg" };
    else if (last.type === "end_card" && first.type === "line_chart" && first.props.layout === "card" && first.faces.length && !first.voice_only) last.loop = { at: round(last.end - 0.55), frame: "media/loop_frame.jpg", from: first.faces[0].out };
    else if (last.type === "end_card" && first.type === "line_chart" && first.props.drawn) last.loop = { at: round(last.end - 0.55), frame: null };
    else warn(`"loop_end" needs a face_hook (or a drawn or card line_chart) first and an end_card last — no loop`);
  }

  const duration = round(t);
  const target = reel.target_duration_s;
  return {
    id: reel.id, title: reel.title, series_label: reel.series_label ?? null, fps: 30, width: 1080, height: 1920, duration,
    target_duration_s: target ?? null,
    over_target: target != null && duration > target + 3,
    pace: pace ? pace.target : null,
    caption_style: reel.captions === "box" ? "box" : "plain",
    voice_only: !!reel.voice_only,
    face_shade: reel.face_shade !== false,
    punch: reel.punch || null,
    face_led: !!reel.face_led, face_share: reel.face_led && !reel.voice_only ? round(faceAcc.face / Math.max(faceAcc.total, 1e-6), 2) : null,
    beats: out,
    sfx,
    pie: slices.length ? { total: pieTotal, slices, shows: shows.map(({ start, end, kind }) => ({ start, end, kind })) } : null,
    audio,
  };
}

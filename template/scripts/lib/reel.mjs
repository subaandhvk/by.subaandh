// Load + validate a reel.json against the component registry. Fails loudly; never guesses.
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { ROOT, TEMPLATE, fail, warn, readJSON, rel, listMedia, VIDEO_EXT } from "./util.mjs";
import { loadCSV } from "./csv.mjs";
import { applyNumbers } from "./numbers.mjs";
import { SKIN_VALUES } from "./media.mjs";

export const MONEY_SMALL_PRINT = "My own record, not advice.";
/** The calm sound set in template/sfx/ ("sfx": true): <name>.wav, peaks about −12 dBFS. */
export const SFX_SOUNDS = ["hit", "swell", "unlock", "tick"];
const MONEY_TYPES = new Set(["line_chart", "cost"]);
const MAX_HARD_CUTS = 8;   // a beat every ~4 s in a 35 s reel; in viral-short the punch-ins and overlays carry the faster pace, not more beats

let _categories;
/** template/categories.json: category → { label, money: "always" | "currency", face_setup[] } */
export function loadCategories() {
  return (_categories ??= readJSON(path.join(TEMPLATE, "categories.json")));
}

/** Icon names bundled in template/runtime/icons.js (the one list; used by marks, split chips and "orbit"). */
let _icons;
export function iconNames() {
  return (_icons ??= [...fs.readFileSync(path.join(TEMPLATE, "runtime", "icons.js"), "utf8").matchAll(/^\s{4}(\w+): svg\(/gm)].map((m) => m[1]));
}

/** type → { type, dir, schema, x, html, js } */
export async function loadRegistry() {
  const regFile = path.join(TEMPLATE, "components", "index.js");
  const { components } = await import(pathToFileURL(regFile).href);
  const out = {};
  for (const [type, folder] of Object.entries(components)) {
    const dir = path.join(TEMPLATE, "components", folder);
    for (const f of ["index.html", "animate.js", "schema.json"]) {
      if (!fs.existsSync(path.join(dir, f))) fail(`Component "${type}" is registered but ${rel(path.join(dir, f))} is missing.`);
    }
    const schema = readJSON(path.join(dir, "schema.json"));
    out[type] = { type, dir, folder, schema, x: schema["x-reel"] || {} };
  }
  return out;
}

// ---------- tiny JSON-schema validator (the subset our schema.json files use) ----------
function typeOf(v) {
  if (Array.isArray(v)) return "array";
  if (v === null) return "null";
  if (typeof v === "number") return Number.isInteger(v) ? "integer" : "number";
  return typeof v;
}
function typeOk(v, t) {
  const ts = Array.isArray(t) ? t : [t];
  const actual = typeOf(v);
  return ts.some((x) => x === actual || (x === "number" && actual === "integer"));
}
export function validateSchema(value, schema, where, errors) {
  if (!schema) return;
  if (schema.type && !typeOk(value, schema.type)) {
    errors.push(`${where}: expected ${[].concat(schema.type).join("|")}, got ${typeOf(value)} (${JSON.stringify(value)})`);
    return;
  }
  if (schema.enum && !schema.enum.includes(value)) errors.push(`${where}: must be one of ${schema.enum.join(", ")}`);
  if (typeof value === "string" && schema.minLength && value.trim().length < schema.minLength) errors.push(`${where}: must not be empty`);
  if (typeof value === "number") {
    if (!Number.isFinite(value)) errors.push(`${where}: not a finite number`);
    if (schema.minimum != null && value < schema.minimum) errors.push(`${where}: ${value} < minimum ${schema.minimum}`);
    if (schema.maximum != null && value > schema.maximum) errors.push(`${where}: ${value} > maximum ${schema.maximum}`);
  }
  if (Array.isArray(value)) {
    if (schema.minItems != null && value.length < schema.minItems) errors.push(`${where}: needs at least ${schema.minItems} items (has ${value.length})`);
    if (schema.maxItems != null && value.length > schema.maxItems) errors.push(`${where}: at most ${schema.maxItems} items (has ${value.length})`);
    if (schema.items) value.forEach((v, i) => validateSchema(v, schema.items, `${where}[${i}]`, errors));
  }
  if (typeOf(value) === "object" && schema.properties) {
    for (const k of schema.required || []) if (value[k] == null || value[k] === "") errors.push(`${where}.${k}: required`);
    for (const [k, v] of Object.entries(value)) {
      if (schema.properties[k]) validateSchema(v, schema.properties[k], `${where}.${k}`, errors);
      else warn(`${where}.${k}: not in schema (typo?) — ignored`);
    }
  }
}

function getPath(obj, dotted) {
  // "slices.pct" → [obj.slices[i].pct ...]
  const [head, ...rest] = dotted.split(".");
  const v = obj?.[head];
  if (!rest.length) return v;
  if (Array.isArray(v)) return v.map((x) => getPath(x, rest.join(".")));
  return getPath(v, rest.join("."));
}

function applyRules(beat, rules, where, errors) {
  for (const r of rules || []) {
    if (r.sum) {
      const vals = getPath(beat.props, r.sum) || [];
      const total = vals.reduce((a, b) => a + Number(b), 0);
      if (Math.abs(total - r.equals) > 0.01) errors.push(`${where}: ${r.sum} values sum to ${+total.toFixed(4)}, must be exactly ${r.equals} (${vals.join(" + ")})`);
    }
    if (r.max_true) {
      const n = (getPath(beat.props, r.max_true) || []).filter(Boolean).length;
      if (n > r.max) errors.push(`${where}: at most ${r.max} item(s) may set ${r.max_true} (found ${n}) — one gold focus per screen`);
    }
  }
}

const asList = (b) => (b == null ? [] : Array.isArray(b) ? b : [b]);
/** "broll/tracker.mp4" and "tracker.mp4" both mean reels/<id>/broll/tracker.mp4. An entry may also be
 *  { "file": "ski.mp4", "in": 13, "out": 16, "x": 0.5, "y": 0.5, "zoom": 1 } (see clipOptions). */
const brollName = (b) => String(b && typeof b === "object" ? b.file : b).replace(/^\.?\/?broll\//, "");
/**
 * Options of one b-roll entry: in/out (seconds in the source; the shot starts at "in"), and the 9:16 crop window:
 * x / y = its position (0 = left/top, 0.5 = centre, 1 = right/bottom), zoom ≥ 1 = a tighter window.
 */
export function clipOptions(b, where, errors) {
  if (!b || typeof b !== "object") return {};
  const o = {};
  const num = (k, lo, hi) => {
    if (b[k] == null) return;
    if (typeof b[k] !== "number" || !(b[k] >= lo && b[k] <= hi)) errors.push(`${where}: broll "${k}" must be a number from ${lo} to ${hi}`);
    else o[k] = b[k];
  };
  if (!b.file) errors.push(`${where}: broll entry needs "file"`);
  num("in", 0, 36000); num("out", 0, 36000); num("x", 0, 1); num("y", 0, 1); num("zoom", 1, 3);
  if (o.in != null && o.out != null && o.out <= o.in) errors.push(`${where}: broll "out" must be after "in"`);
  if (b.grade != null) { if (typeof b.grade !== "boolean") errors.push(`${where}: broll "grade" must be true or false`); else o.grade = b.grade; }
  if (o.out != null) { o.until = o.out; delete o.out; }   // "out" is taken by the processed file's path downstream
  for (const k of Object.keys(b)) if (!["file", "in", "out", "x", "y", "zoom", "grade"].includes(k)) warn(`${where}: broll "${k}" is not a clip option (typo?) — ignored`);
  return o;
}
const TRANSITIONS = new Set(["cut", "punch"]);
/** "takes/hook.mov", "hook.mov" and "hook" all mean take "hook" → takes/hook.mov, takes/hook_2.mov, … */
export const takeName = (t) => (t == null ? t : String(t).replace(/^\.?\/?takes\//, "").replace(/\.[a-z0-9]{2,4}$/i, ""));

/** Files in takes/ that belong to take name `take` (e.g. "hook" → hook_1.mov, hook-2.mp4, hook.mov). */
export function takeFiles(reelDir, take) {
  const dir = path.join(reelDir, "takes");
  take = takeName(take);
  const re = new RegExp(`^${take.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}([ _.-].*)?\\.[a-z0-9]+$`, "i");
  return listMedia(dir, VIDEO_EXT).filter((f) => re.test(path.basename(f)));
}

/**
 * Is this a money reel (must end with the small print)?
 *   "money": true|false in reel.json always wins.
 *   category with money "always" → yes (none here; ft.subaandh's finance category).
 *   category with money "currency" (travel, fitness) → only if a € / $ / £ amount is on screen or spoken.
 *   no category (older reels) → inferred from chart types and currency symbols.
 */
export function isMoneyReel(reel) {
  if (typeof reel.money === "boolean") return reel.money;
  const hasCurrency = /[€$£]/.test(JSON.stringify(reel.beats || []));
  const cat = reel.category != null ? loadCategories()[reel.category] : null;
  if (cat) return cat.money === "always" || hasCurrency;
  return !!reel.beats?.some((b) => MONEY_TYPES.has(b.type)) || hasCurrency;
}

/**
 * "style": "viral-short" in reel.json → the reel-level settings saved in styles/viral-short.json ("style"),
 * as defaults: a key written in reel.json wins. Only reel styles ("format": "9:16") apply; the long-form style
 * belongs in ft.subaandh's episode.json.
 */
export function applyStyle(reel, errors) {
  if (reel.style == null) return reel;
  const dir = path.join(ROOT, "styles");
  const reelStyles = () => (fs.existsSync(dir) ? fs.readdirSync(dir) : []).filter((f) => f.endsWith(".json"))
    .filter((f) => { try { return readJSON(path.join(dir, f)).format === "9:16"; } catch { return false; } }).map((f) => f.replace(/\.json$/, ""));
  const p = path.join(dir, `${reel.style}.json`);
  if (typeof reel.style !== "string" || !fs.existsSync(p)) {
    errors.push(`"style" must name a reel style in styles/ (${reelStyles().join(", ") || "none saved"}), got ${JSON.stringify(reel.style)}`);
    return reel;
  }
  const saved = readJSON(p);
  if (saved.format !== "9:16") {
    errors.push(`style "${reel.style}" is not a reel style (reel styles: ${reelStyles().join(", ")}); long-form styles go in episode.json`);
    return reel;
  }
  return { ...(saved.style || {}), ...reel };
}

/**
 * Validate + normalise a reel.
 * @param opts.checkMedia  require takes/vo/broll files to exist (build); off for checklist.
 * Returns { reel, beats } where each beat has .segments[] and .data (parsed CSV rows).
 */
export async function loadReel(reelDir, opts = {}) {
  const checkMedia = opts.checkMedia !== false;
  const reelFile = path.join(reelDir, "reel.json");
  const errors = [];
  const reel = applyStyle(readJSON(reelFile), errors);
  const registry = await loadRegistry();

  if (!Array.isArray(reel.beats) || reel.beats.length === 0) fail(`${rel(reelFile)}: "beats" must be a non-empty array.`);
  // Tracker numbers first: everything below validates the substituted values.
  const numbers = applyNumbers(reel, reelDir, errors);
  if (reel.target_duration_s != null && typeof reel.target_duration_s !== "number") errors.push(`target_duration_s must be a number`);
  if (reel.pace != null && reel.pace !== false && !(typeof reel.pace === "number" && reel.pace >= 1.5 && reel.pace <= 6)) {
    errors.push(`"pace" must be seconds between 1.5 and 6 (how often the picture changes), or false to turn pacing off`);
  }
  if (reel.face_led != null && typeof reel.face_led !== "boolean") errors.push(`"face_led" must be true or false`);
  if (reel.face_share != null && !(typeof reel.face_share === "number" && reel.face_share >= 0 && reel.face_share <= 1)) {
    errors.push(`"face_share" must be a fraction between 0 and 1 (e.g. 0.3 = your face on screen ≈ 30 % of the time)`);
  }
  const faceLed = reel.face_led === true;
  const strList = (v) => Array.isArray(v) && v.every((k) => typeof k === "string" && k.trim());
  if (reel.keywords != null && !strList(reel.keywords)) errors.push(`"keywords" must be a list of words or phrases, e.g. ["notebook", "pull day"]`);
  if (reel.keyword_cards != null && typeof reel.keyword_cards !== "boolean") errors.push(`"keyword_cards" must be true or false`);
  if (reel.captions != null && typeof reel.captions !== "boolean" && reel.captions !== "box") errors.push(`"captions" must be true, false (no on-screen captions anywhere in the reel) or "box" (a small box on the chest, the word being said highlighted)`);
  // "punch": the face sizes cycled at each change on face shots, e.g. [1.0, 1.15, 1.3]. Face clips are made larger to stay sharp.
  // false: never zoom (the face keeps its framing; the punch-in after the hook becomes a cut).
  if (reel.punch != null && reel.punch !== false && !(Array.isArray(reel.punch) && reel.punch.length >= 2 && reel.punch.length <= 4 && reel.punch.every((z) => typeof z === "number" && z >= 1 && z <= 1.6) && reel.punch[0] === 1)) {
    errors.push(`"punch" must be 2 to 4 face sizes from 1.0 to 1.6, starting at 1.0, e.g. [1.0, 1.15, 1.3], or false (never zoom)`);
  }
  // "pauses": inside a line, a pause over `max` seconds is shortened to `keep` (default 0.7 → 0.35; tight talking style 0.4 → 0.2).
  // "skin" (faces only, classic filters, not an AI retouch): "smooth", "bright" (midtone lift), "smooth_bright",
  // "studio" (skin-masked smoothing, glow, grain: media.mjs skinStudio).
  if (reel.skin != null && !SKIN_VALUES.includes(reel.skin)) errors.push(`"skin" must be one of ${SKIN_VALUES.map((s) => `"${s}"`).join(", ")}`);
  // "pie" (reel): how long a pie moment stays (moment_s) and the room added after its sentence (gap_s).
  if (reel.pie != null) {
    const { moment_s = 1.5, gap_s = 0.8 } = reel.pie || {};
    if (!(moment_s >= 0.8 && moment_s <= 4)) errors.push(`"pie.moment_s" must be 0.8 to 4 seconds`);
    if (!(gap_s >= 0 && gap_s <= 2)) errors.push(`"pie.gap_s" must be 0 to 2 seconds`);
  }
  if (reel.pauses != null) {
    const { max, keep } = reel.pauses;
    if (!(typeof max === "number" && typeof keep === "number" && keep >= 0.1 && max >= keep && max <= 2)) errors.push(`"pauses" must be {"max": seconds, "keep": seconds} with 0.1 ≤ keep ≤ max ≤ 2, e.g. {"max": 0.4, "keep": 0.2}`);
  }
  if (reel.face_under != null && typeof reel.face_under !== "boolean") errors.push(`"face_under" must be true or false`);
  // "ticks": a soft paper tick (template/sfx/tick.wav) as each card line lands and each ✗ turns into a ✓.
  // "loop_end": the end card fades back into the hook's first frame, so the replay runs on without a jump.
  // "sfx": the calm sound set (template/sfx: hit, swell, unlock, tick): a soft hit on frame 0, and the sounds a beat
  // asks for on its words ("sfx" on the beat). Off: no sounds but the ticks.
  // "face_shade": false: no darkening over face shots (the face layer's bottom shade and the face_hook gradient; the
  // default shade tints a shirt close to the background colour, e.g. an olive tee on emerald; Short-11). The take's own
  // fade (fade_band.py) then carries the headlines.
  for (const k of ["ticks", "loop_end", "sfx", "face_shade"]) if (reel[k] != null && typeof reel[k] !== "boolean") errors.push(`"${k}" must be true or false`);
  if (reel.numbers != null && reel.numbers !== "frozen") errors.push(`"numbers" can only be "frozen" (keep the last numbers.json; leave it out to recalculate at every build)`);
  // "voice_only": your voice from the takes, no face on screen; every graphic stays as it is, over the dark background.
  if (reel.voice_only != null && typeof reel.voice_only !== "boolean") errors.push(`"voice_only" must be true or false`);
  if (reel.face_under && !faceLed) warn(`"face_under" only works in face-led reels ("face_led": true) — ignored`);
  const categories = loadCategories();
  if (reel.category != null && !categories[reel.category]) errors.push(`category "${reel.category}" is unknown. Known: ${Object.keys(categories).join(", ")}`);
  const placeholderLeft = JSON.stringify(reel).match(/\{\{[^}]+\}\}/g);
  if (placeholderLeft) errors.push(`unfilled starter placeholders: ${[...new Set(placeholderLeft)].join(", ")}`);

  const beats = [];
  const vosNeeded = [], facesNeeded = [];
  for (const [i, raw] of reel.beats.entries()) {
    const where = `beats[${i}] (${raw.type})`;
    const comp = registry[raw.type];
    if (!comp) {
      errors.push(`${where}: unknown type "${raw.type}". Known: ${Object.keys(registry).join(", ")}`);
      continue;
    }
    let x = comp.x;
    const beat = { index: i, type: raw.type, raw, comp, props: raw.props || {}, blur: !!raw.blur };
    // Items with their own "vo_line" (checklist): one spoken line per item, played in the items' order, so the lines
    // can come from anywhere in the takes (e.g. a countdown, 4 → 1, from a take said 1 → 4).
    const own = x.item_sync && !x.segments_from && Array.isArray(beat.props[x.item_sync]) ? beat.props[x.item_sync] : [];
    if (own.some((it) => it && it.vo_line)) {
      if (raw.vo_line) errors.push(`${where}: "vo_line" goes on the beat or on every item, not both`);
      else if (!own.every((it) => it && it.vo_line)) errors.push(`${where}: when one item has its own "vo_line", every item needs one`);
      else x = { ...x, segments_from: x.item_sync };
    }
    if (raw.keywords != null && !(Array.isArray(raw.keywords) && raw.keywords.every((k) => typeof k === "string" && k.trim()))) {
      errors.push(`${where}: "keywords" must be a list of words or phrases`);
    }
    validateSchema(beat.props, { ...comp.schema, type: "object" }, `${where}.props`, errors);
    applyRules(beat, x.rules, where, errors);

    // Segments: one per spoken line, or one per item of a props array ("segments_from" in x-reel).
    const srcs = x.segments_from ? (beat.props[x.segments_from] || []) : [raw];
    // Silent beat: a voice-over component given "duration_s" and no vo_line lasts that long, with no audio or captions
    // (text-only reels: pop-up text over footage, music added in the app).
    if (raw.duration_s != null) {
      if (!(typeof raw.duration_s === "number" && raw.duration_s >= 0.5 && raw.duration_s <= 15)) errors.push(`${where}: "duration_s" must be seconds from 0.5 to 15`);
      else if (x.audio === "vo" && !x.segments_from && !raw.vo_line) beat.silent = true;
      else if (x.audio !== "none") errors.push(`${where}: "duration_s" makes a beat silent: only for a voice-over component without "vo_line"`);
    }
    if (raw.transition_in != null && !TRANSITIONS.has(raw.transition_in)) errors.push(`${where}: "transition_in" must be one of ${[...TRANSITIONS].join(", ")}`);
    beat.segments = srcs.map((s, si) => ({
      key: x.segments_from ? `b${i}s${si}` : `b${i}`,
      vo_line: s.vo_line, sync_word: s.sync_word, broll: asList(s.broll).map(brollName), broll_note: s.broll_note,
      clips: asList(s.broll).map((b) => clipOptions(b, where, errors)),
      blur: s.blur != null ? !!s.blur : !!raw.blur,
      take: x.segments_from ? undefined : takeName(raw.take),
    }));
    // Face-led reels: every voice-over line is spoken on camera too (found anywhere in takes/).
    // "face_take" (beat or reel): only that take's recordings are searched, e.g. to keep the voice from one reading.
    // "vo": true on a beat: its line is a voice-over recorded on its own (vo/*.wav), not said on camera.
    if (raw.vo != null && typeof raw.vo !== "boolean") errors.push(`${where}: "vo" must be true or false`);
    if (faceLed && x.audio === "vo" && raw.vo !== true) for (const s of beat.segments) if (!s.take) {
      s.face = true;
      const ft = raw.face_take ?? reel.face_take;
      if (ft) s.face_take = takeName(ft);
    }

    // "orbit": icons (template/runtime/icons.js) or images in broll/ (e.g. "logo_sony.png") circling the head.
    if (raw.orbit != null) {
      const o = raw.orbit;
      if (!o || !Array.isArray(o.items) || o.items.length < 2 || o.items.length > 10) errors.push(`${where}: "orbit" needs "items": 2 to 10 icon names or PNG files in broll/ (e.g. from npm run graphics "logos")`);
      else for (const it of o.items) {
        if (typeof it !== "string") { errors.push(`${where}: orbit item ${JSON.stringify(it)} must be an icon name or an image file name`); continue; }
        if (/\.png$/i.test(it)) { if (checkMedia && !fs.existsSync(path.join(reelDir, "broll", it))) errors.push(`${where}: orbit image broll/${it} not found`); }
        else if (!iconNames().includes(it)) errors.push(`${where}: orbit icon "${it}" is not in template/runtime/icons.js (${iconNames().join(", ")})`);
      }
      for (const k of ["from", "until"]) if (o[k] != null && raw.vo_line == null && !x.segments_from) errors.push(`${where}: orbit "${k}" needs a spoken line`);
      if (o.seconds_per_turn != null && !(o.seconds_per_turn >= 3 && o.seconds_per_turn <= 20)) errors.push(`${where}: orbit "seconds_per_turn" must be 3 to 20 (slow and calm)`);
    }

    // "marks" (face_hook, text): graphics on spoken words. Icons must exist; figures (count, pie) must be said in the
    // line as written; a strike must name words of the headline; "into" points at a later tile.
    if (Array.isArray(beat.props?.marks)) beat.props.marks.forEach((m, k, all) => {
      const w = `${where}.props.marks[${k}]`;
      const kinds = ["tile", "track", "strike"].filter((x) => m[x]);
      if (kinds.length !== 1) errors.push(`${w}: needs exactly one of "tile" (an icon), "track" (face brackets with a tag) or "strike" (headline words)`);
      if (m.tile && !iconNames().includes(m.tile)) errors.push(`${w}: icon "${m.tile}" is not in template/runtime/icons.js (${iconNames().join(", ")})`);
      const line = String(raw.vo_line || "");
      if (m.count != null && !line.includes(String(m.count).trim())) errors.push(`${w}: count ${m.count} is not said in the line ("${line}") — figures come from the script`);
      if (m.strike) {
        const head = String(beat.props.first_frame_text || beat.props.text || "").toLowerCase().replace(/[^\p{L}\p{N}%\s-]/gu, "");
        const want = String(m.strike).toLowerCase().replace(/[^\p{L}\p{N}%\s-]/gu, "");
        if (!head.includes(want)) errors.push(`${w}: strike "${m.strike}" is not in the headline ("${beat.props.first_frame_text || beat.props.text || ""}")`);
      }
      if (m.into != null && !(m.into > k && all[m.into] && all[m.into].tile)) errors.push(`${w}: "into" must be the index of a later tile mark`);
      if (m.pie) {
        if (!/^\d+(\.\d+)?%$/.test(String(m.pie.value || "").trim())) errors.push(`${w}: pie "value" must be a share like "3%"`);
        else if (!line.includes(m.pie.value.trim())) errors.push(`${w}: pie value ${m.pie.value} is not said in the line ("${line}") — figures come from the script`);
      }
    });
    // "sfx" on a beat: sounds on spoken words, [{ "word", "sound": hit|swell|unlock|tick, "lead": s before the word (negative: after),
    // "gain" }]. A swell's lead defaults to its length, so it peaks on the word. Needs "sfx": true on the reel.
    if (raw.sfx != null) {
      if (!Array.isArray(raw.sfx) || !raw.sfx.length || raw.sfx.length > 6) errors.push(`${where}: "sfx" must be a list of 1 to 6 sounds`);
      else raw.sfx.forEach((s, k) => {
        const w = `${where}.sfx[${k}]`;
        if (!s || typeof s.word !== "string" || !s.word.trim()) errors.push(`${w}: needs "word" (a word of the line)`);
        if (!SFX_SOUNDS.includes(s?.sound)) errors.push(`${w}: "sound" must be one of ${SFX_SOUNDS.join(", ")}`);
        if (s?.lead != null && !(typeof s.lead === "number" && s.lead >= -2 && s.lead <= 2)) errors.push(`${w}: "lead" must be -2 to 2 seconds (negative: after the word)`);
        if (s?.gain != null && !(typeof s.gain === "number" && s.gain > 0 && s.gain <= 1.5)) errors.push(`${w}: "gain" must be above 0 and at most 1.5`);
        if (raw.vo_line && s?.word && !String(raw.vo_line).toLowerCase().includes(String(s.word).toLowerCase())) errors.push(`${w}: word "${s.word}" is not in vo_line`);
      });
      if (!reel.sfx) warn(`${where}: "sfx" needs "sfx": true on the reel (the style) — ignored`);
    }
    // "zoom" on a face line: the face eases to a size on a word, [{ "word", "to": 1–1.2, "over_s": seconds (0.3 = a
    // punch, 3–6 = a slow push) }]; the next beat starts back at 1.0. Face clips are made larger to stay sharp.
    if (raw.zoom != null) {
      if (!Array.isArray(raw.zoom) || !raw.zoom.length || raw.zoom.length > 4) errors.push(`${where}: "zoom" must be a list of 1 to 4 moves`);
      else raw.zoom.forEach((z, k) => {
        const w = `${where}.zoom[${k}]`;
        if (!z || typeof z.word !== "string" || !z.word.trim()) errors.push(`${w}: needs "word" (a word of the line)`);
        if (!(typeof z?.to === "number" && z.to >= 1 && z.to <= 1.2)) errors.push(`${w}: "to" must be a face size from 1.0 to 1.2 (calm, and the 1080p take stays sharp)`);
        if (z?.over_s != null && !(typeof z.over_s === "number" && z.over_s >= 0.2 && z.over_s <= 8)) errors.push(`${w}: "over_s" must be 0.2 to 8 seconds`);
        if (raw.vo_line && z?.word && !String(raw.vo_line).toLowerCase().includes(String(z.word).toLowerCase())) errors.push(`${w}: word "${z.word}" is not in vo_line`);
      });
    }
    // line_chart "down_count": the falling months it marks must be the data's, and said in the line (figures come from
    // the script and the Public data, never typed in).
    if (raw.type === "line_chart" && beat.props.down_count != null && raw.data) {
      try {
        const rows = loadCSV(path.join(reelDir, raw.data), comp.x.data);
        const downs = rows.filter((r, k) => k > 0 && r.value < rows[k - 1].value).length;
        if (downs !== beat.props.down_count) errors.push(`${where}: "down_count" is ${beat.props.down_count} but ${raw.data} falls in ${downs} month(s)`);
      } catch { /* the CSV error is reported below */ }
      const said = String(raw.vo_line || "").toLowerCase();
      const words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
      if (!said.includes(String(beat.props.down_count)) && !said.includes(words[beat.props.down_count] || "\u0000")) errors.push(`${where}: down_count ${beat.props.down_count} is not said in the line`);
    }
    if (raw.voice_only != null && typeof raw.voice_only !== "boolean") errors.push(`${where}: "voice_only" must be true or false`);
    else if (raw.voice_only === false && !reel.voice_only) warn(`${where}: "voice_only": false only matters in a voice-only reel ("voice_only": true) — ignored`);
    if (raw.hold_s != null && !(typeof raw.hold_s === "number" && raw.hold_s >= 0 && raw.hold_s <= 2)) errors.push(`${where}: "hold_s" must be 0 to 2 seconds (room after the line)`);
    if (beat.type === "split") (beat.props.items || []).forEach((it, k) => {
      if (!iconNames().includes(it.icon)) errors.push(`${where}.props.items[${k}]: icon "${it.icon}" is not in template/runtime/icons.js (${iconNames().join(", ")})`);
    });

    // "face" on a face-led line: true = your face for the whole line, false = the graphic for the whole line,
    // "under" = your face for the whole line with the component's text over it (needs no b-roll).
    if (raw.face != null) {
      if (![true, false, "under"].includes(raw.face)) errors.push(`${where}: "face" must be true, false or "under"`);
      else if (!beat.segments.some((s) => s.face)) warn(`${where}: "face" only works on a voice-over line of a face-led reel ("face_led": true) — ignored`);
      else if (raw.face === "under" && beat.segments.some((s) => s.broll.length)) errors.push(`${where}: "face": "under" shows your face behind the text, so leave "broll" out`);
    }
    const faceUnder = raw.face === "under" && beat.segments.some((s) => s.face);

    if (x.audio === "take") {
      if (!raw.take) errors.push(`${where}: needs "take" (name of the face take, e.g. "hook" → takes/hook_1.mov)`);
      if (!raw.vo_line) errors.push(`${where}: needs "vo_line" (the line you say on camera; used to match takes)`);
    }
    if (x.audio === "vo" && !beat.silent) {
      beat.segments.forEach((s, si) => {
        if (!s.vo_line && !s.take) errors.push(`${where}${x.segments_from ? `.props.${x.segments_from}[${si}]` : ""}: needs "vo_line"`);
      });
    }
    if (x.audio === "none" && (raw.vo_line || raw.take)) warn(`${where}: this component is silent (fixed ${x.fixed_duration_s}s) — vo_line/take ignored`);

    // Media requirements. "face": false on a face-led line with no b-roll: the component alone on the dark background
    // (e.g. a closing line as text, the voice carrying on).
    const darkOnly = raw.face === false && beat.segments.some((s) => s.face) && beat.segments.every((s) => !s.broll.length);
    if (x.media === "broll" && !faceUnder && !darkOnly) beat.segments.forEach((s, si) => { if (!s.broll.length) errors.push(`${where}${x.segments_from ? `.props.${x.segments_from}[${si}]` : ""}: needs "broll"`); });
    for (const s of beat.segments) if (s.broll.length > 3) warn(`${where}: ${s.broll.length} b-roll clips in one line — more than 3 hard cuts feels frantic`);

    if (checkMedia) {
      for (const s of beat.segments) {
        for (const b of s.broll) if (!fs.existsSync(path.join(reelDir, "broll", b))) errors.push(`${where}: missing file broll/${b}`);
        if (s.take) {
          if (!takeFiles(reelDir, s.take).length) errors.push(`${where}: no take files for "${s.take}" in takes/ (expected e.g. takes/${s.take}_1.mov)`);
        } else if (s.face_take && !takeFiles(reelDir, s.face_take).length) {
          errors.push(`${where}: no take files for face_take "${s.face_take}" in takes/`);
        } else if (s.vo_line && x.audio !== "none" && !beat.silent) (s.face ? facesNeeded : vosNeeded).push(where);
      }
    }

    // Data CSV.
    if (x.data) {
      if (!raw.data && x.data.required) errors.push(`${where}: needs "data": "data/<file>.csv" with columns ${Object.keys(x.data.columns).join(", ")}`);
      if (raw.data) {
        const p = path.join(reelDir, raw.data);
        if (!fs.existsSync(p)) errors.push(`${where}: missing file ${raw.data}`);
        else {
          try { beat.data = loadCSV(p, x.data); }
          catch (e) { errors.push(`${where}: ${e.message}`); }
        }
      }
    } else if (raw.data) errors.push(`${where}: "${raw.type}" does not take a data CSV`);

    if (raw.sync_word && !x.segments_from && raw.vo_line) {
      const norm = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}%€$£.]+/gu, " ").trim();
      if (!norm(raw.vo_line).includes(norm(raw.sync_word))) errors.push(`${where}: sync_word "${raw.sync_word}" is not in vo_line`);
    }
    beats.push(beat);
  }

  if (checkMedia && facesNeeded.length && !listMedia(path.join(reelDir, "takes"), VIDEO_EXT).length) {
    errors.push(`face-led reel: takes/ has no recordings for the ${facesNeeded.length} spoken line(s). Record the script on camera (RECORD.md), or run: npm run placeholders -- ${path.basename(reelDir)}`);
  }
  if (checkMedia && vosNeeded.length && !listMedia(path.join(reelDir, "vo")).length) {
    errors.push(`vo/ is empty but ${vosNeeded.length} beat(s) need voice-over (${vosNeeded.slice(0, 3).join("; ")}…). Record it, or run: npm run placeholders -- ${path.basename(reelDir)}`);
  }

  // Money reels: small print is mandatory and exact.
  if (isMoneyReel(reel)) {
    const last = reel.beats[reel.beats.length - 1];
    if (last?.type !== "end_card") errors.push(`money reel must end with an end_card`);
    else if (!last.props?.small_print) errors.push(`money reel end_card needs props.small_print = "${MONEY_SMALL_PRINT}"`);
    else if (!last.props.small_print.includes(MONEY_SMALL_PRINT)) errors.push(`money reel small_print must contain "${MONEY_SMALL_PRINT}" (got "${last.props.small_print}")`);
  }

  // "punch": false: no zoom anywhere. Every face size is 1.0 and a punch-in transition becomes a cut.
  if (reel.punch === false) {
    reel.punch = [1, 1];
    for (let i = 1; i < beats.length; i++) if (transitionBetween(beats[i - 1], beats[i]) === "punch") beats[i].raw.transition_in = "cut";
  }
  // Transition budget: punch after face_hook (unless "punch": false), hard cuts elsewhere (max MAX_HARD_CUTS).
  let hard = 0;
  for (let i = 1; i < beats.length; i++) if (transitionBetween(beats[i - 1], beats[i]) === "cut") hard++;
  if (hard > MAX_HARD_CUTS) warn(`${hard} hard cuts between beats (house style is ${MAX_HARD_CUTS} max) — consider merging beats`);

  if (errors.length) fail(`${rel(reelFile)} failed validation:\n  • ${errors.join("\n  • ")}`);
  return { reel, beats, registry, numbers, money: isMoneyReel(reel), category: reel.category ? { id: reel.category, ...categories[reel.category] } : null };
}

export function transitionBetween(prev, next) {
  if (!prev) return "cut";
  if (next.raw?.transition_in) return next.raw.transition_in;
  if (next.comp.x.transition_in) return next.comp.x.transition_in;
  if (prev.comp.x.transition_out) return prev.comp.x.transition_out;
  return "cut";
}

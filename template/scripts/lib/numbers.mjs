// Tracker numbers in reel.json: [[metric]] or [[metric.variant]] anywhere in a beat.
//   ensureNumbers  recalculates them from the live tracker (template/tracker/cli.py resolve) → reels/<id>/numbers.json
//   applyNumbers   substitutes them into the beats before validation, and refuses private figures without approval.
import fs from "node:fs";
import path from "node:path";
import { fail, warn, readJSON, rel, run, pythonBin, step } from "./util.mjs";

const TOKEN = /\[\[([A-Za-z0-9_.-]+)\]\]/g;
const WHOLE = /^\[\[([A-Za-z0-9_.-]+)\]\]$/;
const STALE_DAYS = 14;

export const usesNumbers = (beats) => /\[\[[A-Za-z0-9_.-]+\]\]/.test(JSON.stringify(beats || []));

/**
 * Recalculate the reel's numbers from the tracker, unless --frozen (then the last numbers.json is used).
 * "numbers": "frozen" in reel.json does the same for every build: the figures approved and in the video stay,
 * whatever the tracker says later (run `npm run numbers -- resolve <id>` by hand to recalculate).
 */
export function ensureNumbers(id, dir, argv = process.argv.slice(2)) {
  const reel = readJSON(path.join(dir, "reel.json"));
  if (!usesNumbers(reel.beats)) return;
  const flag = reel.numbers === "frozen" ? '"numbers": "frozen"' : ["--frozen", "--offline"].find((f) => argv.includes(f));
  if (flag) {
    if (!fs.existsSync(path.join(dir, "numbers.json"))) fail(`${flag}, but reels/${id}/numbers.json does not exist yet. Run: npm run numbers -- resolve ${id}`);
    step(`Numbers: ${flag}, using the last calculated numbers.json`);
    return;
  }
  step("Numbers: recalculate from the tracker");
  const r = run(pythonBin(), [path.join("template", "tracker", "cli.py"), "resolve", id], { inherit: true, allowFail: true });
  if (r.status !== 0) fail(`Could not calculate the numbers for ${id} (see above). To build with the last calculated numbers, add --frozen.`);
}

/** Substitute [[…]] in reel.beats in place. Pushes problems to `errors`. Returns numbers.json metadata or null. */
export function applyNumbers(reel, dir, errors) {
  if (!usesNumbers(reel.beats)) return null;
  const id = path.basename(dir);
  const file = path.join(dir, "numbers.json");
  if (!fs.existsSync(file)) {
    errors.push(`this reel uses [[…]] tracker numbers but ${rel(file)} is missing. Run: npm run numbers -- resolve ${id}`);
    return null;
  }
  const nums = readJSON(file);
  const value = (tok, where, whole) => {
    const [mid, ...rest] = tok.split(".");
    const variant = rest.join(".");
    const m = nums.metrics?.[mid];
    if (!m) { errors.push(`${where}: [[${tok}]] is not in numbers.json. Run: npm run numbers -- resolve ${id}`); return null; }
    if (!m.public && !m.approved) {
      errors.push(`${where}: [[${tok}]] is a private figure (${m.label}). It needs the owner's approval for this post: ` +
        `ask, and only then run npm run numbers -- approve ${id} ${mid}`);
      return null;
    }
    if (variant) {
      if (!(variant in (m.variants || {}))) {
        errors.push(`${where}: [[${tok}]]: "${mid}" has no variant "${variant}". Variants: ${Object.keys(m.variants || {}).join(", ")}`);
        return null;
      }
      return m.variants[variant];
    }
    // A whole-string number token stays a number (counter.from/to, milestone.value); otherwise the display text.
    if (whole && typeof m.value === "number") return m.value;
    return m.display;
  };
  const walk = (v, where) => {
    if (typeof v === "string") {
      const w = v.match(WHOLE);
      if (w) { const r = value(w[1], where, true); return r == null ? v : r; }
      return v.replace(TOKEN, (s, tok) => { const r = value(tok, where, false); return r == null ? s : String(r); });
    }
    if (Array.isArray(v)) return v.map((x, i) => walk(x, `${where}[${i}]`));
    if (v && typeof v === "object") return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x, `${where}.${k}`)]));
    return v;
  };
  reel.beats = reel.beats.map((b, i) => walk(b, `beats[${i}] (${b?.type})`));

  if (nums.as_of) {
    const days = Math.floor((Date.now() - Date.parse(nums.as_of)) / 864e5);
    if (days > STALE_DAYS) warn(`tracker numbers are as of ${nums.as_of} (${days} days ago). Update the tracker if that is not intended.`);
  }
  return { as_of: nums.as_of, source: nums.source, calculated_on: nums.calculated_on };
}

// Shared helpers: paths (always relative to the project root), process running, ffprobe, logging.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../..");
export const TEMPLATE = path.join(ROOT, "template");
export const REELS = path.join(ROOT, "reels");
export const rel = (p) => path.relative(ROOT, p) || ".";

export const FPS = 30;
export const W = 1080;
export const H = 1920;
export const TAIL_S = 0.25; // added after every line's audio
export const MEDIA_EXT = /\.(mov|mp4|m4v|mkv|webm|wav|m4a|mp3|aac|aif|aiff|flac)$/i;
export const VIDEO_EXT = /\.(mov|mp4|m4v|mkv|webm)$/i;

const c = (n) => (s) => (process.stdout.isTTY ? `\x1b[${n}m${s}\x1b[0m` : s);
export const color = { red: c(31), green: c(32), yellow: c(33), dim: c(2), bold: c(1) };

export function log(...a) { console.log(...a); }
export function step(s) { console.log(color.bold(`\n▸ ${s}`)); }
export function warn(s) { console.warn(color.yellow(`⚠  ${s}`)); }

export class ReelError extends Error {}
export function fail(msg) { throw new ReelError(msg); }

/** Wrap a CLI main(): print ReelErrors cleanly and exit 1. */
export async function cli(main) {
  try {
    await main();
  } catch (e) {
    if (e instanceof ReelError) {
      console.error(color.red(`\n✖ ${e.message}`));
      process.exit(1);
    }
    throw e;
  }
}

export function reelIdFromArgs(argv = process.argv.slice(2)) {
  const id = argv.find((a) => !a.startsWith("-"));
  if (!id) fail("Missing reel id. Usage: npm run <script> -- <id>   (folder name under reels/)");
  if (id.startsWith("_")) fail(`"${id}" is a starter folder, not a reel. Copy a starter into reels/<id>/reel.json first.`);
  const dir = path.join(REELS, id);
  if (!fs.existsSync(path.join(dir, "reel.json"))) fail(`reels/${id}/reel.json not found.`);
  return { id, dir };
}

/** Run a command synchronously; throws with stderr tail on failure. */
export function run(cmd, args, opts = {}) {
  const r = spawnSync(cmd, args, { encoding: "utf8", maxBuffer: 1 << 28, cwd: opts.cwd || ROOT, env: { ...process.env, ...(opts.env || {}) }, stdio: opts.inherit ? "inherit" : "pipe" });
  if (r.error) fail(`Could not run ${cmd}: ${r.error.message}`);
  if (r.status !== 0 && !opts.allowFail) {
    const tail = String(r.stderr || "").trim().split("\n").slice(-15).join("\n");
    fail(`${cmd} failed (exit ${r.status}):\n  ${cmd} ${args.join(" ")}\n${tail}`);
  }
  return r;
}

export function ffmpeg(args, opts) { return run("ffmpeg", ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", ...args], opts); }

export function probe(file) {
  const r = run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", file]);
  const j = JSON.parse(r.stdout);
  const v = j.streams.find((s) => s.codec_type === "video");
  const a = j.streams.find((s) => s.codec_type === "audio");
  return {
    duration: Number(j.format.duration || v?.duration || a?.duration || 0),
    video: v ? { width: v.width, height: v.height, transfer: v.color_transfer || "", primaries: v.color_primaries || "", rotation: rotationOf(v) } : null,
    audio: a ? { rate: Number(a.sample_rate), channels: a.channels } : null,
  };
}
function rotationOf(v) {
  const sd = (v.side_data_list || []).find((s) => s.rotation != null);
  return sd ? Number(sd.rotation) : Number(v.tags?.rotate || 0);
}

export function pythonBin() {
  const venv = path.join(ROOT, ".venv", "bin", "python");
  return fs.existsSync(venv) ? venv : "python3";
}

export function readJSON(p) {
  try { return JSON.parse(fs.readFileSync(p, "utf8")); }
  catch (e) { fail(`Invalid JSON in ${rel(p)}: ${e.message}`); }
}
export function writeJSON(p, obj) {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  fs.writeFileSync(p, JSON.stringify(obj, null, 2) + "\n");
}

export function listMedia(dir, re = MEDIA_EXT) {
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir).filter((f) => re.test(f) && !f.startsWith(".")).sort().map((f) => path.join(dir, f));
}

export const round = (x, d = 3) => Math.round(x * 10 ** d) / 10 ** d;
export const slug = (s) => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 40) || "clip";

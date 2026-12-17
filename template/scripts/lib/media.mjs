// ffmpeg processing: voice chain, HLG→SDR, 9:16 crop, warm grade, sharpen, circle crop, blur, b-roll fitting.
import fs from "node:fs";
import path from "node:path";
import { ffmpeg, probe, run, warn, FPS, W, H, round } from "./util.mjs";

// ---------------------------------------------------------------- voice
const VOICE_PRE = [
  "aformat=channel_layouts=mono",
  "highpass=f=85",
  "afftdn=nf=-25:nr=12",
  "equalizer=f=160:t=q:w=1:g=2",
  "equalizer=f=3500:t=q:w=1:g=3",
  "equalizer=f=9000:t=q:w=1:g=1.5",
  "acompressor=threshold=0.1:ratio=3:attack=8:release=120:makeup=1.6",
].join(",");
const LUFS_LINE = -15;

function segConcat(kind, segs) {
  // kind: "a" | "v". Cuts the source into keep-segments and joins them.
  const trim = kind === "a" ? "atrim" : "trim";
  const pts = kind === "a" ? "asetpts" : "setpts";
  const parts = segs.map(([s, e], i) => `[0:${kind}]${trim}=start=${s}:end=${e},${pts}=PTS-STARTPTS[${kind}${i}]`);
  const labels = segs.map((_, i) => `[${kind}${i}]`).join("");
  parts.push(`${labels}concat=n=${segs.length}:v=${kind === "v" ? 1 : 0}:a=${kind === "a" ? 1 : 0}[${kind}cat]`);
  return parts.join(";");
}

/** Cut, clean and loudness-normalise one spoken line → mono 48 kHz WAV. Returns its duration (s). */
export function processVoice(src, segs, out) {
  const D = round(segs.reduce((a, [s, e]) => a + (e - s), 0), 3);
  const head = segConcat("a", segs);
  // Pass 1: measure.
  // (info log level: loudnorm prints its JSON measurement there)
  const r = run("ffmpeg", ["-hide_banner", "-nostdin", "-i", src, "-filter_complex", `${head};[acat]${VOICE_PRE},loudnorm=I=${LUFS_LINE}:TP=-1.5:LRA=11:print_format=json`, "-f", "null", "-"]);
  const m = parseLoudnorm(r.stderr);
  const ln = m
    ? `loudnorm=I=${LUFS_LINE}:TP=-1.5:LRA=11:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true`
    : `loudnorm=I=${LUFS_LINE}:TP=-1.5:LRA=11`;
  const fadeOut = Math.max(0, D - 0.04).toFixed(3);
  ffmpeg(["-i", src, "-filter_complex",
    `${head};[acat]${VOICE_PRE},${ln},aresample=48000,afade=t=in:d=0.03,afade=t=out:st=${fadeOut}:d=0.04[out]`,
    "-map", "[out]", "-c:a", "pcm_s16le", "-ar", "48000", out]);
  return probe(out).duration;
}

export function parseLoudnorm(stderr) {
  const m = String(stderr).match(/\{[^{}]*"input_i"[^{}]*\}/s);
  if (!m) return null;
  try { return JSON.parse(m[0]); } catch { return null; }
}

/** Integrated loudness (LUFS) of a file's audio. */
export function measureLUFS(file) {
  const r = run("ffmpeg", ["-hide_banner", "-nostdin", "-i", file, "-af", "loudnorm=I=-14.5:TP=-1:LRA=11:print_format=json", "-vn", "-f", "null", "-"]);
  const m = parseLoudnorm(r.stderr);
  return m ? { I: Number(m.input_i), TP: Number(m.input_tp), LRA: Number(m.input_lra) } : null;
}

// ---------------------------------------------------------------- video
const HDR_TRANSFERS = new Set(["arib-std-b67", "smpte2084"]);

function toneMap(info) {
  const t = info.video?.transfer;
  if (!HDR_TRANSFERS.has(t)) return null;
  // HLG / PQ → SDR bt709 (zscale + hable)
  return [
    `zscale=tin=${t}:pin=bt2020:min=bt2020nc:t=linear:npl=100`,
    "format=gbrpf32le",
    "zscale=p=bt709",
    "tonemap=tonemap=hable:desat=0",
    "zscale=t=bt709:m=bt709:r=tv",
    "format=yuv420p",
  ].join(",");
}

/** 9:16 crop window: x / y place it (0 = left/top, 0.5 = centre), zoom ≥ 1 makes it tighter. Defaults = centre crop. */
export function crop916({ x = 0.5, y = 0.5, zoom = 1, oversample = 1 } = {}) {
  const w = `trunc(min(iw\\,ih*9/16)/${zoom}/2)*2`, h = `trunc(min(ih\\,iw*16/9)/${zoom}/2)*2`;
  // oversample: a clip that will be punched in on is made larger than the frame, so it stays sharp when scaled up.
  const ow = Math.round((W * oversample) / 2) * 2, oh = Math.round((H * oversample) / 2) * 2;
  return `crop=w='${w}':h='${h}':x='(iw-ow)*${x}':y='(ih-oh)*${y}',scale=${ow}:${oh}:flags=lanczos,setsar=1`;
}

/** How much larger than the frame a take can usefully be made for punch-ins up to `maxZoom`: never beyond its own pixels. */
export function oversampleFor(info, maxZoom) {
  if (!maxZoom || maxZoom <= 1 || !info.video) return 1;
  const rot = Math.abs(info.video.rotation || 0) % 180 === 90;
  const sw = rot ? info.video.height : info.video.width, sh = rot ? info.video.width : info.video.height;
  const have = Math.min(sw, (sh * 9) / 16) / W;
  return Math.max(1, Math.min(maxZoom, have));
}
const GRADE_WARM = "colorbalance=rs=0.04:gs=0.01:bs=-0.04:rm=0.03:bm=-0.03,eq=saturation=1.06:contrast=1.03";
const SHARPEN = "unsharp=5:5:0.45:5:5:0";
const BLUR = "gblur=sigma=28";
// reel.json "skin" (faces only, mirrors long-form style "skin" in template/longform/render.py): classic filters, not
// an AI retouch. smooth: light smoothing of flat, low-contrast areas (skin), edges and features kept. bright: a midtone
// lift (exposure on the face; black and white points and the colour balance unchanged).
const SKIN_SMOOTH = "smartblur=lr=1.8:ls=0.6:lt=6";
const SKIN_BRIGHT = "curves=all='0/0 0.5/0.56 1/1'";
export const SKIN_VALUES = ["none", "smooth", "bright", "smooth_bright", "studio"];
// studio: the midtone lift, then smoothing on skin only (a mask from fixed skin-tone chroma ranges, measured on the
// owner's graded takes on 3 Dec 2026: Cb ≈ 111, Cr ≈ 151; wall, hair, shirt and books fall outside), at 75 % so pores
// stay; blotches evened in the chroma; a faint highlight glow; after sharpening, a fixed-seed film grain. Every step
// is a fixed filter: nothing is generated, so it is not an AI retouch. Mirrored in template/longform/render.py.
export function skinStudio(w, h, p = "sk") {
  const mw = Math.round(w / 8) * 2, mh = Math.round(h / 8) * 2;
  const m = "clip(1.5-hypot((cb(X,Y)-111)/10,(cr(X,Y)-151)/11),0,1)*clip((lum(X,Y)-60)/30,0,1)*190";
  return [
    `format=yuv444p,split=3[${p}a][${p}b][${p}c]`,
    `;[${p}b]smartblur=lr=4:ls=0.9:lt=12:cr=5:cs=1:ct=30[${p}s]`,
    `;[${p}c]scale=${mw}:${mh}:flags=area,geq=lum='${m}':cb='${m}':cr='${m}',gblur=sigma=2,scale=${w}:${h}:flags=bilinear[${p}k]`,
    `;[${p}a][${p}s][${p}k]maskedmerge,split[${p}g][${p}h]`,
    `;[${p}h]scale=${mw}:${mh}:flags=area,lutyuv=y='clip((val-150)*2.5,0,255)':u=128:v=128,gblur=sigma=8,scale=${w}:${h}:flags=bilinear[${p}l]`,
    `;[${p}g][${p}l]blend=c0_mode=screen:c0_opacity=0.12`,
  ].join("");
}
const SKIN_GRAIN = "noise=c0s=3:c0f=t:all_seed=1897";
/** Skin filters around the sharpening: { pre, post }. w × h: the frame size at that point (studio needs it). */
function skinFilters(skin, w, h) {
  const s = skin || "none";
  if (s === "studio") return { pre: [SKIN_BRIGHT, skinStudio(w, h)], post: [SKIN_GRAIN] };
  return { pre: [/bright/.test(s) ? SKIN_BRIGHT : null, /smooth/.test(s) ? SKIN_SMOOTH : null], post: [] };
}
// Square crop for face_circle: eyes sit a third from the top of the 9:16 frame → centre the square on the face.
const CIRCLE = "crop=900:900:90:250,scale=840:840:flags=lanczos";
const ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-g", String(FPS), "-pix_fmt", "yuv420p", "-r", String(FPS), "-an", "-movflags", "+faststart"];

function chain(info, { circle, blur, x, y, zoom, grade = true, oversample = 1, skin = "none" }) {
  // grade: false keeps a clip's colours exactly as drawn (brand graphics), like long-form graphic clips.
  const ow = Math.round((W * oversample) / 2) * 2, oh = Math.round((H * oversample) / 2) * 2;
  const sk = grade ? skinFilters(skin, ow, oh) : { pre: [], post: [] };
  return [toneMap(info), crop916({ x, y, zoom, oversample }), grade ? GRADE_WARM : null, ...sk.pre, grade ? SHARPEN : null, ...sk.post, blur ? BLUR : null, circle ? CIRCLE : null, `fps=${FPS}`, "format=yuv420p"].filter(Boolean).join(",");
}

/**
 * Face take: same keep-segments as its audio so lips stay in sync.
 * preroll: seconds of frozen first frame before the line (for circle reveals); tail: seconds after.
 */
/** Mean level (dB) of a file's audio over [ss, ss + d), or null when it can't be measured. */
function meanVolume(src, ss, d) {
  const r = run("ffmpeg", ["-hide_banner", "-nostdin", "-ss", ss.toFixed(3), "-t", d.toFixed(3), "-i", src, "-vn", "-af", "volumedetect", "-f", "null", "-"], { allowFail: true });
  const m = /mean_volume: (-?[\d.]+) dB/.exec(r.stderr || "");
  return m ? parseFloat(m[1]) : null;
}
// The footage after a line counts as speech when it is within this many dB of the line itself.
const SPEECH_DB = 8;

export function processTake(src, segs, out, { circle = false, blur = false, preroll = 0, tail = 0, maxZoom = 1, skin = "none" } = {}) {
  const info = probe(src);
  if (!info.video) throw new Error(`${src} has no video stream`);
  const oversample = circle ? 1 : oversampleFor(info, maxZoom);
  const s2 = segs.map((s) => [...s]);
  const last = s2[s2.length - 1];
  // Room after the line ("tail"): the take's own footage after the line, unless you are already saying the next
  // words there (a moving mouth with no sound reads as bad lip sync); then the last frame is held instead.
  let extra = Math.min(tail, Math.max(0, info.duration - last[1]));
  let held = false;
  if (extra > 0.05) {
    const after = meanVolume(src, last[1], extra), line = meanVolume(src, s2[0][0], Math.min(3, last[1] - s2[0][0]));
    if (after != null && line != null && after > line - SPEECH_DB) { extra = 0; held = true; }
  }
  last[1] = round(last[1] + extra, 3);
  const D = s2.reduce((a, [s, e]) => a + (e - s), 0);
  const total = D + preroll + (tail - extra);
  const pad = `tpad=start_mode=clone:start_duration=${preroll.toFixed(3)}:stop_mode=clone:stop_duration=${(tail - extra + 0.5).toFixed(3)}`;
  ffmpeg(["-i", src, "-filter_complex", `${segConcat("v", s2)};[vcat]${chain(info, { circle, blur, oversample, skin })},${pad},trim=duration=${total.toFixed(3)}[out]`,
    "-map", "[out]", ...ENC, out]);
  return { hdr: !!toneMap(info), duration: total, oversample, held: held && tail > 0.05 };
}

/**
 * B-roll clip fitted to exactly `need` seconds, starting at `in` s of the source (loops if the source is shorter).
 * `until` is the intended out-point: running past it only warns. x / y / zoom: the 9:16 crop window (crop916).
 */
export function processBroll(src, need, out, { blur = false, in: start = 0, until, x, y, zoom, grade } = {}) {
  const info = probe(src);
  if (!info.video) throw new Error(`${src} has no video stream`);
  if (start >= info.duration) throw new Error(`${src}: "in" ${start}s is past the end (${info.duration.toFixed(2)}s)`);
  if (until != null && start + need > until + 0.05) warn(`${path.basename(src)}: the shot needs ${need.toFixed(2)}s from ${start}s, past its out-point ${until}s`);
  const args = info.duration - start < need + 0.05 ? ["-stream_loop", "-1"] : [];
  const seek = start > 0 ? ["-ss", start.toFixed(3)] : [];
  ffmpeg([...args, ...seek, "-i", src, "-t", need.toFixed(3), "-vf", chain(info, { blur, x, y, zoom, grade }), ...ENC, out]);
  return { hdr: !!toneMap(info), duration: need };
}

export function exists(p) { return fs.existsSync(p); }

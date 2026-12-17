// Write build/ as a self-contained HyperFrames project: index.html + brand.css + fonts + runtime + used components.
import fs from "node:fs";
import path from "node:path";
import { TEMPLATE } from "./util.mjs";

// The running pie (reelkit.js piePages): a glass disc in the top third, over the dimmed face. Centre, ring radius,
// ring width, gap between slices, glass disc radius (px).
export const PIE = { cx: 540, cy: 478, r: 178, w: 50, gap: 6, disc: 238 };
// "voice_only": no face to keep clear, so the pie sits in the middle of the screen, larger.
export const PIE_CENTRED = { cx: 540, cy: 700, r: 210, w: 58, gap: 6, disc: 282 };

const escAttr = (s) => String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const f of fs.readdirSync(src)) {
    const s = path.join(src, f), d = path.join(dst, f);
    if (fs.statSync(s).isDirectory()) copyDir(s, d);
    else fs.copyFileSync(s, d);
  }
}

function splitComponentHTML(html) {
  const styles = [...html.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/gi)].map((m) => m[1]).join("\n");
  const markup = html.replace(/<style[^>]*>[\s\S]*?<\/style>/gi, "").trim();
  return { styles, markup };
}

// Every <video> needs a stable id (HyperFrames freezes media without one) and must NOT sit inside a timed element.
const video = (id, src, start, dur, mediaStart = 0) =>
  `<video id="${id}" class="clip" src="${src}" muted playsinline preload="auto" data-start="${start}" data-duration="${dur}" data-media-start="${mediaStart}"></video>`;
// Untimed wrappers around videos: pacing moves them (b-roll reframes, punch-ins, face on/off) — see reelkit.js.
const wrap = (cls, id, inner) => `<div class="${cls}" id="${id}">${inner}</div>`;

export function compose(buildDir, timeline, registry) {
  const G = timeline.voice_only ? PIE_CENTRED : PIE;   // pie geometry
  // Assets (relative paths only).
  fs.copyFileSync(path.join(TEMPLATE, "brand.css"), path.join(buildDir, "brand.css"));
  copyDir(path.join(TEMPLATE, "fonts"), path.join(buildDir, "fonts"));
  copyDir(path.join(TEMPLATE, "vendor"), path.join(buildDir, "vendor"));
  copyDir(path.join(TEMPLATE, "runtime"), path.join(buildDir, "runtime"));

  const used = [...new Set(timeline.beats.map((b) => b.type))];
  const parts = {};
  for (const type of used) {
    const comp = registry[type];
    parts[type] = splitComponentHTML(fs.readFileSync(path.join(comp.dir, "index.html"), "utf8"));
    const dst = path.join(buildDir, "components", comp.folder);
    fs.mkdirSync(dst, { recursive: true });
    fs.copyFileSync(path.join(comp.dir, "animate.js"), path.join(dst, "animate.js"));
  }

  const layers = timeline.beats.map((b) => {
    const z = 10 + b.index * 3;
    const vStart = +(b.start - b.overlap_in).toFixed(3);
    const vDur = +(b.duration + b.overlap_in).toFixed(3);
    let markup = parts[b.type].markup;
    const mediaLayer = [];

    b.shots.forEach((c, k) => mediaLayer.push(wrap("shot", `shot-${b.index}-${k}`, video(`v-broll-${b.index}-${k}`, c.out, c.start, c.duration, c.media_start))));
    let top = "";
    if (b.faces.length && !b.voice_only) {
      // Face-led: the line's face clip(s) above the content, shown only during face states, with its keyword cards.
      const kws = (b.keywords || []).map((kw, k) => {
        const cls = kw.kind === "number" ? "kw num" : "kw word";
        const size = kw.kind === "number" ? Math.round(132 * Math.min(1, 7 / kw.text.length)) : Math.round(104 * Math.min(1, 12 / kw.text.length));
        return `<div class="${cls}" id="kw-${b.index}-${k}" style="font-size:${size}px">${escAttr(kw.text)}</div>`;
      }).join("");
      top = `  <div class="media layer facelayer" id="facelayer-${b.index}" style="z-index:${z + 2};visibility:hidden">` +
        b.faces.map((f, k) => wrap("face-wrap", `facewrap-${b.index}-${k}`, video(`v-face-${b.index}-${k}`, f.out, f.start, f.duration))).join("") +
        `${timeline.face_shade === false ? "" : '<div class="kw-shade"></div>'}${kws}</div>`;   // the shade on every face shot, so they all look the same ("face_shade": false in reel.json: none)
    }
    if (b.take && !b.voice_only) {
      const v = wrap("take-wrap", `takewrap-${b.index}`, video(`v-take-${b.index}`, b.take.out, b.take.start, b.take.duration));
      // A component can frame the take itself (an element with data-media="take", e.g. face_circle's circle).
      // That element is copied into an UNTIMED layer above the beat (videos may not nest in timed elements);
      // the original stays in the beat as a backdrop. Components reach both with kit.q(beat, selector).
      const m = markup.match(/<([a-z]+)([^>]*data-media="take"[^>]*)>/);
      if (m) {
        const root = (markup.match(/class="([^"]*\bc-[a-z0-9_]+[^"]*)"/) || [])[1] || `c-${b.type}`;
        top = `  <div class="media layer" id="mediatop-${b.index}" style="z-index:${z + 2}"><div class="${root.replace(/\blayer\b/, "").trim()} layer" style="background:none">` +
          `<${m[1]}${m[2]}>${v}</${m[1]}></div></div>`;
      } else mediaLayer.push(v);
    }
    // Head ring: an untimed layer above the face, shown by reelkit.js between the ring's two words.
    const orbit = b.orbit ? `  <div class="layer orbit" id="orbit-${b.index}" style="z-index:${z + 2};visibility:hidden">` +
      b.orbit.items.map((it, k) => {
        // Each item sits on a small smoked-glass chip: a disc for an icon, a pill for a logo.
        const cw = it.src ? it.w + 44 : 96, ch = it.src ? it.h + 30 : 96;
        return `<div class="orb${it.src ? " pill" : ""}" id="orb-${b.index}-${k}" style="width:${cw}px;height:${ch}px;margin:${-ch / 2}px 0 0 ${-cw / 2}px">` +
          `<span style="width:${it.w}px;height:${it.h}px">${it.src ? `<img src="${escAttr(it.src)}" alt="">` : `<i data-icon="${escAttr(it.icon)}"></i>`}</span></div>`;
      }).join("") + `</div>` : "";
    return [
      `  <div class="media layer" id="media-${b.index}" style="z-index:${z}">${mediaLayer.length ? "\n    " + mediaLayer.join("\n    ") + "\n  " : ""}</div>`,
      `  <div class="beat clip" id="beat-${b.index}" data-type="${b.type}" data-start="${vStart}" data-duration="${vDur}" style="z-index:${z + 1}">\n    ${markup.replace(/\n/g, "\n    ")}\n  </div>`,
      top,
      orbit,
    ].filter(Boolean).join("\n");
  });

  // The running pie: one untimed layer over every beat (under the captions), shown and drawn by reelkit.js.
  let pie = "";
  if (timeline.pie) {
    timeline.pie.geom = G;
    const c = `cx="${G.cx}" cy="${G.cy}" r="${G.r}" stroke-width="${G.w}" transform="rotate(-90 ${G.cx} ${G.cy})"`;
    pie = `  <div class="pie-page" id="pie" style="visibility:hidden"><div class="pie-wrap"><div class="pie-glass"></div><svg viewBox="0 0 1080 1920">` +
      `<circle class="pie-track" ${c}/>` + timeline.pie.slices.map((_, k) => `<circle class="pie-slice" id="pie-s-${k}" ${c} stroke-dasharray="0 9999"/>`).join("") +
      `</svg><div class="pie-mid"><div class="pie-val"></div><div class="pie-lab"></div></div></div></div>`;
  }

  const html = `<!doctype html>
<!-- GENERATED by template/scripts/build.mjs from reel.json — do not edit; edit components/ or reel.json instead. -->
<html lang="en" data-resolution="portrait">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=1080, height=1920" />
  <title>${escAttr(timeline.title || timeline.id || "reel")}</title>
  <script src="vendor/gsap.min.js"></script>
  <link rel="stylesheet" href="brand.css" />
  <style>
.shot, .take-wrap, .face-wrap { position: absolute; inset: 0; }
/* Keyword cards on face-led face shots: below the face and the captions, inside the safe zone. */
.kw-shade { position: absolute; left: 0; right: 0; bottom: 0; height: 38%;
  background: linear-gradient(180deg, rgba(15, 46, 43,0) 0%, rgba(15, 46, 43,.55) 45%, rgba(15, 46, 43,.8) 100%); }
.kw { position: absolute; left: var(--gutter); right: var(--gutter); top: 1300px; height: 200px; display: flex;
  align-items: center; justify-content: center; text-align: center; white-space: nowrap; opacity: 0; visibility: hidden;
  text-shadow: var(--shadow-soft); }
.kw.num { font-family: var(--font-head); font-weight: 700; letter-spacing: -0.03em; color: var(--gold); font-variant-numeric: tabular-nums; }
.kw.word { font-family: var(--font-accent); font-style: italic; font-weight: 500; color: var(--cream); }
/* Head rings: items circling the face (reelkit.js orbit()). Cream marks, a soft shadow, no glass: understated. */
.orbit { pointer-events: none; }
.orb { position: absolute; left: 0; top: 0; display: flex; align-items: center; justify-content: center; color: var(--cream);
  border-radius: 50%; background: color-mix(in srgb, var(--bg) 50%, transparent);
  -webkit-backdrop-filter: blur(14px); backdrop-filter: blur(14px);
  border: 1.5px solid color-mix(in srgb, var(--cream) 28%, transparent); box-shadow: 0 12px 28px rgba(15, 46, 43,.42);
  will-change: transform, opacity; }
.orb.pill { border-radius: 999px; }
.orb span { display: block; }
.orb img, .orb i, .orb svg { display: block; width: 100%; height: 100%; }
/* Glass tiles (list items, face_hook marks): smoked glass, a cream line icon, a figure and/or a short label. */
.gtile { position: absolute; width: 196px; height: 256px; opacity: 0; will-change: transform, opacity; }
.gtile .bob { position: absolute; inset: 0; }
.gtile .glass { position: absolute; inset: 0; border-radius: 26px; overflow: hidden;
  background: color-mix(in srgb, var(--bg) 46%, transparent);
  -webkit-backdrop-filter: blur(18px) saturate(1.08); backdrop-filter: blur(18px) saturate(1.08);
  border: 1.5px solid color-mix(in srgb, var(--cream) 30%, transparent);
  box-shadow: 0 22px 48px rgba(15, 46, 43, .45), inset 0 1px 0 color-mix(in srgb, var(--white) 16%, transparent); }
.gtile .fill { position: absolute; left: 0; right: 0; bottom: 0; height: 0;
  background: linear-gradient(180deg, color-mix(in srgb, var(--gold) 52%, transparent) 0, color-mix(in srgb, var(--gold) 22%, transparent) 14px, color-mix(in srgb, var(--gold) 16%, transparent) 100%);
  border-top: 2.5px solid var(--gold); }
.gtile .ic { position: absolute; left: 50%; top: 26px; width: 64px; height: 64px; margin-left: -32px; color: var(--cream); }
.gtile .ic svg { width: 100%; height: 100%; display: block; }
.gtile .num { position: absolute; left: 0; right: 0; top: 106px; text-align: center; font: 700 70px/1 var(--font-head);
  color: var(--white); letter-spacing: -0.02em; font-variant-numeric: tabular-nums; text-shadow: var(--shadow-soft); }
.gtile .tl { position: absolute; left: 12px; right: 12px; top: 192px; text-align: center; font: 600 23px/1.15 var(--font-head);
  color: var(--cream); }
/* A tile with no figure: the icon large in the middle, the label under it. */
.gtile.big .ic { top: 50px; width: 104px; height: 104px; margin-left: -52px; }
.gtile.big .tl { top: 184px; font-size: 26px; }
/* Marks (runtime/marks.js): tracking brackets with a scan line and a tag; a strike through headline words. */
.mk-track { position: absolute; opacity: 0; will-change: transform, opacity; pointer-events: none; }
.mk-track i { position: absolute; width: 58px; height: 58px; border: 0 solid var(--cream); filter: drop-shadow(0 2px 6px rgba(15, 46, 43, .5)); }
.mk-track i.a { left: 0; top: 0; border-left-width: 4px; border-top-width: 4px; border-top-left-radius: 14px; }
.mk-track i.b { right: 0; top: 0; border-right-width: 4px; border-top-width: 4px; border-top-right-radius: 14px; }
.mk-track i.c { left: 0; bottom: 0; border-left-width: 4px; border-bottom-width: 4px; border-bottom-left-radius: 14px; }
.mk-track i.d { right: 0; bottom: 0; border-right-width: 4px; border-bottom-width: 4px; border-bottom-right-radius: 14px; }
.mk-scan { position: absolute; left: 10px; right: 10px; top: 0; height: 3px; opacity: 0;
  background: linear-gradient(90deg, transparent, color-mix(in srgb, var(--cream) 90%, transparent) 20%, var(--cream) 50%, color-mix(in srgb, var(--cream) 90%, transparent) 80%, transparent);
  box-shadow: 0 0 22px 6px color-mix(in srgb, var(--cream) 30%, transparent); }
.mk-tag { position: absolute; opacity: 0; padding: 12px 22px; border-radius: 999px; white-space: nowrap;
  background: color-mix(in srgb, var(--bg) 58%, transparent); -webkit-backdrop-filter: blur(14px); backdrop-filter: blur(14px);
  border: 1.5px solid color-mix(in srgb, var(--cream) 28%, transparent);
  font: 600 26px/1 var(--font-head); letter-spacing: .1em; text-transform: uppercase; color: var(--cream); }
.mk-tag.solo { left: 0; right: 0; margin: 0 auto; width: fit-content; }   /* voice only: no face, the tag alone */
.gtile .ic { transform-style: preserve-3d; }
.mk-struck { position: relative; }
.mk-x { position: absolute; left: -0.04em; right: -0.04em; top: 54%; height: 0.075em; border-radius: 0.04em; background: var(--cream);
  transform-origin: 0 50%; box-shadow: 0 1px 6px rgba(15, 46, 43, .45); }
/* The dark layer over the face while the pie is up (reelkit.js pieDim): deeper at the top behind the glass. */
.pdim { position: absolute; inset: 0; opacity: 0; pointer-events: none;
  background: linear-gradient(180deg, color-mix(in srgb, var(--bg) 86%, transparent) 0%, color-mix(in srgb, var(--bg) 74%, transparent) 30%,
    color-mix(in srgb, var(--bg) 56%, transparent) 48%, color-mix(in srgb, var(--bg) 56%, transparent) 100%); }
/* The running pie (reelkit.js piePages): a smoked-glass disc in the top third with the ring on it. Over every beat,
   under the captions; the face dims under it (each component's .pdim). */
.pie-page { position: absolute; inset: 0; z-index: 49; pointer-events: none; }
.pie-page .pie-wrap { position: absolute; inset: 0; transform-origin: ${G.cx}px ${G.cy}px; }
.pie-page .pie-glass { position: absolute; left: ${G.cx - G.disc}px; top: ${G.cy - G.disc}px; width: ${2 * G.disc}px; height: ${2 * G.disc}px;
  border-radius: 50%; background: color-mix(in srgb, var(--bg) 44%, transparent);
  -webkit-backdrop-filter: blur(22px) saturate(1.08); backdrop-filter: blur(22px) saturate(1.08);
  border: 1.5px solid color-mix(in srgb, var(--cream) 30%, transparent);
  box-shadow: 0 26px 60px rgba(15, 46, 43, .5), inset 0 1.5px 0 color-mix(in srgb, var(--white) 18%, transparent); }
.pie-page svg { position: absolute; left: 0; top: 0; width: 1080px; height: 1920px; overflow: visible; }
.pie-page .pie-track { fill: none; stroke: color-mix(in srgb, var(--cream) 12%, transparent); }
.pie-page .pie-slice { fill: none; stroke: var(--beige); }
.pie-page .pie-mid { position: absolute; left: 0; right: 0; top: ${G.cy - 62}px; text-align: center; }
.pie-page .pie-val { font: 700 92px/1 var(--font-head); color: var(--white); letter-spacing: -0.03em; font-variant-numeric: tabular-nums;
  text-shadow: var(--shadow-soft); }
.pie-page .pie-lab { margin-top: 10px; font: 600 28px/1.1 var(--font-head); color: var(--cream); white-space: nowrap; }
${used.map((t) => `/* ---- ${t} ---- */\n${parts[t].styles.trim()}`).join("\n")}
  </style>
</head>
<body>
<div id="root"${timeline.face_shade === false ? ' class="no-face-shade"' : ""} data-composition-id="main" data-start="0" data-duration="${timeline.duration}" data-width="1080" data-height="1920" data-fps="30">
${layers.join("\n")}
${pie}
  <div id="captions"></div>
</div>
<script src="runtime/reelkit.js"></script>
<script src="runtime/icons.js"></script>
<script src="runtime/marks.js"></script>
${used.map((t) => `<script src="components/${registry[t].folder}/animate.js"></script>`).join("\n")}
<script>
  window.__REEL__ = ${JSON.stringify(timeline).replace(/</g, "\\u003c")};
  ReelKit.boot();
</script>
</body>
</html>
`;
  fs.writeFileSync(path.join(buildDir, "index.html"), html);
  // Minimal HyperFrames project metadata so the CLI treats build/ as a project.
  fs.writeFileSync(path.join(buildDir, "hyperframes.json"), JSON.stringify({ paths: { assets: "media" }, media: { autoProxy: true } }, null, 2) + "\n");
}

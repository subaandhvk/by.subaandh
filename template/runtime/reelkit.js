/* ReelKit — in-browser runtime shared by every component.
 *
 * build/index.html loads, in order: gsap → reelkit.js → each components/<type>/animate.js
 * → boot (window.__REEL__ = timeline.json, then ReelKit.boot()).
 *
 * A component's animate.js calls:
 *   ReelKit.register("type", {
 *     mount(el, beat, kit)        // fill DOM from beat.props / beat.data (sync, runs before frame 0)
 *     animate(tl, el, beat, kit)  // add tweens to the master timeline at ABSOLUTE times
 *   });
 *
 * Deterministic only: no Date.now(), no Math.random(), no fetch.
 */
(function () {
  "use strict";
  const registry = {};

  const esc = (s) =>
    String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /** Wrap the first occurrence of `word` in `text` with <span class="cls">. Case-insensitive, whole text otherwise escaped. */
  function emphasize(text, word, cls) {
    const t = String(text || "");
    if (!word) return esc(t);
    const i = t.toLowerCase().indexOf(String(word).toLowerCase());
    if (i < 0) return esc(t);
    return esc(t.slice(0, i)) + `<span class="${cls}">` + esc(t.slice(i, i + word.length)) + "</span>" + esc(t.slice(i + word.length));
  }

  /** Format a number using props.format = {prefix, suffix, decimals, locale, compact}. */
  function fmt(n, f) {
    f = f || {};
    const d = f.decimals == null ? 0 : f.decimals;
    let body;
    if (f.compact) {
      const abs = Math.abs(n);
      const [div, unit] = abs >= 1e9 ? [1e9, "B"] : abs >= 1e6 ? [1e6, "M"] : abs >= 1e3 ? [1e3, "k"] : [1, ""];
      body = (n / div).toLocaleString(f.locale || "en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) + unit;
    } else {
      body = n.toLocaleString(f.locale || "en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
    }
    return (f.prefix || "") + body + (f.suffix || "");
  }

  /** Count a number up frame by frame (GSAP onUpdate fires on every seek). */
  function countUp(tl, el, from, to, at, dur, f, ease) {
    // Seek-safe: only onUpdate (fires on every render/seek); the ease ends exactly on `to`.
    const o = { v: from };
    el.textContent = fmt(from, f);
    tl.fromTo(o, { v: from }, { v: to, duration: dur, ease: ease || "power2.out", immediateRender: false,
      onUpdate: () => { el.textContent = fmt(o.v, f); } }, at);
  }

  /**
   * Captions: chunks of 2–4 words, each word appears on its own timestamp.
   * "captions": "box" in reel.json: the chunk sits in a small box on the chest, all its words there from the start,
   * dimmed, each one brightening as it is said.
   */
  function captions(tl, beat) {
    const host = document.getElementById("captions");
    const box = kit.reel && kit.reel.caption_style === "box";
    (beat.captions || []).forEach((chunk, ci) => {
      const div = document.createElement("div");
      div.className = box ? "cap-chunk box" : "cap-chunk";
      div.id = `cap-${beat.index}-${ci}`;
      if (beat.caption_y) div.style.top = beat.caption_y;
      div.innerHTML = chunk.words.map((w) => `<span class="cap-word">${esc(w.text)}</span>`).join(" ");
      host.appendChild(div);
      tl.set(div, { autoAlpha: 1 }, chunk.start);
      tl.set(div, { autoAlpha: 0 }, chunk.end);
      div.querySelectorAll(".cap-word").forEach((span, wi) => {
        if (box) tl.fromTo(span, { opacity: 0.45 }, { opacity: 1, duration: 0.1, ease: "none", immediateRender: false }, chunk.words[wi].start);
        else tl.fromTo(span, { opacity: 0, y: 10 }, { opacity: 1, y: 0, duration: 0.12, ease: "power2.out" }, chunk.words[wi].start);
      });
    });
  }

  /** Transitions between beats (cut | punch | circle). Applied to the INCOMING beat. */
  function transitionIn(tl, beat) {
    const els = ["beat", "media", "mediatop", "facelayer"].map((k) => document.getElementById(`${k}-${beat.index}`)).filter(Boolean);
    if (beat.transition_in === "punch") {
      tl.fromTo(els, { scale: 1.14, transformOrigin: "50% 42%" }, { scale: 1, duration: 0.35, ease: "power3.out" }, beat.start);
    } else if (beat.transition_in === "circle") {
      tl.fromTo(els, { clipPath: "circle(0% at 50% 40%)" }, { clipPath: "circle(120% at 50% 40%)", duration: beat.overlap_in || 0.45, ease: "power2.inOut" }, beat.start - (beat.overlap_in || 0));
    }
  }

  /**
   * Pacing (template/scripts/lib/pacing.mjs): the picture changes at least every reel pace.
   *   b-roll shots   start at their framing (1.0, or 1.15 when a clip is reused) and push in 3 % over the shot
   *   punch          face takes alternate wide / 12 % closer at each moment
   *   reframe        graphics-only beats ease 4 % closer, then back, at each moment
   *   face states    face-led beats: the face layer on or off per state; each face state alternates its framing,
   *                  and may carry one keyword card (a figure in gold or a word in Lora italic) below the face
   * All with tl.set / tweens at absolute times, so seeking is safe.
   */
  function pacing(tl, beat) {
    const byId = (id) => document.getElementById(id);
    (beat.shots || []).forEach((s, k) => {
      const el = byId(`shot-${beat.index}-${k}`);
      if (el) tl.fromTo(el, { scale: s.scale, transformOrigin: "50% 45%" },
        { scale: s.scale * 1.03, duration: s.duration, ease: "none", immediateRender: false }, s.start);
    });
    const moments = beat.moments || [];
    // Face sizes (punch-ins) come from the build (pacing.mjs zoomPlan: reel.json "punch" cycled through the reel,
    // or wide / 12 % closer), so head rings can follow the same zoom.
    const zooms = beat.zooms || [];
    const take = byId(`takewrap-${beat.index}`);
    if (take) zooms.filter((z) => z.on === "take").forEach((z) => tl.set(take, { scale: z.scale, ...(z.origin ? { transformOrigin: z.origin } : {}) }, z.t));
    const reframe = moments.filter((m) => m.kind === "reframe");
    const el = byId(`beat-${beat.index}`);
    reframe.forEach((m, k) => tl.to(el, { scale: k % 2 === 0 ? 1.04 : 1, transformOrigin: "50% 45%", duration: 0.5, ease: "power2.inOut" }, m.t));
    if (beat.face_states) {
      const layer = byId(`facelayer-${beat.index}`);
      const wraps = (beat.faces || []).map((f, k) => byId(`facewrap-${beat.index}-${k}`)).filter(Boolean);
      const faceZooms = zooms.filter((z) => z.on === "face");
      // face_under: graphic states move the face layer under the beat (same z as the media layer, which it follows in
      // the DOM) instead of hiding it, so the talking face stays visible behind the component's see-through scrim.
      const zTop = layer ? Number(layer.style.zIndex) : 0;
      beat.face_states.forEach((st) => {
        if (beat.face_under) tl.set(layer, { autoAlpha: 1, zIndex: st.face ? zTop : zTop - 2 }, st.start);
        else tl.set(layer, { autoAlpha: st.face ? 1 : 0 }, st.start);
      });
      faceZooms.forEach((z) => tl.set(wraps, { scale: z.scale, transformOrigin: z.origin }, z.t));
      // "zoom" moves (timeline.mjs zoom_moves): the whole face layer eases to a size on a word, a slow push (sine) or a
      // short punch (power3); it starts each beat at 1.0. The origin is the face (face_box.py, measured by the build),
      // or y ≈ 1220 where the shortform takes put it by default.
      if (layer && (beat.zoom_moves || []).length) {
        const fb = beat.face_box, origin = fb ? `${(fb.cx * 100).toFixed(1)}% ${(fb.cy * 100).toFixed(1)}%` : "50% 60%";
        tl.set(layer, { scale: 1, transformOrigin: origin }, beat.start);
        beat.zoom_moves.forEach((z) => tl.to(layer, { scale: z.to, duration: z.dur, ease: z.dur >= 1 ? "sine.inOut" : "power3.out" }, z.t));
      }
      tl.set(layer, { autoAlpha: 0 }, beat.end);
      // Keyword cards: land on the word (rise + fade in 0.25 s), gone before the face shot ends.
      (beat.keywords || []).forEach((kw, k) => {
        const el = byId(`kw-${beat.index}-${k}`);
        if (!el) return;
        tl.set(el, { autoAlpha: 1 }, kw.t);
        tl.fromTo(el, { opacity: 0, y: 24 }, { opacity: 1, y: 0, duration: 0.25, ease: "power2.out", immediateRender: false }, kw.t);
        tl.set(el, { autoAlpha: 0 }, kw.end);
      });
    }
  }

  /**
   * Head ring ("orbit" in reel.json): items circling the face, from one spoken word to another. The ring is an
   * ellipse around the face (build: orbitRing); items on its front half (under the chin) are full size, on the back
   * half smaller and dimmer, and hidden while behind the head. The layer zooms with the face (same zoom plan, same
   * origin), so the ring stays around the head through punch-ins. One GSAP tween drives the angle; its onUpdate
   * places every item, so any frame can be rendered on its own (seek-safe, deterministic).
   */
  function orbit(tl, beat) {
    const o = beat.orbit;
    const layer = document.getElementById(`orbit-${beat.index}`);
    if (!o || !layer || !o.ring) return;
    layer.querySelectorAll("i[data-icon]").forEach((i) => { i.outerHTML = (window.ReelIcons || {})[i.dataset.icon] || ""; });
    const items = [...layer.querySelectorAll(".orb")];
    const { cx, cy, rx, ry, head } = o.ring;
    const n = items.length;
    const place = (turns) => {
      items.forEach((el, k) => {
        const a = 2 * Math.PI * (turns + k / n) + Math.PI / 2;     // k = 0 starts at the front, under the chin
        const x = cx + rx * Math.cos(a), y = cy + ry * Math.sin(a);
        const depth = (Math.sin(a) + 1) / 2;                       // 1 = front, 0 = back
        const side = Math.min(1, Math.max(0, (Math.abs(x - cx) - head * 0.75) / (head * 0.45)));
        const op = depth >= 0.5 ? 1 : (0.45 + 0.55 * depth * 2) * side; // behind the head → hidden
        el.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) scale(${(0.66 + 0.34 * depth).toFixed(3)})`;
        el.style.opacity = op.toFixed(3);
        el.style.zIndex = String(Math.round(depth * 10));
      });
    };
    const dur = Math.max(0.8, o.until - o.from);
    const p = { v: 0 };
    place(0);
    tl.set(layer, { autoAlpha: 0, scale: 1, transformOrigin: "50% 38%" }, Math.max(0, beat.start - (beat.overlap_in || 0)));
    // The ring zooms with the face.
    (beat.zooms || []).forEach((z) => tl.set(layer, { scale: z.scale }, z.t));
    tl.fromTo(p, { v: 0 }, { v: (dur + 0.5) / (o.seconds_per_turn || 7), duration: dur + 0.5, ease: "none", immediateRender: false,
      onUpdate: () => place(p.v) }, o.from - 0.2);
    tl.fromTo(layer, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.45, ease: "power2.out", immediateRender: false }, o.from);
    tl.to(layer, { autoAlpha: 0, duration: 0.4, ease: "power2.in" }, o.until);
    tl.set(layer, { autoAlpha: 0 }, beat.end);
  }

  /**
   * The running pie (reel.pie, from timeline.mjs): a smoked-glass disc in the top third, over the dimmed face.
   *   shows   when it is on screen: a "moment" after a sentence (rises in, holds, lifts away) or a "stay" (it stays
   *           while each new slice sweeps in on its figure, then floats up and out)
   *   slices  each sweeps in gold at its time (the one gold), the earlier ones beige; the figure counts up in the
   *           middle with its name
   * One number drives the ring: p goes from k to k + 1 while slice k sweeps, and draw(p) sets every slice and the
   * centre text, so any frame renders on its own. Slices are shares of the sum of the figures.
   */
  const PIE_SWEEP_S = 0.7;
  function piePages(tl, reel) {
    const pie = reel.pie, layer = document.getElementById("pie");
    if (!pie || !layer || !pie.geom) return;
    const { r, gap } = pie.geom, C = 2 * Math.PI * r;
    const vals = pie.slices.map((sl) => parseFloat(sl.value));
    const els = pie.slices.map((_, k) => document.getElementById(`pie-s-${k}`));
    const val = layer.querySelector(".pie-val"), lab = layer.querySelector(".pie-lab");
    let acc = 0;
    const geo = vals.map((v) => { const g = { off: (acc / pie.total) * C, len: Math.max(2, (v / pie.total) * C - gap) }; acc += v; return g; });
    const draw = (p) => {
      const cur = Math.max(0, Math.min(els.length - 1, Math.ceil(p - 1e-6) - 1));
      els.forEach((el, j) => {
        const f = Math.min(1, Math.max(0, p - j));
        el.setAttribute("stroke-dasharray", `${(geo[j].len * f).toFixed(2)} ${C.toFixed(2)}`);
        el.setAttribute("stroke-dashoffset", (-geo[j].off).toFixed(2));
        el.style.stroke = j === cur ? "var(--gold)" : "var(--beige)";
        el.style.opacity = j === cur ? "1" : "0.6";
      });
      const f = Math.min(1, Math.max(0, p - cur));
      const d = (String(pie.slices[cur].value).split(".")[1] || "").replace("%", "").length;
      // Nothing in the middle until the first slice starts (no "0%" while the pie rises in).
      // Whole figures count up rounded up, so a sweep that has started never reads "0%"; it ends exactly on the figure.
      const shown = d ? (vals[cur] * f).toFixed(d) : String(Math.min(vals[cur], Math.ceil(vals[cur] * f - 1e-9)));
      val.textContent = p > 1e-6 ? `${shown}%` : "";
      lab.textContent = p > 1e-6 ? pie.slices[cur].label : "";
    };
    const o = { p: 0 };
    draw(0);
    const wrap = layer.querySelector(".pie-wrap");
    // The layer starts hidden in its markup (compose.mjs); each show turns it on and off.
    (pie.shows || []).forEach((sh) => {
      // In: rises and settles. Out: a moment lifts away; a stay floats up and out.
      tl.set(layer, { autoAlpha: 1 }, sh.start);
      tl.fromTo(wrap, { opacity: 0, y: 24, scale: 0.94 }, { opacity: 1, y: 0, scale: 1, duration: 0.5, ease: "power2.out", immediateRender: false }, sh.start);
      const lift = sh.kind === "stay" ? 70 : 24;
      tl.to(wrap, { opacity: 0, y: -lift, scale: sh.kind === "stay" ? 0.9 : 0.97, duration: 0.45, ease: "power2.in" }, sh.end - 0.45);
      tl.set(layer, { autoAlpha: 0 }, sh.end);
    });
    pie.slices.forEach((sl, k) => {
      tl.fromTo(o, { p: k }, { p: k + 1, duration: PIE_SWEEP_S, ease: "power2.inOut", immediateRender: false, onUpdate: () => draw(o.p) }, sl.at);
    });
  }

  /**
   * The dark layer over the face while the pie is up (beat.pie_shows): a component's .pdim element, darker at the top
   * behind the glass, about 55 % over the face so expressions and lip-sync still read. Fades in and out with the pie.
   */
  function pieDim(tl, el, beat) {
    const dim = el && el.querySelector(".pdim");
    if (!dim) return;
    tl.set(dim, { opacity: 0 }, Math.max(0, beat.start - (beat.overlap_in || 0)));
    (beat.pie_shows || []).forEach((sh) => {
      if (sh.start >= beat.start) tl.to(dim, { opacity: 1, duration: 0.45, ease: "power2.out" }, sh.start);
      else tl.set(dim, { opacity: 1 }, beat.start - (beat.overlap_in || 0));
      if (sh.end <= beat.end) tl.to(dim, { opacity: 0, duration: 0.45, ease: "power2.inOut" }, sh.end - 0.3);
    });
  }

  /** All elements matching `sel` in a beat's overlay AND its lifted media layer (see compose.mjs). */
  function q(beat, sel) {
    return ["beat", "mediatop"].flatMap((k) => {
      const root = document.getElementById(`${k}-${beat.index}`);
      return root ? [...root.querySelectorAll(sel)] : [];
    });
  }

  /** Where the pie page's donut sits (a tile flies there just before its page cuts in), or null. */
  const pieCentre = () => (kit.reel && kit.reel.pie && kit.reel.pie.geom) ? { x: kit.reel.pie.geom.cx, y: kit.reel.pie.geom.cy } : null;

  const kit = { esc, emphasize, fmt, countUp, q, pieCentre, pieDim, gsap: () => window.gsap };

  window.ReelKit = {
    kit,
    register(type, impl) { registry[type] = impl; },
    boot() {
      const reel = window.__REEL__;
      kit.reel = reel;
      const tl = gsap.timeline({ paused: true });
      for (const beat of reel.beats) {
        const impl = registry[beat.type];
        if (!impl) throw new Error(`ReelKit: no component registered for type "${beat.type}"`);
        const el = document.getElementById(`beat-${beat.index}`);
        if (impl.mount) impl.mount(el, beat, kit);
        if (impl.animate) impl.animate(tl, el, beat, kit);
        if (beat.captions && beat.captions.length) captions(tl, beat);
        transitionIn(tl, beat);
        pacing(tl, beat);
        orbit(tl, beat);
        pieDim(tl, el, beat);
        // A voice-only reel with a face kept in this beat ("voice_only": false, e.g. the hook): the face fades to the
        // dark background as the first pie rises, and the reel stays dark from there.
        if (reel.voice_only && !beat.voice_only && (beat.pie_shows || []).length) {
          const els = ["media", "mediatop", "facelayer"].map((k) => document.getElementById(`${k}-${beat.index}`)).filter(Boolean);
          tl.to(els, { autoAlpha: 0, duration: 0.5, ease: "power2.inOut" }, beat.pie_shows[0].start);
        }
      }
      piePages(tl, reel);
      // Make sure the timeline spans the whole reel.
      tl.set({}, {}, reel.duration);
      window.__timelines = window.__timelines || {};
      window.__timelines["main"] = tl;
      tl.seek(0);
    },
  };
})();

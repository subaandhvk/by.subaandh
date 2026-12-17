/* Marks: graphics that land on spoken words, over a talking face (any component with a [data-slot="marks"] host:
 * face_hook, text). Timed by timeline.mjs (beat.marks: t, until_t, label_t, page); placed around the face the
 * build found (beat.face_box). Deterministic and seek-safe: tweens at absolute times only.
 *
 *   tile    a smoked-glass tile with a cream icon and a short label (.gtile, compose.mjs); with "count", a figure
 *           that counts up on its word. "side" left/right (eye height, alternating) or "at": "top" (top third).
 *           "spin" turns the icon once; a laptop's cursor blinks. "into": k glides it into mark k's tile.
 *   track   corner brackets lock onto the face, one scan line passes down, a short tag shows under them
 *   strike  a cream line draws through these words of the headline as the word is said
 */
(function () {
  "use strict";
  const W = 1080, H = 1920, TILE_W = 196, TILE_H = 256, SIDE = 36, TOP_Y = 300;
  const FACE = { cx: 0.5, cy: 0.47, w: 0.5, h: 0.28 };             // fallback when the build found no face
  const bare = (s) => String(s).toLowerCase().replace(/[^\p{L}\p{N}%]+/gu, "");

  /** The face box in px, a little larger than the detector's (forehead included), for the tracking brackets. */
  function faceRect(f) {
    const w = f.w * W, h = f.h * H;
    return { x: Math.round(f.cx * W - w * 0.62), y: Math.round(f.cy * H - h * 0.66), w: Math.round(w * 1.24), h: Math.round(h * 1.22) };
  }
  const num = (v) => { const m = /^(\d+(?:\.(\d+))?)/.exec(String(v || "").replace(/,/g, "")); return m ? { n: parseFloat(m[1]), d: m[2] ? m[2].length : 0, suffix: String(v).replace(/^[\d.,]+/, "") } : null; };

  function mount(el, beat, kit) {
    const host = el.querySelector('[data-slot="marks"]');
    if (!host) return;
    const icons = window.ReelIcons || {};
    const face = beat.face_box || FACE;
    let side = 0;
    (beat.marks || []).forEach((m, k) => {
      if (m.track) {
        const r = faceRect(face);
        // Voice only: no face to lock onto, so the tag shows on its own, centred where the face would be.
        if (beat.voice_only) {
          // Between the headline and the tile in the middle of the screen.
          host.insertAdjacentHTML("beforeend", `<div class="mk-tag solo" data-k="${k}" style="top:${Math.round(face.cy * H - TILE_H / 2 - 84)}px">${kit.esc(m.track)}</div>`);
          return;
        }
        host.insertAdjacentHTML("beforeend",
          `<div class="mk-track" data-k="${k}" style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px">` +
          `<i class="a"></i><i class="b"></i><i class="c"></i><i class="d"></i><div class="mk-scan"></div></div>` +
          // The tag sits above the top-left bracket, clear of the captions on the chest.
          `<div class="mk-tag" data-k="${k}" style="left:${r.x}px;top:${r.y - 72}px">${kit.esc(m.track)}</div>`);
        return;
      }
      if (!m.tile) return;
      let x, y;
      if (m.at === "top") { x = Math.round(W / 2 - TILE_W / 2); y = TOP_Y; }
      // Voice only: no face to sit beside, so the tile takes the middle of the screen (where the pie rises).
      else if (beat.voice_only) { x = Math.round(W / 2 - TILE_W / 2); y = Math.round(face.cy * H - TILE_H / 2); }
      else {
        const left = m.side ? m.side === "left" : side % 2 === 0;
        side = left ? 1 : 0;
        x = left ? SIDE : W - SIDE - TILE_W;
        y = Math.round(Math.min(H * 0.6 - TILE_H, Math.max(H * 0.3, face.cy * H - TILE_H / 2 - 30)));
      }
      const c = m.count != null ? num(m.count) : null;
      host.insertAdjacentHTML("beforeend",
        `<div class="gtile${c ? "" : " big"}" data-k="${k}" style="left:${x}px;top:${y}px"><div class="bob"><div class="glass"></div>` +
        `<div class="ic">${icons[m.tile] || ""}</div>${c ? `<div class="num">0${kit.esc(c.suffix)}</div>` : ""}` +
        `<div class="tl">${kit.esc(m.label || "")}</div></div></div>`);
    });
  }

  /** Spans of `headline` (one per word, class .w) that spell `phrase`, in order; [] if not found. */
  function wordsOf(headline, phrase) {
    if (!headline) return [];
    const spans = [...headline.querySelectorAll(".w")], want = String(phrase).split(/\s+/).map(bare).filter(Boolean);
    for (let i = 0; i + want.length <= spans.length; i++) {
      if (want.every((w, j) => bare(spans[i + j].textContent) === w)) return spans.slice(i, i + want.length);
    }
    return [];
  }

  function animate(tl, el, beat, kit, { headline } = {}) {
    const marks = beat.marks || [];
    const host = el.querySelector('[data-slot="marks"]');
    if (!marks.length || !host) return;
    // The marks follow the take's punch-ins (same sizes, same origin), so the brackets stay on the face.
    (beat.zooms || []).filter((z) => z.on === "take").forEach((z) => tl.set(host, { scale: z.scale, transformOrigin: z.origin || "50% 50%" }, z.t));
    const pieAt = kit.pieCentre();
    const byK = (sel) => { const o = {}; host.querySelectorAll(sel).forEach((n) => { o[n.dataset.k] = n; }); return o; };
    const tiles = byK(".gtile"), tracks = byK(".mk-track"), tags = byK(".mk-tag");
    const endAt = beat.end - 0.3;
    const centre = (t) => ({ x: parseFloat(t.style.left) + TILE_W / 2, y: parseFloat(t.style.top) + TILE_H / 2 });
    // A tile that others glide into grows in once they arrive.
    const target = new Set(marks.filter((m) => m.into != null).map((m) => m.into));
    marks.forEach((m, k) => {
      if (m.strike) {
        // A cream line draws through the words, left to right, and they step back.
        const spans = wordsOf(headline, m.strike);
        spans.forEach((sp, j) => {
          sp.classList.add("mk-struck");
          const line = document.createElement("i");
          line.className = "mk-x";
          sp.appendChild(line);
          tl.set(line, { scaleX: 0 }, beat.start);
          tl.to(line, { scaleX: 1, duration: 0.22, ease: "power1.inOut" }, m.t + j * 0.16);
          tl.to(sp, { opacity: 0.5, duration: 0.3 }, m.t + j * 0.16 + 0.1);
        });
        return;
      }
      const out = m.page ? m.page.start : m.into != null && marks[m.into] ? marks[m.into].t : m.until_t != null ? m.until_t : endAt;
      if (m.track) {
        const box = tracks[k], tag = tags[k];
        if (!box) {
          tl.set(tag, { opacity: 0 }, beat.start);
          tl.fromTo(tag, { opacity: 0, y: 14 }, { opacity: 1, y: 0, duration: 0.35, ease: "power2.out", immediateRender: false }, m.t);
          tl.to(tag, { opacity: 0, duration: 0.3, ease: "power2.in" }, out);
          return;
        }
        const scan = box.querySelector(".mk-scan");
        // The brackets lock on: in from wider, settling on the face; then one scan line passes down over it.
        tl.set([box, tag], { opacity: 0 }, beat.start);
        tl.fromTo(box, { opacity: 0, scale: 1.16 }, { opacity: 1, scale: 1, duration: 0.38, ease: "power3.out", immediateRender: false }, m.t);
        tl.fromTo(scan, { y: 0, opacity: 0 }, { opacity: 1, duration: 0.08, immediateRender: false }, m.t + 0.12);
        tl.to(scan, { y: parseFloat(box.style.height) - 4, duration: 0.55, ease: "power1.inOut" }, m.t + 0.12);
        tl.to(scan, { opacity: 0, duration: 0.15 }, m.t + 0.6);
        tl.fromTo(tag, { opacity: 0, x: -14 }, { opacity: 1, x: 0, duration: 0.3, ease: "power2.out", immediateRender: false }, m.t + 0.22);
        tl.to([box, tag], { opacity: 0, duration: 0.3, ease: "power2.in" }, out);
        return;
      }
      const tile = tiles[k];
      if (!tile) return;
      const ic = tile.querySelector(".ic"), lab = tile.querySelector(".tl");
      const at = target.has(k) ? m.t + 0.3 : m.t;
      tl.set(tile, { opacity: 0, x: 0, y: 0, scale: 1 }, beat.start);
      if (target.has(k)) tl.fromTo(tile, { opacity: 0, scale: 0.72 }, { opacity: 1, scale: 1, duration: 0.6, ease: "back.out(1.4)", immediateRender: false }, at);
      else tl.fromTo(tile, { opacity: 0, y: m.spin ? -40 : 30, scale: 0.92 }, { opacity: 1, y: 0, scale: 1, duration: 0.6, ease: "power3.out", immediateRender: false }, at);
      const bob = tile.querySelector(".bob"), half = 1.1, n = Math.max(1, Math.ceil((out - at) / half));
      tl.fromTo(bob, { y: -5 }, { y: 5, duration: half, ease: "sine.inOut", yoyo: true, repeat: n - 1, immediateRender: false }, at);
      // A coin turns once on its axis as it lands.
      if (m.spin) tl.fromTo(ic, { rotationY: 0, transformPerspective: 500 }, { rotationY: 360, duration: 0.9, ease: "power2.inOut", immediateRender: false }, at + 0.05);
      // A laptop's cursor blinks while it is up.
      const cur = ic.querySelector(".cur");
      if (cur) {
        const blinks = Math.max(1, Math.floor((out - at) / 0.4));
        tl.fromTo(cur, { opacity: 1 }, { opacity: 0, duration: 0.4, ease: "steps(1)", yoyo: true, repeat: blinks - 1, immediateRender: false }, at + 0.2);
      }
      const c = m.count != null ? num(m.count) : null;
      if (c) kit.countUp(tl, tile.querySelector(".num"), 0, c.n, at + 0.1, 0.8, { suffix: c.suffix, decimals: c.d });
      if (m.label_t != null) {
        tl.set(lab, { opacity: 0 }, beat.start);
        tl.fromTo(lab, { opacity: 0, y: 8 }, { opacity: 1, y: 0, duration: 0.25, ease: "power2.out", immediateRender: false }, m.label_t);
      }
      if (m.page && pieAt) {
        // As the pie rises in, the tile glides into its centre and melts into the glass (the slice sweeps as it lands).
        const b = centre(tile);
        tl.to(tile, { x: pieAt.x - b.x, y: pieAt.y - b.y, scale: 0.32, duration: 0.6, ease: "power2.inOut" }, m.page.start);
        tl.to(tile, { opacity: 0, duration: 0.2 }, m.page.start + 0.45);
      } else if (m.into != null && tiles[m.into]) {
        // It glides into the tile it becomes part of, and melts into it.
        const a = centre(tile), b = centre(tiles[m.into]);
        tl.to(tile, { x: b.x - a.x, y: b.y - a.y, scale: 0.55, duration: 0.55, ease: "power2.inOut" }, out - 0.1);
        tl.to(tile, { opacity: 0, duration: 0.2 }, out + 0.3);
      } else {
        tl.to(tile, { opacity: 0, y: -12, duration: 0.3, ease: "power2.in" }, out);
      }
    });
  }

  window.ReelMarks = { mount, animate };
})();
